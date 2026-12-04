"""Where a Test session stands, and what to do next (the wizard's engine).

    python -m gateway.wizard status      # print it
    python -m gateway.wizard             # step through it with the arrow keys

A Test session is one folder of saved Test positions,
`data/recapture/<name>/P1...`, as `save_point` writes them, plus the scored
results under `out/recapture_<...>/`. Everything here is worked out from
those folders: there is no separate progress file that could drift from
what is on disk, so a session can be left and picked up again at any time.

This module has no screen code. It reads the state (`read_state`), says
what comes next (`next_step`), builds the commands for every step from one
`SessionConfig` (so folder names can't disagree between steps), runs the
pre-flight checks and the import, and reads results back. `gateway.wizard`
draws it.
"""

from __future__ import annotations

import csv
import json
import math
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from gateway.save_point import CAPTURE_NAME, LOG_NAME
from gateway.sim import Layout, load_layout

TILES_LAYOUT = Path("layouts/techhub_tiles_5x5.yaml")
GATEWAY_IP = "192.168.0.197"
ROUTER_IP = "192.168.0.1"
UDP_PORT = 5555
# Scored twice: at ADR-0002's stability gate, and without it (Sniper always on).
GATES: Tuple[Tuple[str, float], ...] = (("eval_gate0.6", 0.6), ("eval_gate0", 0.0))
MAC_RE = re.compile(r"^[0-9a-f]{2}(:[0-9a-f]{2}){5}$")
CALIBRATION_CHANNEL = 11     # the 2 Dec Calibration (Radio map) was recorded on 11
CHANNEL_NOTE = re.compile(r"\bch\s?(\d{1,2})\b", re.IGNORECASE)

INSTRUCTIONS = """\
Before you record (runbook steps 2-9, docs/wireless-capture-runbook.md):

  1. TP-Link MP700 on, 2.4 GHz channel {channel} fixed (not Auto), AP isolation off.
  2. Laptop on TP-Link_40F1 at 192.168.0.197 (manual IP), VPN off,
     network profile Private, Python allowed through the firewall.
  3. Relay powered; its Serial Monitor closed.
  4. Anchors A1-A4 on their stands, on power banks, all on channel {channel}
     (`WIFI_CHANNEL` in the Anchor firmware; the Relay follows the TP-Link).
  5. Beacon on, channel {channel}, its MAC under `beacon:` in the layout.

For every Test position:

  - Put the Beacon on the mark the wizard shows, then stand back:
    a body between the Beacon and an Anchor costs several dB.
  - The wizard starts a fresh listener, shows the live verdict and stops
    by itself at GOOD (about 4:30). Then it saves the position, once.
  - WEAK means fewer than 3 Anchors hear the Beacon well: check power,
    antennas and line of sight. If it stays weak, save anyway with a note.

You can score at any time with the positions saved so far; all four
Test positions, 3 Trials each, is what ADR-0003 asks for a thesis result.
"""


@dataclass
class SessionConfig:
    """Every path of one Test session, so each step uses the same names."""
    name: str                                       # e.g. test_beacon2
    channel: int = CALIBRATION_CHANNEL              # Wi-Fi channel of this session
    layout: Path = TILES_LAYOUT
    device: str = "beacon"
    data_dir: Path = Path("data")
    recapture_dir: Path = Path("data/recapture")
    out_root: Path = Path("out")
    calibration_src: Path = Path("data/recapture/calibration")
    calibration_out: Path = Path("out/recapture_tiles")

    @property
    def session_dir(self) -> Path:
        return Path(self.recapture_dir) / self.name

    @property
    def out_dir(self) -> Path:
        """test_beacon2 -> out/recapture_beacon2 (the runbook's naming)."""
        stem = self.name[len("test_"):] if self.name.startswith("test_") else self.name
        return Path(self.out_root) / f"recapture_{stem}"


def instructions(channel: int) -> str:
    return INSTRUCTIONS.format(channel=channel)


def channel_warning(config: "SessionConfig") -> Optional[str]:
    """A session on another channel than the Radio map's carries a channel
    change into its results (as the 2 Dec phone Trials on channel 6 did)."""
    if config.channel == CALIBRATION_CHANNEL:
        return None
    return (f"Channel {config.channel} differs from the Calibration's channel "
            f"{CALIBRATION_CHANNEL}: the results include a channel change; "
            "state it next to the numbers.")


def session_channel(session_dir: Path) -> Optional[int]:
    """The channel written in the session's newest field note (`ch1`, `ch 11`)."""
    log = Path(session_dir) / LOG_NAME
    if not log.exists():
        return None
    with open(log, newline="") as fh:
        rows = list(csv.DictReader(fh))
    for row in reversed(rows):
        m = CHANNEL_NOTE.search(row.get("note") or "")
        if m:
            return int(m.group(1))
    return None


# --- state ---------------------------------------------------------------------


@dataclass
class PointStatus:
    name: str
    x: float
    y: float
    saved: bool = False
    stamp: str = ""
    saved_at: str = ""
    anchors: int = 0
    rows: str = ""
    note: str = ""
    recorded_mtime: float = 0.0      # newest Capture in the point folder


@dataclass
class SessionState:
    config: SessionConfig
    points: List[PointStatus]
    calibration_ready: bool          # out/recapture_tiles/calibration imported
    calibration_src_ready: bool      # data/recapture/calibration present
    scored_points: List[str]         # Trials in out_dir/test/ground_truth.json
    results: Dict[str, Optional[float]] = field(default_factory=dict)  # gate -> mtime

    @property
    def saved(self) -> List[str]:
        return [p.name for p in self.points if p.saved]

    @property
    def unsaved(self) -> List[str]:
        return [p.name for p in self.points if not p.saved]

    @property
    def results_fresh(self) -> bool:
        """Every gate scored, on exactly the saved positions, after the
        newest recording."""
        if not self.saved or sorted(self.scored_points) != sorted(self.saved):
            return False
        newest = max(p.recorded_mtime for p in self.points if p.saved)
        return all(t is not None and t >= newest for t in self.results.values())


def _log_rows(session_dir: Path) -> Dict[str, dict]:
    """point -> its newest row in points_log.csv."""
    log = session_dir / LOG_NAME
    if not log.exists():
        return {}
    with open(log, newline="") as fh:
        return {r["point"]: r for r in csv.DictReader(fh)}


def read_state(config: SessionConfig, layout: Optional[Layout] = None) -> SessionState:
    layout = layout or load_layout(config.layout)
    log = _log_rows(config.session_dir)
    points = []
    for name, (x, y) in layout.test_positions.items():
        p = PointStatus(name, x, y)
        captures = [c for c in (config.session_dir / name).glob("A*_*.csv")
                    if CAPTURE_NAME.match(c.name)] if (config.session_dir / name).is_dir() else []
        if captures:
            row = log.get(name, {})
            p.saved = True
            p.stamp = row.get("stamp") or CAPTURE_NAME.match(captures[0].name).group(2)
            p.saved_at = row.get("saved_at", "")
            p.anchors = int(row["anchors"]) if row.get("anchors") else len(captures)
            p.rows = row.get("rows", "")
            p.note = row.get("note", "")
            p.recorded_mtime = max(c.stat().st_mtime for c in captures)
        points.append(p)

    truth = config.out_dir / "test" / "ground_truth.json"
    scored = []
    if truth.exists():
        scored = [t["id"] for t in json.loads(truth.read_text())["trials"]]
    results = {}
    for gate, _ in GATES:
        f = config.out_dir / gate / "proposed.json"
        results[gate] = f.stat().st_mtime if f.exists() else None
    return SessionState(
        config=config, points=points,
        calibration_ready=(Path(config.calibration_out) / "calibration"
                           / "ground_truth.json").exists(),
        calibration_src_ready=Path(config.calibration_src).is_dir(),
        scored_points=scored, results=results,
    )


@dataclass
class Step:
    action: str                  # record | score | results
    point: Optional[str]
    advice: str


def next_step(state: SessionState) -> Step:
    """The one thing to do next, in plain words."""
    by_name = {p.name: p for p in state.points}
    if state.unsaved:
        p = by_name[state.unsaved[0]]
        advice = (f"Record {p.name}: put the {state.config.device.capitalize()} at "
                  f"({p.x:g}, {p.y:g}) m, stand back, then start recording.")
        if state.saved and not state.results_fresh:
            advice += (f" Or score now with the {len(state.saved)} saved "
                       f"position{'s' if len(state.saved) != 1 else ''}.")
        return Step("record", p.name, advice)
    if not state.results_fresh:
        return Step("score", None, "All Test positions are saved: import and score them.")
    return Step("results", None, "Scored and up to date: view the results.")


# --- commands ------------------------------------------------------------------


@dataclass
class Command:
    """One step as argv (run by the wizard) and as the line to type by hand."""
    argv: List[str]
    shown: str


def _show(parts: Sequence[str]) -> str:
    return " ".join(f'"{p}"' if (" " in p or p == "") else p for p in parts)


def _posix(p: Path) -> str:
    return Path(p).as_posix()


def listen_command(config: SessionConfig) -> Command:
    args = ["scripts/relay_udp_listener.py", "--bind-ip", "0.0.0.0",
            "--port", str(UDP_PORT), "--outdir", _posix(config.data_dir)]
    return Command([sys.executable, "-u", *args], _show(["uv", "run", "python", *args]))


def check_command(config: SessionConfig, mac: Optional[str] = None) -> Command:
    args = ["-m", "gateway.check_point", "--data", _posix(config.data_dir),
            "--layout", _posix(config.layout)]
    if mac:
        args += ["--beacon", mac]
    return Command([sys.executable, *args], _show(["uv", "run", "python", *args]))


def save_command(config: SessionConfig, point: str, note: str = "",
                 replace: bool = False, force: bool = False) -> Command:
    args = ["-m", "gateway.save_point", point, "--data", _posix(config.data_dir),
            "--session", _posix(config.session_dir), "--layout", _posix(config.layout)]
    if note:
        args += ["--note", note]
    if replace:
        args.append("--replace")
    if force:
        args.append("--force")
    return Command([sys.executable, *args], _show(["uv", "run", "python", *args]))


def import_calibration_command(config: SessionConfig) -> Command:
    args = ["-m", "gateway.session_import", "--src", _posix(config.calibration_src),
            "--out", _posix(config.calibration_out), "--layout", _posix(config.layout),
            "--session", "calibration"]
    return Command([sys.executable, *args], _show(["uv", "run", "python", *args]))


def import_test_command(config: SessionConfig, points: Sequence[str]) -> Command:
    args = ["-m", "gateway.session_import", "--src", _posix(config.session_dir),
            "--out", _posix(config.out_dir), "--layout", _posix(config.layout),
            "--session", "test", "--points", *points]
    if config.device != "beacon":
        args += ["--device", config.device]
    return Command([sys.executable, *args], _show(["uv", "run", "python", *args]))


def score_command(config: SessionConfig, gate: str, min_stability: float) -> Command:
    args = ["-m", "gateway.sniper", "--sim", _posix(config.out_dir),
            "--layout", _posix(config.layout), "--out", _posix(config.out_dir / gate),
            "--min-stability", f"{min_stability:g}"]
    return Command([sys.executable, *args],
                   _show(["uv", "run", "--extra", "scout", "python", *args]))


def next_commands(state: SessionState) -> List[Command]:
    """What to type by hand for the next step (what `status` prints)."""
    step, cfg = next_step(state), state.config
    if step.action == "record":
        return [listen_command(cfg), check_command(cfg),
                save_command(cfg, step.point, note=f"{cfg.device}, ch{cfg.channel}",
                             force=cfg.device != "beacon")]
    if step.action == "score":
        return score_plan(state)
    return []


def score_plan(state: SessionState) -> List[Command]:
    """Import and score the saved positions (calibration copied in between,
    which `prepare_score_dir` does in-process)."""
    cfg = state.config
    cmds = [] if state.calibration_ready else [import_calibration_command(cfg)]
    cmds.append(import_test_command(cfg, state.saved))
    copy = (f"Remove-Item -Recurse -ErrorAction SilentlyContinue {_posix(cfg.out_dir / 'calibration')}; "
            f"Copy-Item -Recurse {_posix(Path(cfg.calibration_out) / 'calibration')} "
            f"{_posix(cfg.out_dir)}/")
    cmds.append(Command([], copy))
    cmds += [score_command(cfg, gate, gate_value) for gate, gate_value in GATES]
    return cmds


# --- import before scoring -------------------------------------------------------


def prepare_score_dir(config: SessionConfig, points: Sequence[str],
                      log: Callable[[str], None] = print) -> None:
    """Fill out_dir with test/ (only `points`) and a fresh copy of the
    Calibration session, ready for gateway.sniper. Only out_dir's own
    test/ and calibration/ folders are replaced; nothing under data/ is touched."""
    from gateway.session_import import DEFAULT_TRIM, import_session

    layout = load_layout(config.layout)
    cal_out = Path(config.calibration_out)
    if not (cal_out / "calibration" / "ground_truth.json").exists():
        if not Path(config.calibration_src).is_dir():
            raise FileNotFoundError(f"no Calibration session at {config.calibration_src}")
        log(f"importing the Calibration session -> {cal_out / 'calibration'}")
        import_session(Path(config.calibration_src), layout, cal_out,
                       session="calibration", trim=DEFAULT_TRIM)

    out = config.out_dir
    for sub in ("test", "calibration"):
        if (out / sub).exists():
            shutil.rmtree(out / sub)
    log(f"importing Test positions {', '.join(points)} -> {out / 'test'}")
    truth = import_session(config.session_dir, layout, out, session="test",
                           points=list(points), trim=DEFAULT_TRIM,
                           device=None if config.device == "beacon" else config.device)
    for point in truth["short"]:
        log(f"warning: {point}'s Records end before the kept 4 min; span cut short")
    log(f"copying the Calibration session -> {out / 'calibration'}")
    shutil.copytree(cal_out / "calibration", out / "calibration")


# --- results -------------------------------------------------------------------

METHODS = (("baseline", "k-NN"), ("scout", "Scout"), ("proposed", "Proposed"))


@dataclass
class ResultRow:
    method: str
    trial: str
    x: float
    y: float
    windows: int
    estimates: int
    mae: Optional[float]
    median: Optional[float]
    p90: Optional[float]
    zone_acc: Optional[float]
    centre_guess: float          # error of always guessing the middle of the area


def read_results(path: Path, layout: Layout) -> List[ResultRow]:
    """One row per method and Trial of a gateway.sniper proposed.json."""
    data = json.loads(Path(path).read_text())
    cx, cy = layout.width_m / 2, layout.height_m / 2
    rows = []
    for key, label in METHODS:
        for t in data[key]["trials"]:
            rows.append(ResultRow(
                method=label, trial=t["id"], x=t["x"], y=t["y"],
                windows=t.get("n_windows", 0), estimates=t.get("n_estimates", 0),
                mae=t.get("mae_m"), median=t.get("median_m"), p90=t.get("p90_m"),
                zone_acc=t.get("zone_accuracy"),
                centre_guess=math.hypot(t["x"] - cx, t["y"] - cy),
            ))
    return rows


# --- pre-flight checks ---------------------------------------------------------


@dataclass
class CheckResult:
    name: str
    ok: Optional[bool]           # None: could not tell
    detail: str


def check_device_mac(layout: Layout, device: str) -> CheckResult:
    d = layout.devices.get(device)
    if d is None:
        return CheckResult("Device in layout", False,
                           f"no device `{device}` in {layout.path}")
    ok = bool(MAC_RE.match(d.mac.lower()))
    return CheckResult("Device in layout", ok,
                       f"{device} MAC {d.mac}" if ok else f"{device} MAC {d.mac!r} is not a MAC")


def local_ips() -> List[str]:
    ips = set()
    try:
        ips.update(socket.gethostbyname_ex(socket.gethostname())[2])
    except OSError:
        pass
    try:   # the address the OS would use towards the TP-Link (no packet sent)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect((ROUTER_IP, 9))
            ips.add(s.getsockname()[0])
    except OSError:
        pass
    return sorted(ips)


def check_laptop_ip(ips: Optional[Sequence[str]] = None) -> CheckResult:
    ips = local_ips() if ips is None else list(ips)
    ok = GATEWAY_IP in ips
    return CheckResult("Laptop IP", ok,
                       f"{GATEWAY_IP} found" if ok else
                       f"{GATEWAY_IP} not among {', '.join(ips) or 'no addresses'}: "
                       "set it manually on TP-Link_40F1 (runbook step 3)")


def check_router(host: str = ROUTER_IP, timeout_s: float = 2.0) -> CheckResult:
    count = ["-n", "1", "-w", str(int(timeout_s * 1000))] if os.name == "nt" \
        else ["-c", "1", "-W", str(max(1, int(timeout_s)))]
    try:
        r = subprocess.run(["ping", *count, host], capture_output=True,
                           timeout=timeout_s + 3)
        # Windows ping exits 0 on "Destination host unreachable"; look for a TTL.
        ok = r.returncode == 0 and b"ttl" in r.stdout.lower()
    except (OSError, subprocess.TimeoutExpired):
        return CheckResult("TP-Link reachable", None, "could not run ping")
    return CheckResult("TP-Link reachable", ok,
                       f"{host} replies" if ok else f"no reply from {host}: on TP-Link_40F1?")


def check_relay(port: int = UDP_PORT, seconds: float = 6.0,
                bind_ip: str = "0.0.0.0") -> CheckResult:
    """Listen briefly: are the Relay's heartbeats (and Anchor lines) arriving?"""
    heartbeats = lines = 0
    sender = None
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.bind((bind_ip, port))
    except OSError as exc:
        return CheckResult("Relay heartbeats", None,
                           f"port {port} busy ({exc.strerror or exc}): is a listener "
                           "already running? Stop it and check again")
    try:
        sock.settimeout(0.5)
        end = time.time() + seconds
        while time.time() < end:
            try:
                raw, addr = sock.recvfrom(4096)
            except socket.timeout:
                continue
            sender = addr[0]
            text = raw.decode("ascii", errors="replace")
            heartbeats += text.count("HEARTBEAT,")
            lines += text.count("CSI,")
    finally:
        sock.close()
    if heartbeats == 0 and lines == 0:
        return CheckResult("Relay heartbeats", False,
                           f"nothing on UDP {port} in {seconds:g} s: Relay on and "
                           "connected? firewall / Private network? (runbook step 5)")
    detail = f"{heartbeats} heartbeats, {lines} CSI lines from {sender}"
    if lines == 0:
        detail += " (no Anchor data yet: Anchors on, target transmitting?)"
    return CheckResult("Relay heartbeats", True, detail)


def check_calibration(state: SessionState) -> CheckResult:
    cfg = state.config
    if state.calibration_ready:
        return CheckResult("Calibration session", True,
                           f"imported at {Path(cfg.calibration_out) / 'calibration'}")
    if state.calibration_src_ready:
        return CheckResult("Calibration session", True,
                           f"{cfg.calibration_src} (imported when you score)")
    return CheckResult("Calibration session", False,
                       f"neither {cfg.calibration_src} nor an import in {cfg.calibration_out}")


def preflight(state: SessionState, layout: Optional[Layout] = None,
              relay_seconds: float = 6.0) -> List[CheckResult]:
    layout = layout or load_layout(state.config.layout)
    return [
        check_device_mac(layout, state.config.device),
        check_calibration(state),
        check_laptop_ip(),
        check_router(),
        check_relay(seconds=relay_seconds),
    ]


# --- recording -----------------------------------------------------------------


def capture_stamps(data_dir: Path) -> set:
    return {CAPTURE_NAME.match(p.name).group(2) for p in Path(data_dir).glob("A*_*.csv")
            if CAPTURE_NAME.match(p.name)}


class FreshTail:
    """check_point's SessionTail, but blind to recordings that were already
    in data/ when this one started (so an old point never shows as live)."""

    def __init__(self, data_dir: Path, before: Optional[set] = None):
        from gateway.check_point import SessionTail
        self.tail = SessionTail(data_dir)
        self.before = capture_stamps(data_dir) if before is None else set(before)

    @property
    def stamp(self) -> Optional[str]:
        return self.tail.stamp if self.tail.stamp not in self.before else None

    def poll(self) -> list:
        records = self.tail.poll()
        return [] if self.tail.stamp is None or self.tail.stamp in self.before else records


def start_listener(config: SessionConfig, log_path: Path) -> subprocess.Popen:
    """The Relay listener as a child process, in its own process group so the
    wizard's Ctrl+C does not reach it: the wizard stops it itself."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = listen_command(config)
    kwargs: dict = {}
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    fh = open(log_path, "w")
    try:
        return subprocess.Popen(cmd.argv, stdout=fh, stderr=subprocess.STDOUT, **kwargs)
    finally:
        fh.close()   # the child holds its own handle


def stop_listener(proc: subprocess.Popen, timeout_s: float = 5.0) -> None:
    """The listener writes line-buffered, so every finished line is on disk."""
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout_s)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout_s)


def listener_status(log_path: Path) -> str:
    """The listener's newest status line, or its last line (an error)."""
    try:
        lines = Path(log_path).read_text(errors="replace").splitlines()
    except OSError:
        return ""
    for line in reversed(lines):
        if "lines=" in line and "heartbeats=" in line:
            return line.replace("[relay_udp_listener] ", "")
    return lines[-1] if lines else ""


# --- remembering the last session ----------------------------------------------


def _last(out_root: Path) -> dict:
    try:
        return json.loads((Path(out_root) / "wizard_last.json").read_text())
    except (OSError, ValueError):
        return {}


def last_session(out_root: Path = Path("out")) -> Optional[str]:
    return _last(out_root).get("session")


def last_channel(out_root: Path = Path("out")) -> Optional[int]:
    ch = _last(out_root).get("channel")
    return int(ch) if ch else None


def remember_session(name: str, out_root: Path = Path("out"),
                     channel: Optional[int] = None) -> None:
    f = Path(out_root) / "wizard_last.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    data = {"session": name}
    if channel is not None:
        data["channel"] = channel
    f.write_text(json.dumps(data))


def default_channel(config: SessionConfig) -> int:
    """This session's channel from its notes, else the last one used, else 11."""
    return (session_channel(config.session_dir) or last_channel(config.out_root)
            or CALIBRATION_CHANNEL)


def list_test_sessions(recapture_dir: Path = Path("data/recapture")) -> List[str]:
    """Saved Test sessions, newest first (folders named test*)."""
    d = Path(recapture_dir)
    if not d.is_dir():
        return []
    found = [p for p in d.iterdir() if p.is_dir() and p.name.startswith("test")]
    return [p.name for p in sorted(found, key=lambda p: p.stat().st_mtime, reverse=True)]
