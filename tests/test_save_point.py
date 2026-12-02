import csv
import os
import time
from pathlib import Path

import pytest

from gateway.save_point import layout_points, main, newest_session, save_point

LAYOUT = Path("layouts/techhub_trial_4p8.yaml")
VALID = ["R01", "R03", "P1"]


BEACON = "68:fe:71:fa:df:fc"


def _capture(d: Path, anchor: str, stamp: str, rows: int, mtime: float,
             span_s: float = 300.0) -> Path:
    """rows Beacon Records spread evenly over span_s seconds."""
    p = d / f"{anchor}_{stamp}.csv"
    t0 = 1_000_000_000_000_000_000
    step = span_s / max(rows - 1, 1)
    lines = ["host_iso,host_ns,line"] + [
        f'x,{t0 + int(i * step * 1e9)},"CSI,{anchor},{i},{BEACON},-60"' for i in range(rows)]
    p.write_text("\n".join(lines) + "\n")
    os.utime(p, (mtime, mtime))
    return p


def _session(d: Path, stamp: str, mtime: float, anchors=("A1", "A2", "A3", "A4"),
             span_s: float = 300.0):
    for i, a in enumerate(anchors):
        _capture(d, a, stamp, rows=10 + i, mtime=mtime, span_s=span_s)


def test_newest_session_picks_newest_stamp_only(tmp_path):
    _session(tmp_path, "20261203_090000", time.time() - 600)
    _session(tmp_path, "20261203_091000", time.time())
    names = [p.name for p in newest_session(tmp_path)]
    assert names == [f"A{i}_20261203_091000.csv" for i in range(1, 5)]


def test_saves_copies_into_named_folder_and_logs(tmp_path):
    data, sess = tmp_path / "data", tmp_path / "sess"
    data.mkdir()
    _session(data, "20261203_090000", time.time())
    s = save_point("R01", data, sess, VALID, note="pilot gate")
    assert sorted(p.name for p in (sess / "R01").iterdir()) == \
        [f"A{i}_20261203_090000.csv" for i in range(1, 5)]
    assert len(list(data.glob("*.csv"))) == 4          # originals kept
    assert s["rows"] == {"A1": 10, "A2": 11, "A3": 12, "A4": 13}
    with open(sess / "points_log.csv") as fh:
        row = next(csv.DictReader(fh))
    assert row["point"] == "R01" and row["anchors"] == "4" and row["note"] == "pilot gate"


def test_rejects_unknown_point(tmp_path):
    _session(tmp_path, "s1", time.time())
    with pytest.raises(ValueError, match="not a point"):
        save_point("R1", tmp_path, tmp_path / "sess", VALID)


def test_rejects_empty_data(tmp_path):
    with pytest.raises(ValueError, match="no make listen"):
        save_point("R01", tmp_path, tmp_path / "sess", VALID)


def test_refuses_overwrite_then_replace_supersedes(tmp_path):
    data, sess = tmp_path / "data", tmp_path / "sess"
    data.mkdir()
    _session(data, "old", time.time() - 600)
    save_point("R01", data, sess, VALID)
    _session(data, "new", time.time())
    with pytest.raises(ValueError, match="--replace"):
        save_point("R01", data, sess, VALID)
    save_point("R01", data, sess, VALID, replace=True)
    assert {p.name for p in (sess / "R01").iterdir()} == {f"A{i}_new.csv" for i in range(1, 5)}
    assert (sess / "_superseded" / "R01_old" / "A1_old.csv").exists()


def test_reports_missing_anchor(tmp_path):
    _session(tmp_path, "s1", time.time(), anchors=("A1", "A2", "A3"))
    s = save_point("R01", tmp_path, tmp_path / "sess", VALID)
    assert s["missing_anchors"] == 1


def test_layout_points_has_reference_and_test_names():
    pts = layout_points(LAYOUT)
    assert "R01" in pts and "P10" in pts and "R07" not in pts  # R07 is an Anchor spot


def test_cli_exit_codes(tmp_path, capsys):
    data, sess = tmp_path / "data", tmp_path / "sess"
    data.mkdir()
    assert main(["R01", "--data", str(data), "--session", str(sess),
                 "--layout", str(LAYOUT)]) == 1
    _session(data, "s1", time.time())
    assert main(["R01", "--data", str(data), "--session", str(sess),
                 "--layout", str(LAYOUT)]) == 0
    assert "R01 saved" in capsys.readouterr().out


def test_refuses_recording_already_saved_as_another_point(tmp_path):
    data, sess = tmp_path / "data", tmp_path / "sess"
    data.mkdir()
    _session(data, "same", time.time())
    save_point("R01", data, sess, VALID)
    with pytest.raises(ValueError, match="already saved as R01"):
        save_point("R03", data, sess, VALID)


def test_refuses_short_recording_unless_forced(tmp_path):
    data, sess = tmp_path / "data", tmp_path / "sess"
    data.mkdir()
    _session(data, "s1", time.time(), span_s=144)          # 2.4 min, as R01 on 2 Dec
    with pytest.raises(ValueError, match="only 2.4 min"):
        save_point("R01", data, sess, VALID, beacon_mac=BEACON)
    s = save_point("R01", data, sess, VALID, beacon_mac=BEACON, force=True)
    assert s["beacon_s"] == pytest.approx(144, abs=1)
    with open(sess / "points_log.csv") as fh:
        assert next(csv.DictReader(fh))["note"].startswith("SHORT 2.4 min")


def test_long_enough_recording_passes(tmp_path):
    data, sess = tmp_path / "data", tmp_path / "sess"
    data.mkdir()
    _session(data, "s1", time.time(), span_s=280)
    assert save_point("R01", data, sess, VALID, beacon_mac=BEACON)["beacon_s"] > 270
