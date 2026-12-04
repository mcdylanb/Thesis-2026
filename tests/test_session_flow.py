"""The guided session's engine: state from disk, next step, commands, import."""

from __future__ import annotations

import json
import os
import socket
import threading
import time
from pathlib import Path

import pytest

from gateway import session_flow as sf
from gateway.save_point import save_point, layout_points
from gateway.session_import import main as import_main
from gateway.sim import load_layout
from gateway.wizard import format_status, main as wizard_main

from conftest import make_logged_row, make_wireless_csi_line

ROOT = Path(__file__).resolve().parents[1]
LAYOUT = ROOT / "layouts" / "techhub_tiles_5x5.yaml"


@pytest.fixture(scope="module")
def layout():
    return load_layout(LAYOUT)


def _listen_session(data: Path, stamp: str, mac: str, t0: float = 1_000.0,
                    seconds: float = 300.0, step: float = 0.5, mtime=None) -> None:
    """What one `make listen` run leaves in data/: A1..A4_<stamp>.csv."""
    data.mkdir(parents=True, exist_ok=True)
    for anchor, rssi in (("A1", -60), ("A2", -70), ("A3", -75), ("A4", -65)):
        rows = ["host_iso,host_ns,line"]
        t, seq = t0, 1
        while t <= t0 + seconds + 1e-9:
            rows.append(make_logged_row(
                t, make_wireless_csi_line(anchor, seq=seq, mac=mac, rssi=rssi)))
            t, seq = t + step, seq + 1
        p = data / f"{anchor}_{stamp}.csv"
        p.write_text("\n".join(rows) + "\n")
        if mtime is not None:
            os.utime(p, (mtime, mtime))


def _config(tmp_path: Path, name: str = "test_beacon2") -> sf.SessionConfig:
    return sf.SessionConfig(
        name=name, layout=LAYOUT, data_dir=tmp_path / "data",
        recapture_dir=tmp_path / "data" / "recapture", out_root=tmp_path / "out",
    )


def _save(cfg: sf.SessionConfig, layout, point: str, stamp: str, mtime=None) -> None:
    mac = layout.devices["beacon"].mac
    _listen_session(cfg.data_dir, stamp, mac, mtime=mtime)
    save_point(point, cfg.data_dir, cfg.session_dir, layout_points(cfg.layout),
               beacon_mac=mac, note="beacon, ch11")


# --- naming and state ----------------------------------------------------------


def test_out_dir_follows_the_runbook_naming(tmp_path):
    assert sf.SessionConfig("test_beacon2", out_root=Path("out")).out_dir == \
        Path("out/recapture_beacon2")
    assert sf.SessionConfig("monday", out_root=Path("out")).out_dir == \
        Path("out/recapture_monday")


def test_empty_session_says_record_p1(tmp_path, layout):
    state = sf.read_state(_config(tmp_path), layout)
    assert state.saved == [] and state.unsaved == ["P1", "P2", "P3", "P4"]
    step = sf.next_step(state)
    assert (step.action, step.point) == ("record", "P1")
    assert "(0.9, 0.9)" in step.advice


def test_one_saved_position_says_record_p2_or_score(tmp_path, layout):
    cfg = _config(tmp_path)
    _save(cfg, layout, "P1", "20261204_140305")
    state = sf.read_state(cfg, layout)
    p1 = state.points[0]
    assert p1.saved and p1.stamp == "20261204_140305" and p1.anchors == 4
    assert p1.note == "beacon, ch11"
    step = sf.next_step(state)
    assert (step.action, step.point) == ("record", "P2")
    assert "score now with the 1 saved position." in step.advice


def test_all_saved_says_score_then_results_then_stale_after_rerecord(tmp_path, layout):
    cfg = _config(tmp_path)
    old = time.time() - 3600
    for i, p in enumerate(("P1", "P2", "P3", "P4")):
        _save(cfg, layout, p, f"2026120{i}_100000", mtime=old + i)
    assert sf.next_step(sf.read_state(cfg, layout)).action == "score"

    # Fake a finished scoring run over all four.
    (cfg.out_dir / "test").mkdir(parents=True)
    (cfg.out_dir / "test" / "ground_truth.json").write_text(json.dumps(
        {"trials": [{"id": p} for p in ("P1", "P2", "P3", "P4")]}))
    for gate, _ in sf.GATES:
        (cfg.out_dir / gate).mkdir()
        (cfg.out_dir / gate / "proposed.json").write_text("{}")
    state = sf.read_state(cfg, layout)
    assert state.outputs_fresh
    assert sf.next_step(state).action == "results"

    # P2 recorded again later: the results no longer match.
    mac = layout.devices["beacon"].mac
    _listen_session(cfg.data_dir, "20261205_100000", mac, mtime=time.time() + 60)
    save_point("P2", cfg.data_dir, cfg.session_dir, layout_points(cfg.layout),
               beacon_mac=mac, replace=True)
    state = sf.read_state(cfg, layout)
    assert not state.outputs_fresh
    assert sf.next_step(state).action == "score"


def test_results_for_fewer_positions_are_not_fresh(tmp_path, layout):
    cfg = _config(tmp_path)
    _save(cfg, layout, "P1", "s1", mtime=time.time() - 600)
    _save(cfg, layout, "P2", "s2", mtime=time.time() - 500)
    (cfg.out_dir / "test").mkdir(parents=True)
    (cfg.out_dir / "test" / "ground_truth.json").write_text(json.dumps(
        {"trials": [{"id": "P1"}]}))
    for gate, _ in sf.GATES:
        (cfg.out_dir / gate).mkdir()
        (cfg.out_dir / gate / "proposed.json").write_text("{}")
    assert not sf.read_state(cfg, layout).outputs_fresh


# --- commands ------------------------------------------------------------------


def test_commands_share_one_session_name(tmp_path, layout):
    cfg = sf.SessionConfig("test_beacon2", layout=Path("layouts/techhub_tiles_5x5.yaml"))
    save = sf.save_command(cfg, "P2", note="beacon, ch11")
    assert save.shown == ('uv run python -m gateway.save_point P2 --data data --session '
                          'data/recapture/test_beacon2 --layout layouts/techhub_tiles_5x5.yaml '
                          '--note "beacon, ch11"')
    imp = sf.import_test_command(cfg, ["P1", "P2"])
    assert "--src data/recapture/test_beacon2 --out out/recapture_beacon2" in imp.shown
    assert imp.shown.endswith("--points P1 P2")
    gate0 = sf.score_command(cfg, "eval_gate0", 0.0)
    assert gate0.shown.endswith("--out out/recapture_beacon2/eval_gate0 --min-stability 0")


def test_status_prints_the_next_commands(tmp_path, layout):
    cfg = _config(tmp_path)
    _save(cfg, layout, "P1", "s1")
    text = format_status(sf.read_state(cfg, layout))
    assert "[x] P1" in text and "[ ] P2" in text
    assert "Next: Record P2" in text
    assert "gateway.save_point P2" in text


def test_wizard_status_command(tmp_path, layout, capsys):
    cfg = _config(tmp_path)
    _save(cfg, layout, "P1", "s1")
    assert wizard_main(["status", "--session", "test_beacon2", "--layout", str(LAYOUT),
                        "--recapture-dir", str(cfg.recapture_dir),
                        "--out-root", str(cfg.out_root), "--no-chdir"]) == 0
    assert "Next: Record P2" in capsys.readouterr().out


# --- import before scoring -------------------------------------------------------


def test_prepare_score_dir_imports_saved_points_and_copies_calibration(tmp_path, layout):
    cfg = _config(tmp_path)
    _save(cfg, layout, "P1", "s1")
    cal = cfg.calibration_out / "calibration"
    cal.mkdir(parents=True)
    (cal / "ground_truth.json").write_text('{"trials": []}')
    # Leftovers of an earlier run are replaced, not nested.
    (cfg.out_dir / "calibration" / "stale").mkdir(parents=True)
    (cfg.out_dir / "test" / "P9").mkdir(parents=True)

    sf.prepare_score_dir(cfg, ["P1"], log=lambda m: None)

    truth = json.loads((cfg.out_dir / "test" / "ground_truth.json").read_text())
    assert [t["id"] for t in truth["trials"]] == ["P1"]
    assert not (cfg.out_dir / "test" / "P9").exists()
    assert (cfg.out_dir / "calibration" / "ground_truth.json").exists()
    assert not (cfg.out_dir / "calibration" / "stale").exists()
    assert not (cfg.out_dir / "calibration" / "calibration").exists()
    state = sf.read_state(cfg, layout)
    assert state.processed_points == ["P1"]


def test_import_cli_takes_a_subset_of_points(tmp_path, layout):
    cfg = _config(tmp_path)
    _save(cfg, layout, "P1", "s1")
    assert import_main(["--src", str(cfg.session_dir), "--out", str(tmp_path / "o"),
                        "--layout", str(LAYOUT), "--session", "test",
                        "--points", "P1"]) == 0
    truth = json.loads((tmp_path / "o" / "test" / "ground_truth.json").read_text())
    assert [t["id"] for t in truth["trials"]] == ["P1"]


def test_read_results_adds_the_guess_the_middle_error(tmp_path, layout):
    trial = {"id": "P1", "x": 0.9, "y": 0.9, "n_windows": 163, "n_estimates": 47,
             "mae_m": 1.27, "median_m": 1.37, "p90_m": 1.4, "zone_accuracy": 0.0}
    f = tmp_path / "proposed.json"
    f.write_text(json.dumps({k: {"trials": [trial]} for k in ("baseline", "scout", "proposed")}))
    rows = sf.read_results(f, layout)
    assert [r.method for r in rows] == ["k-NN", "Scout", "Proposed"]
    assert rows[0].centre_guess == pytest.approx(0.6 * 2 ** 0.5)   # to (1.5, 1.5)
    assert rows[0].estimates == 47 and rows[0].mae == 1.27


# --- recording -----------------------------------------------------------------


def test_fresh_tail_ignores_recordings_already_in_data(tmp_path, layout):
    data = tmp_path / "data"
    mac = layout.devices["beacon"].mac
    _listen_session(data, "old", mac, seconds=10, mtime=time.time() - 60)
    tail = sf.FreshTail(data)
    assert tail.poll() == [] and tail.stamp is None
    _listen_session(data, "new", mac, seconds=10, mtime=time.time())
    assert len(tail.poll()) > 0 and tail.stamp == "new"


def test_listener_status_reads_the_newest_status_line(tmp_path):
    log = tmp_path / "l.log"
    log.write_text("[relay_udp_listener] listening\n"
                   "[relay_udp_listener] lines=3 heartbeats=2 skipped=0 last_sender=x\n"
                   "[relay_udp_listener] new anchor A2 -> data/A2_s.csv\n")
    assert sf.listener_status(log) == "lines=3 heartbeats=2 skipped=0 last_sender=x"
    assert sf.listener_status(tmp_path / "missing.log") == ""


# --- pre-flight ----------------------------------------------------------------


def test_device_mac_check(layout):
    assert sf.check_device_mac(layout, "beacon").ok
    assert not sf.check_device_mac(layout, "nosuch").ok


def test_laptop_ip_check():
    assert sf.check_laptop_ip(["127.0.0.1", "192.168.0.197"]).ok
    assert not sf.check_laptop_ip(["10.0.0.5"]).ok


def _free_udp_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_relay_check_counts_heartbeats(tmp_path):
    port = _free_udp_port()

    def send():
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            for _ in range(20):
                s.sendto(b"HEARTBEAT,2000,rx=0,ch=11,wifi=1\n", ("127.0.0.1", port))
                time.sleep(0.05)

    t = threading.Thread(target=send)
    t.start()
    r = sf.check_relay(port=port, seconds=1.5, bind_ip="127.0.0.1")
    t.join()
    assert r.ok and "heartbeats" in r.detail


def test_relay_check_reports_silence_and_a_busy_port():
    port = _free_udp_port()
    assert sf.check_relay(port=port, seconds=0.5, bind_ip="127.0.0.1").ok is False
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as held:
        held.bind(("127.0.0.1", port))
        assert sf.check_relay(port=port, seconds=0.5, bind_ip="127.0.0.1").ok is None


# --- channel -------------------------------------------------------------------


def test_channel_comes_from_the_notes_then_the_last_used(tmp_path, layout):
    cfg = _config(tmp_path)
    assert sf.default_channel(cfg) == 11                 # nothing known yet
    sf.remember_session(cfg.name, cfg.out_root, channel=6)
    assert sf.default_channel(cfg) == 6                  # last used
    mac = layout.devices["beacon"].mac
    _listen_session(cfg.data_dir, "s1", mac)
    save_point("P1", cfg.data_dir, cfg.session_dir, layout_points(cfg.layout),
               beacon_mac=mac, note="beacon, ch1")
    assert sf.session_channel(cfg.session_dir) == 1
    assert sf.default_channel(cfg) == 1                  # the session's own notes win


def test_another_channel_than_the_calibration_is_flagged(tmp_path, layout):
    cfg = _config(tmp_path)
    assert sf.channel_warning(cfg) is None
    cfg.channel = 1
    assert "channel change" in sf.channel_warning(cfg)
    assert "channel 1 fixed" in sf.instructions(cfg, layout)
    text = format_status(sf.read_state(cfg, layout))
    assert "Channel       1" in text and "differs from the Calibration" in text
    assert '--note "beacon, ch1"' in text


# --- placement -----------------------------------------------------------------


def test_placement_names_the_marks_around_a_test_position(layout):
    text = sf.placement(layout, "P2")
    assert text.startswith("Centre of the tile next to A3")
    for mark in ("A3", "R11", "R12", "R14"):
        assert mark in text
    assert "0.42 m" in text and "3.5 tiles along x" in text


def test_placement_of_a_reference_point_gives_its_neighbours(layout):
    text = sf.placement(layout, "R04")
    assert text.startswith("On the R04 mark")
    assert "R03 and R05 along x" in text and "R10 and R01 along y" in text


def test_mini_map_marks_the_target(layout):
    m = sf.mini_map(layout, "P2")
    assert "*P2*" in m and "P1" in m and "A4" in m and "R14" in m
    assert sf.tile_size(layout) == 0.6


# --- recorder ------------------------------------------------------------------


def _send_csi(port: int, mac: str, seconds: float = 3.0) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        end, seq = time.time() + seconds, 0
        while time.time() < end:
            for a in ("A1", "A2", "A3", "A4"):
                s.sendto((make_wireless_csi_line(a, seq=seq, mac=mac) + "\n").encode(),
                         ("127.0.0.1", port))
            seq += 1
            time.sleep(0.05)


def test_recorder_starts_a_listener_and_judges_its_recording(tmp_path, layout):
    cfg = _config(tmp_path)
    mac = layout.devices["beacon"].mac
    _listen_session(cfg.data_dir, "old", mac, seconds=5, mtime=time.time() - 60)
    port = _free_udp_port()
    rec = sf.Recorder(cfg, layout, mac, port=port)
    rec.start()
    try:
        assert rec.poll().verdict == "WAITING"      # the old recording is ignored
        time.sleep(1.5)                             # let the listener bind
        _send_csi(port, mac)
        deadline = time.time() + 10
        u = rec.poll()
        while not u.has_data and time.time() < deadline:
            time.sleep(0.3)
            u = rec.poll()
        assert u.has_data and u.check is not None and not u.listener_died
        assert u.verdict in ("KEEP RECORDING", "WEAK", "GOOD")
        assert rec.stamp is not None and rec.stamp != "old"
    finally:
        rec.stop()
    assert rec.proc.poll() is not None


def test_recorder_reports_a_listener_that_died(tmp_path, layout):
    cfg = _config(tmp_path)
    port = _free_udp_port()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as held:
        held.bind(("0.0.0.0", port))                # the listener can't bind it
        rec = sf.Recorder(cfg, layout, layout.devices["beacon"].mac, port=port)
        rec.start()
        try:
            deadline = time.time() + 15
            while rec.proc.poll() is None and time.time() < deadline:
                time.sleep(0.2)
            assert rec.poll().listener_died
        finally:
            rec.stop()


# --- calibration sessions --------------------------------------------------------


def test_calibration_session_records_the_reference_points(tmp_path, layout):
    cfg = _config(tmp_path, "calibration_20261210")
    assert cfg.kind == "calibration" and not cfg.read_only
    assert cfg.out_dir == tmp_path / "out" / "recapture_calibration_20261210"
    state = sf.read_state(cfg, layout)
    assert state.unsaved[:3] == ["R01", "R02", "R03"] and len(state.points) == 12
    step = sf.next_step(state)
    assert (step.action, step.point) == ("record", "R01")


def test_the_accepted_calibration_is_read_only(tmp_path, layout):
    cfg = _config(tmp_path, "calibration")
    assert cfg.read_only and cfg.out_dir == tmp_path / "out" / "recapture_tiles"
    assert sf.next_step(sf.read_state(cfg, layout)).action == "report"
    assert sf.check_new_session_name("calibration") is not None
    assert sf.check_new_session_name("calibration_20261210") is None
    assert sf.check_new_session_name("bad name") is not None


def test_calibration_report_then_holes_then_use(tmp_path, layout):
    from gateway.calibration_report import main as report_main

    cfg = _config(tmp_path, "calibration_20261210")
    mac = layout.devices["beacon"].mac
    for i, p in enumerate(("R01", "R02")):
        _listen_session(cfg.data_dir, f"c{i}", mac, t0=1_000.0 + 1_000 * i,
                        mtime=time.time() - 600 + i)
        save_point(p, cfg.data_dir, cfg.session_dir, layout_points(cfg.layout),
                   beacon_mac=mac, note="beacon, ch1")
    state = sf.read_state(cfg, layout)
    assert sf.next_step(state).action == "record"           # R03 next
    assert "run the radio map report now" in sf.next_step(state).advice

    assert sf.prepare_report_dir(cfg, log=lambda m: None) == ["R01", "R02"]
    cmd = sf.report_command(cfg)
    assert report_main(cmd.argv[3:]) == 0                    # skip python -m gateway.calibration_report
    state = sf.read_state(cfg, layout)
    assert state.processed_points == ["R01", "R02"] and state.outputs_fresh
    assert [r.point for r in sf.read_report(state.report)] == ["R01", "R02"]
    assert state.holes == []

    # A report flagging R02 makes "record R02 again" the next step once all are saved.
    report = dict(state.report, recapture=["R02"])
    report["points"]["R02"]["n_sufficient"] = 12
    report["points"]["R02"]["hole"] = "below_30"
    state.report = report
    state.points = [p for p in state.points if p.saved]      # pretend all saved
    step = sf.next_step(state)
    assert (step.action, step.point) == ("record", "R02") and "12 sufficient" in step.advice

    # Without holes, the next step is to use it as the Radio map.
    state.report = dict(report, recapture=[])
    assert sf.next_step(state).action == "use"
    sf.choose_calibration(cfg.name, cfg.out_root)
    assert sf.chosen_calibration(cfg.out_root) == "calibration_20261210"


def test_a_test_session_scores_against_the_chosen_calibration(tmp_path, layout):
    cfg = sf.replace(_config(tmp_path), calibration_name="calibration_20261210", channel=1)
    assert cfg.calibration_src == tmp_path / "data" / "recapture" / "calibration_20261210"
    assert cfg.calibration_out == tmp_path / "out" / "recapture_calibration_20261210"
    assert "channel 11" in sf.channel_warning(cfg)           # no notes yet: 11
    cal = cfg.calibration_config()
    mac = layout.devices["beacon"].mac
    _listen_session(cfg.data_dir, "c1", mac)
    save_point("R01", cfg.data_dir, cal.session_dir, layout_points(cfg.layout),
               beacon_mac=mac, note="beacon, ch1")
    assert sf.channel_warning(cfg) is None                   # same channel as its Radio map
    assert sf.default_channel(sf.replace(cfg, channel=11)) == 1


def test_sessions_of_both_kinds_are_listed(tmp_path):
    rd = tmp_path / "recapture"
    for name in ("test_beacon2", "calibration", "calibration_20261210", "other"):
        (rd / name).mkdir(parents=True)
    assert sorted(sf.list_sessions(rd)) == ["calibration", "calibration_20261210", "test_beacon2"]
    assert sf.list_sessions(rd, kind="test") == ["test_beacon2"]
