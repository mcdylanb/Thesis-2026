"""Where a session stands, and what to do next (the wizard's engine).

    python -m gateway.wizard status      # print it
    python -m gateway.wizard             # step through it with the arrow keys

Two kinds of session, both one folder of saved points as `save_point`
writes them:

- a **Test session**, `data/recapture/test_*/P1...`: Test positions, scored
  by k-NN, the Scout and the proposed system into `out/recapture_<...>/`;
- a **Calibration session**, `data/recapture/calibration_*/R01...`: the
  Reference points, imported and checked by `gateway.calibration_report`
  (holes, Anchor coverage). A finished Calibration can be chosen as the
  Radio map that Test sessions score against.

Everything here is worked out from those folders: there is no separate
progress file that could drift from what is on disk, so a session can be
left and picked up again at any time. Only two choices are remembered, in
`out/wizard_last.json`: the last session and channel, and which Calibration
Test sessions use.

The accepted 2 Dec Calibration, `data/recapture/calibration`, is opened
read-only: it can be reported on and chosen, never recorded into.

This module has no screen code. It reads the state (`read_state`), says
what comes next (`next_step`), builds the commands for every step from one
`SessionConfig` (so folder names can't disagree between steps), records
(`Recorder`), runs the pre-flight checks and the imports, describes where a
point is on the floor (`placement`, `mini_map`), and reads results back.
`gateway.wizard` draws it.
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
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from gateway.save_point import CAPTURE_NAME, LOG_NAME
from gateway.sim import Layout, load_layout, reference_grid

TILES_LAYOUT = Path("layouts/techhub_tiles_5x5.yaml")
GATEWAY_IP = "192.168.0.197"
ROUTER_IP = "192.168.0.1"
UDP_PORT = 5555
# Scored twice: at ADR-0002's stability gate, and without it (Sniper always on).
GATES: Tuple[Tuple[str, float], ...] = (("eval_gate0.6", 0.6), ("eval_gate0", 0.0))
MAC_RE = re.compile(r"^[0-9a-f]{2}(:[0-9a-f]{2}){5}$")
CALIBRATION_CHANNEL = 11     # the 2 Dec Calibration (Radio map) was recorded on 11
CHANNEL_NOTE = re.compile(r"\bch\s?(\d{1,2})\b", re.IGNORECASE)
ACCEPTED_CALIBRATION = "calibration"          # data/recapture/calibration, 2 Dec
ACCEPTED_CALIBRATION_OUT = "recapture_tiles"  # where the runbook imports it
KINDS = ("test", "calibration")

INSTRUCTIONS = """\
Before you record (runbook steps 2-9, docs/wireless-capture-runbook.md):

  1. TP-Link MP700 on, 2.4 GHz channel {channel} fixed (not Auto), AP isolation off.
  2. Laptop on TP-Link_40F1 at 192.168.0.197 (manual IP), VPN off,
     network profile Private, Python allowed through the firewall.
  3. Relay powered; its Serial Monitor closed.
  4. Anchors A1-A4 on their stands, on power banks, all on channel {channel}
     (`WIFI_CHANNEL` in the Anchor firmware; the Relay follows the TP-Link).
  5. Beacon on, channel {channel}, its MAC under `beacon:` in the layout.

Finding a point on the floor: coordinates are metres from the origin, the
outer corner of the tile area next to A4; x runs from A4 towards A3, y from
A4 towards A1; one floor tile is {tile:g} m. Reference points (R..) and the
Anchors sit on tile corners, Test positions (P..) on tile centres. The
Record screen names the marks around each point.

{map}

For every {point_word}:

  - Put the Beacon on the spot the wizard shows, then stand back:
    a body between the Beacon and an Anchor costs several dB.
  - The wizard starts a fresh listener, shows the live verdict and stops
    by itself at GOOD (about 4:30, 30+ sufficient windows). Then it saves
    the point, once.
  - WEAK means fewer than 3 Anchors hear the Beacon well: check power,
    antennas and line of sight. If it stays weak, save anyway with a note.

{closing}
"""

_CLOSING = {
    "test": ("You can score at any time with the positions saved so far; all four\n"
             "Test positions, 3 Trials each, is what ADR-0003 asks for a thesis result."),
    "calibration": ("When the points are saved, run the radio map report: it lists every\n"
                    "point with fewer than 30 sufficient windows, to record again while the\n"
                    "set-up is still standing. Then choose 'Use this Calibration' so Test\n"
                    "sessions score against it. Test sessions must use the same channel."),
}


def infer_kind(name: str) -> str:
    return "calibration" if name.startswith("calibration") else "test"


def out_dir_for(name: str, out_root: Path) -> Path:
    """Where a session's imports and results go:
    calibration -> out/recapture_tiles (the runbook's), test_beacon2 ->
    out/recapture_beacon2, calibration_20261210 -> out/recapture_calibration_20261210."""
    if name == ACCEPTED_CALIBRATION:
        return Path(out_root) / ACCEPTED_CALIBRATION_OUT
    stem = name[len("test_"):] if name.startswith("test_") else name
    return Path(out_root) / f"recapture_{stem}"


@dataclass
class SessionConfig:
    """Every path of one session, so each step uses the same names."""
    name: str                                       # e.g. test_beacon2, calibration_20261210
    kind: str = ""                                  # "" -> from the name
    channel: int = CALIBRATION_CHANNEL              # Wi-Fi channel of this session
    layout: Path = TILES_LAYOUT
    device: str = "beacon"
    data_dir: Path = Path("data")
    recapture_dir: Path = Path("data/recapture")
    out_root: Path = Path("out")
    calibration_name: str = ACCEPTED_CALIBRATION    # Radio map a Test session scores against

    def __post_init__(self):
        if not self.kind:
            self.kind = infer_kind(self.name)
        if self.kind not in KINDS:
            raise ValueError(f"kind must be one of {KINDS}")

    @property
    def session_dir(self) -> Path:
        return Path(self.recapture_dir) / self.name

    @property
    def out_dir(self) -> Path:
        return out_dir_for(self.name, self.out_root)

    @property
    def read_only(self) -> bool:
        """The accepted 2 Dec Calibration: report on it, never record into it."""
        return self.kind == "calibration" and self.name == ACCEPTED_CALIBRATION

    @property
    def calibration_src(self) -> Path:
        return Path(self.recapture_dir) / self.calibration_name

    @property
    def calibration_out(self) -> Path:
        return out_dir_for(self.calibration_name, self.out_root)

    def calibration_config(self) -> "SessionConfig":
        """The Calibration session this Test session scores against."""
        return replace(self, name=self.calibration_name, kind="calibration")

    @property
    def point_word(self) -> str:
        return "Test position" if self.kind == "test" else "Reference point"


def instructions(config: SessionConfig, layout: Optional[Layout] = None) -> str:
    layout = layout or load_layout(config.layout)
    return INSTRUCTIONS.format(channel=config.channel, tile=tile_size(layout),
                               map=mini_map(layout), point_word=config.point_word,
                               closing=_CLOSING[config.kind])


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


def calibration_channel(config: SessionConfig) -> int:
    """The channel the Radio map in use was recorded on (11 for the 2 Dec one)."""
    return session_channel(config.calibration_src) or CALIBRATION_CHANNEL


def channel_warning(config: SessionConfig) -> Optional[str]:
    """A Test session on another channel than its Radio map carries a channel
    change into its results (as the 2 Dec phone Trials on channel 6 did)."""
    if config.kind != "test":
        return None
    cal = calibration_channel(config)
    if config.channel == cal:
        return None
    return (f"Channel {config.channel} differs from the Calibration's channel {cal} "
            f"({config.calibration_name}): the results include a channel change; "
            "state it next to the numbers.")


# --- where a point is ----------------------------------------------------------


def positions(config: SessionConfig, layout: Layout) -> List[Tuple[str, float, float]]:
    """The points this kind of session records, in layout order."""
    if config.kind == "test":
        return [(n, x, y) for n, (x, y) in layout.test_positions.items()]
    return list(reference_grid(layout))


def _marks(layout: Layout) -> Dict[str, Tuple[float, float]]:
    """Every named spot on a tile corner: the Anchors and the Reference points."""
    marks = dict(layout.anchors)
    marks.update({n: (x, y) for n, x, y in reference_grid(layout)})
    return marks


def tile_size(layout: Layout) -> float:
    """The floor tile: the smallest spacing between two marks on one line."""
    pts = list(_marks(layout).values())
    gaps = [abs(a[0] - b[0]) for a in pts for b in pts if abs(a[1] - b[1]) < 1e-6]
    gaps += [abs(a[1] - b[1]) for a in pts for b in pts if abs(a[0] - b[0]) < 1e-6]
    gaps = [g for g in gaps if g > 1e-6]
    return round(min(gaps), 3) if gaps else (layout.grid_spacing_m or 0.6)


def _at(spots: Dict[str, Tuple[float, float]], x: float, y: float) -> Optional[str]:
    for name, (sx, sy) in spots.items():
        if abs(sx - x) < 1e-6 and abs(sy - y) < 1e-6:
            return name
    return None


def placement(layout: Layout, name: str) -> str:
    """Where `name` is on the floor, in words a person can find."""
    spots = {**_marks(layout), **layout.test_positions}
    if name not in spots:
        raise KeyError(f"{name} is not a point of {layout.path}")
    x, y = spots[name]
    tile = tile_size(layout)
    count = (f"counted from the origin corner: {x / tile:g} tiles along x "
             f"(towards A3), {y / tile:g} along y (towards A1)")
    marks = _marks(layout)
    if name in marks:   # on a tile corner
        nbrs_x = [n for n in (_at(marks, x - tile, y), _at(marks, x + tile, y)) if n]
        nbrs_y = [n for n in (_at(marks, x, y - tile), _at(marks, x, y + tile)) if n]
        parts = []
        if nbrs_x:
            parts.append(f"{' and '.join(nbrs_x)} along x")
        if nbrs_y:
            parts.append(f"{' and '.join(nbrs_y)} along y")
        between = f"; next to {', '.join(parts)}" if parts else ""
        return f"On the {name} mark, a tile corner{between} ({count})."
    h = tile / 2
    corners = [_at(marks, x + dx, y + dy) for dx in (-h, h) for dy in (-h, h)]
    if all(corners):
        anchors = [c for c in corners if c in layout.anchors]
        others = [c for c in corners if c not in layout.anchors]
        order = anchors + sorted(others)
        near = f" next to {anchors[0]}" if anchors else ""
        return (f"Centre of the tile{near}: the middle of {', '.join(order[:-1])} "
                f"and {order[-1]} ({math.hypot(h, h):.2f} m from each; {count}).")
    return f"At ({x:g}, {y:g}) m, {count}."


def mini_map(layout: Layout, highlight: Optional[str] = None) -> str:
    """The tile area as ASCII: Anchors and R marks on corners, P on centres,
    `highlight` shown as *NAME*. Rows run from the A1 side (top) to the A4
    side (bottom), so the origin is bottom left."""
    tile = tile_size(layout)
    nx = int(round(layout.width_m / tile))
    ny = int(round(layout.height_m / tile))
    marks = _marks(layout)
    width = 7

    def token(name: Optional[str], filler: str) -> str:
        if name is None:
            return filler
        return f"*{name}*" if name == highlight else name

    def place(row: List[str], col: int, text: str) -> None:
        start = max(0, col - len(text) // 2)
        for i, ch in enumerate(text):
            if start + i < len(row):
                row[start + i] = ch

    lines = []
    left = 6
    for j in range(ny, -1, -1):
        y = j * tile
        row = list(" " * left + "-" * (nx * width + 1))
        for i in range(nx + 1):
            place(row, left + i * width, token(_at(marks, i * tile, y), "+"))
        lines.append(f"{y:4.1f}" + "".join(row)[4:])   # y label in the left margin
        if j > 0:
            yc = y - tile / 2
            row = list(" " * (left + nx * width + 1))
            for i in range(nx + 1):
                row[left + i * width] = "|"
            for i in range(nx):
                name = _at(layout.test_positions, (i + 0.5) * tile, yc)
                if name:
                    place(row, left + i * width + width // 2, token(name, ""))
            lines.append("".join(row))
    axis = list(" " * (left + nx * width + 4))
    for i in range(nx + 1):
        place(axis, left + i * width, f"{i * tile:g}")
    lines.append("".join(axis).rstrip() + "  x (m) -> towards A3")
    lines.insert(0, "y (m) ^ towards A1")
    lines.append("origin (0, 0) bottom left, the outer corner next to A4")
    return "\n".join(lines)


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
    processed_points: List[str]      # Trials in out_dir/<kind>/ground_truth.json
    outputs: Dict[str, Optional[float]] = field(default_factory=dict)  # output -> mtime
    report: Optional[dict] = None    # calibration: out_dir/report/report.json
    calibration_ready: bool = False  # test: the chosen Calibration imported
    calibration_src_ready: bool = False  # test: its recordings present

    @property
    def saved(self) -> List[str]:
        return [p.name for p in self.points if p.saved]

    @property
    def unsaved(self) -> List[str]:
        return [p.name for p in self.points if not p.saved]

    @property
    def outputs_fresh(self) -> bool:
        """Every output made, on exactly the saved points, after the newest
        recording."""
        if not self.saved or sorted(self.processed_points) != sorted(self.saved):
            return False
        newest = max(p.recorded_mtime for p in self.points if p.saved)
        return all(t is not None and t >= newest for t in self.outputs.values())

    @property
    def holes(self) -> List[Tuple[str, int, str]]:
        """Calibration points the fresh report flags (point, sufficient, hole)."""
        if self.config.kind != "calibration" or not self.report or not self.outputs_fresh:
            return []
        pts = self.report.get("points", {})
        return [(p, pts[p]["n_sufficient"], pts[p]["hole"]) for p in self.report.get("recapture", [])
                if p in pts]


def _log_rows(session_dir: Path) -> Dict[str, dict]:
    """point -> its newest row in points_log.csv."""
    log = session_dir / LOG_NAME
    if not log.exists():
        return {}
    with open(log, newline="") as fh:
        return {r["point"]: r for r in csv.DictReader(fh)}


def _captures(folder: Path) -> List[Path]:
    if not folder.is_dir():
        return []
    return [c for c in folder.glob("A*_*.csv") if CAPTURE_NAME.match(c.name)]


def saved_points(session_dir: Path, names: Sequence[str]) -> List[str]:
    return [n for n in names if _captures(Path(session_dir) / n)]


def _truth_ids(path: Path) -> List[str]:
    if not path.exists():
        return []
    return [t["id"] for t in json.loads(path.read_text())["trials"]]


def read_state(config: SessionConfig, layout: Optional[Layout] = None) -> SessionState:
    layout = layout or load_layout(config.layout)
    log = _log_rows(config.session_dir)
    points = []
    for name, x, y in positions(config, layout):
        p = PointStatus(name, x, y)
        captures = _captures(config.session_dir / name)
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

    out = config.out_dir
    if config.kind == "test":
        outputs = {}
        for gate, _ in GATES:
            f = out / gate / "proposed.json"
            outputs[gate] = f.stat().st_mtime if f.exists() else None
        return SessionState(
            config=config, points=points,
            processed_points=_truth_ids(out / "test" / "ground_truth.json"),
            outputs=outputs,
            calibration_ready=(config.calibration_out / "calibration"
                               / "ground_truth.json").exists(),
            calibration_src_ready=config.calibration_src.is_dir(),
        )
    report_file = out / "report" / "report.json"
    report = json.loads(report_file.read_text()) if report_file.exists() else None
    return SessionState(
        config=config, points=points,
        processed_points=_truth_ids(out / "calibration" / "ground_truth.json"),
        outputs={"report": report_file.stat().st_mtime if report_file.exists() else None},
        report=report,
    )


@dataclass
class Step:
    action: str                  # record | score | report | use | results
    point: Optional[str]
    advice: str


def _accepted(note: str) -> bool:
    """A point the team already chose to keep as weak or short."""
    return bool(re.search(r"\b(WEAK|SHORT|NO BEACON)\b", note or ""))


def next_step(state: SessionState) -> Step:
    """The one thing to do next, in plain words."""
    cfg = state.config
    by_name = {p.name: p for p in state.points}
    process = "score" if cfg.kind == "test" else "report"
    process_words = ("score now" if cfg.kind == "test"
                     else "run the radio map report now")
    if cfg.read_only:
        if not state.outputs_fresh:
            return Step("report", None, "The accepted 2 Dec Calibration (read-only): "
                                        "run its radio map report.")
        if cfg.calibration_name != cfg.name:
            return Step("use", None, "Report up to date. Use this Calibration for Test "
                                     "sessions, or view the report.")
        return Step("results", None, "Report up to date: view it.")
    if state.unsaved:
        p = by_name[state.unsaved[0]]
        advice = (f"Record {p.name}: put the {cfg.device.capitalize()} at "
                  f"({p.x:g}, {p.y:g}) m, stand back, then start recording.")
        if state.saved and not state.outputs_fresh:
            n = len(state.saved)
            noun = "position" if cfg.kind == "test" else "point"
            advice += f" Or {process_words} with the {n} saved {noun}{'s' if n != 1 else ''}."
        return Step("record", p.name, advice)
    if not state.outputs_fresh:
        what = "import and score them" if cfg.kind == "test" else "run the radio map report"
        return Step(process, None, f"All {cfg.point_word}s are saved: {what}.")
    if cfg.kind == "calibration":
        for point, sufficient, _ in state.holes:
            if not _accepted(by_name[point].note):
                return Step("record", point,
                            f"Record {point} again: {sufficient} sufficient windows "
                            f"(need 30). Check the weak Anchors first.")
        if cfg.calibration_name != cfg.name:
            return Step("use", None, "Report up to date. Use this Calibration as the "
                                     "Radio map for Test sessions.")
        return Step("results", None, "This Calibration is the Radio map in use. Record "
                                     "a Test session next (same channel).")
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


def _py(args: List[str], extras: Sequence[str] = ()) -> Command:
    uv = ["uv", "run"] + [a for e in extras for a in ("--extra", e)] + ["python"]
    return Command([sys.executable, *args], _show([*uv, *args]))


def listen_command(config: SessionConfig, port: int = UDP_PORT) -> Command:
    args = ["scripts/relay_udp_listener.py", "--bind-ip", "0.0.0.0",
            "--port", str(port), "--outdir", _posix(config.data_dir)]
    return Command([sys.executable, "-u", *args], _show(["uv", "run", "python", *args]))


def check_command(config: SessionConfig, mac: Optional[str] = None) -> Command:
    args = ["-m", "gateway.check_point", "--data", _posix(config.data_dir),
            "--layout", _posix(config.layout)]
    if mac:
        args += ["--beacon", mac]
    return _py(args)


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
    return _py(args)


def import_calibration_command(cal: SessionConfig, points: Sequence[str]) -> Command:
    args = ["-m", "gateway.session_import", "--src", _posix(cal.session_dir),
            "--out", _posix(cal.out_dir), "--layout", _posix(cal.layout),
            "--session", "calibration", "--points", *points]
    return _py(args)


def import_test_command(config: SessionConfig, points: Sequence[str]) -> Command:
    args = ["-m", "gateway.session_import", "--src", _posix(config.session_dir),
            "--out", _posix(config.out_dir), "--layout", _posix(config.layout),
            "--session", "test", "--points", *points]
    if config.device != "beacon":
        args += ["--device", config.device]
    return _py(args)


def report_command(cal: SessionConfig) -> Command:
    args = ["-m", "gateway.calibration_report", "--session",
            _posix(cal.out_dir / "calibration"), "--out", _posix(cal.out_dir / "report")]
    return _py(args)


def score_command(config: SessionConfig, gate: str, min_stability: float) -> Command:
    args = ["-m", "gateway.sniper", "--sim", _posix(config.out_dir),
            "--layout", _posix(config.layout), "--out", _posix(config.out_dir / gate),
            "--min-stability", f"{min_stability:g}"]
    return _py(args, extras=("scout",))


def next_commands(state: SessionState) -> List[Command]:
    """What to type by hand for the next step (what `status` prints)."""
    step, cfg = next_step(state), state.config
    if step.action == "record":
        return [listen_command(cfg), check_command(cfg),
                save_command(cfg, step.point, note=f"{cfg.device}, ch{cfg.channel}",
                             replace=step.point in state.saved,
                             force=cfg.device != "beacon")]
    if step.action == "score":
        return score_plan(state)
    if step.action == "report":
        return report_plan(state)
    return []


def _calibration_points(cal: SessionConfig, layout: Layout) -> List[str]:
    return saved_points(cal.session_dir, [n for n, _, _ in positions(cal, layout)])


def score_plan(state: SessionState) -> List[Command]:
    """Import and score the saved positions (calibration copied in between,
    which `prepare_score_dir` does in-process)."""
    cfg = state.config
    cal = cfg.calibration_config()
    cmds = []
    if not state.calibration_ready:
        cmds.append(import_calibration_command(
            cal, _calibration_points(cal, load_layout(cfg.layout))))
    cmds.append(import_test_command(cfg, state.saved))
    copy = (f"Remove-Item -Recurse -ErrorAction SilentlyContinue {_posix(cfg.out_dir / 'calibration')}; "
            f"Copy-Item -Recurse {_posix(cfg.calibration_out / 'calibration')} "
            f"{_posix(cfg.out_dir)}/")
    cmds.append(Command([], copy))
    cmds += [score_command(cfg, gate, gate_value) for gate, gate_value in GATES]
    return cmds


def report_plan(state: SessionState) -> List[Command]:
    cfg = state.config
    return [import_calibration_command(cfg, state.saved), report_command(cfg)]


# --- imports -------------------------------------------------------------------


def ensure_calibration_import(cal: SessionConfig, layout: Layout,
                              log: Callable[[str], None] = print) -> List[str]:
    """Import a Calibration session's saved points into <out>/calibration,
    unless that import already holds exactly those points and is newer than
    their recordings. Returns the imported points."""
    from gateway.session_import import DEFAULT_TRIM, import_session

    names = [n for n, _, _ in positions(cal, layout)]
    points = saved_points(cal.session_dir, names)
    if not points:
        raise FileNotFoundError(f"no saved Reference points in {cal.session_dir}")
    dest = cal.out_dir / "calibration"
    truth = dest / "ground_truth.json"
    newest = max(c.stat().st_mtime for p in points for c in _captures(cal.session_dir / p))
    if truth.exists() and sorted(_truth_ids(truth)) == sorted(points) \
            and truth.stat().st_mtime >= newest:
        return points
    if dest.exists():
        shutil.rmtree(dest)
    log(f"importing the Calibration {cal.name} ({len(points)} points) -> {dest}")
    import_session(cal.session_dir, layout, cal.out_dir, session="calibration",
                   points=points, trim=DEFAULT_TRIM)
    return points


def prepare_score_dir(config: SessionConfig, points: Sequence[str],
                      log: Callable[[str], None] = print) -> None:
    """Fill out_dir with test/ (only `points`) and a fresh copy of the chosen
    Calibration, ready for gateway.sniper. Only out_dir's own test/ and
    calibration/ folders are replaced; nothing under data/ is touched."""
    from gateway.session_import import DEFAULT_TRIM, import_session

    layout = load_layout(config.layout)
    cal = config.calibration_config()
    if not (cal.out_dir / "calibration" / "ground_truth.json").exists() or not cal.read_only:
        # The accepted import is kept as it is; a new Calibration follows its saves.
        ensure_calibration_import(cal, layout, log)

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
    log(f"copying the Calibration {cal.name} -> {out / 'calibration'}")
    shutil.copytree(cal.out_dir / "calibration", out / "calibration")


def prepare_report_dir(config: SessionConfig, log: Callable[[str], None] = print) -> List[str]:
    """Import this Calibration session's saved points for the report."""
    if config.kind != "calibration":
        raise ValueError("the radio map report is for Calibration sessions")
    return ensure_calibration_import(config, load_layout(config.layout), log)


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


@dataclass
class ReportRow:
    point: str
    x: float
    y: float
    windows: int
    sufficient: int
    hole: Optional[str]          # empty | below_30 | None
    heard: List[str]             # Anchors that heard the Beacon at this point


def read_report(report: dict) -> List[ReportRow]:
    rows = []
    for name, p in report.get("points", {}).items():
        heard = [a for a, v in sorted(p.get("anchors", {}).items()) if v.get("status") == "heard"]
        rows.append(ReportRow(name, p["x"], p["y"], p.get("n_windows", 0),
                              p.get("n_sufficient", 0), p.get("hole"), heard))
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
    if cfg.kind == "calibration":
        return CheckResult("Session folder", True,
                           f"{cfg.session_dir} (read-only)" if cfg.read_only
                           else f"{cfg.session_dir}")
    if state.calibration_ready:
        return CheckResult("Calibration (Radio map)", True,
                           f"{cfg.calibration_name}, imported at {cfg.calibration_out / 'calibration'}")
    if state.calibration_src_ready:
        return CheckResult("Calibration (Radio map)", True,
                           f"{cfg.calibration_src} (imported when you score)")
    return CheckResult("Calibration (Radio map)", False,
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


def start_listener(config: SessionConfig, log_path: Path,
                   port: int = UDP_PORT) -> subprocess.Popen:
    """The Relay listener as a child process, in its own process group so the
    wizard's Ctrl+C does not reach it: the wizard stops it itself."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = listen_command(config, port)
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


@dataclass
class RecorderUpdate:
    verdict: str                 # WAITING (no data yet) or a check_point verdict
    check: object                # gateway.check_point.PointCheck, or None while waiting
    waited_s: float              # since start()
    listener_status: str
    listener_died: bool
    has_data: bool


class Recorder:
    """One point's recording: a fresh listener, the live check_point verdict
    on that recording only, and a clean stop. No screen code, so the
    terminal wizard and a window app can share it."""

    def __init__(self, config: SessionConfig, layout: Layout, mac: str,
                 port: int = UDP_PORT, clock: Callable[[], float] = time.time):
        self.config, self.mac, self.port, self.clock = config, mac.lower(), port, clock
        self.anchors = sorted(layout.anchors)
        self.proc: Optional[subprocess.Popen] = None
        self.tail: Optional[FreshTail] = None
        self.log_path: Optional[Path] = None
        self.started = 0.0

    @property
    def command(self) -> Command:
        return listen_command(self.config, self.port)

    @property
    def stamp(self) -> Optional[str]:
        return self.tail.stamp if self.tail else None

    def start(self) -> None:
        before = capture_stamps(self.config.data_dir)
        self.log_path = Path(self.config.data_dir) / "_wizard" / \
            f"listener_{datetime.now():%Y%m%d_%H%M%S}.log"
        self.proc = start_listener(self.config, self.log_path, self.port)
        self.tail = FreshTail(self.config.data_dir, before)
        self.started = self.clock()

    def poll(self) -> RecorderUpdate:
        from gateway.check_point import assess

        if self.proc is None or self.tail is None:
            raise RuntimeError("start() the Recorder first")
        died = self.proc.poll() is not None
        records = self.tail.poll()
        status = listener_status(self.log_path)
        waited = self.clock() - self.started
        if not records:
            return RecorderUpdate("WAITING", None, waited, status, died, False)
        check = assess(records, self.mac, self.anchors, now=self.clock())
        return RecorderUpdate(check.state, check, waited, status, died, True)

    def stop(self) -> None:
        if self.proc is not None:
            stop_listener(self.proc)


# --- remembering choices ----------------------------------------------------------


def _last(out_root: Path) -> dict:
    try:
        return json.loads((Path(out_root) / "wizard_last.json").read_text())
    except (OSError, ValueError):
        return {}


def _remember(out_root: Path, **values) -> None:
    f = Path(out_root) / "wizard_last.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    data = _last(out_root)
    data.update({k: v for k, v in values.items() if v is not None})
    f.write_text(json.dumps(data))


def last_session(out_root: Path = Path("out")) -> Optional[str]:
    return _last(out_root).get("session")


def last_channel(out_root: Path = Path("out")) -> Optional[int]:
    ch = _last(out_root).get("channel")
    return int(ch) if ch else None


def remember_session(name: str, out_root: Path = Path("out"),
                     channel: Optional[int] = None) -> None:
    _remember(out_root, session=name, channel=channel)


def chosen_calibration(out_root: Path = Path("out")) -> str:
    """The Calibration Test sessions score against (default: the accepted one)."""
    return _last(out_root).get("calibration") or ACCEPTED_CALIBRATION


def choose_calibration(name: str, out_root: Path = Path("out")) -> None:
    _remember(out_root, calibration=name)


def default_channel(config: SessionConfig) -> int:
    """This session's channel from its notes; else a Test session follows its
    Calibration's channel and a Calibration the last one used; else 11."""
    own = session_channel(config.session_dir)
    if own:
        return own
    if config.kind == "test" and session_channel(config.calibration_src):
        return session_channel(config.calibration_src)
    return last_channel(config.out_root) or CALIBRATION_CHANNEL


def check_new_session_name(name: str, recapture_dir: Path = Path("data/recapture")) -> Optional[str]:
    """Why `name` can't be a new session, or None when it can."""
    name = name.strip()
    if not name or not all(c.isalnum() or c in "_-" for c in name):
        return "letters, digits, _ and - only"
    if name == ACCEPTED_CALIBRATION:
        return "that is the accepted 2 Dec Calibration (read-only): pick another name"
    return None


def list_sessions(recapture_dir: Path = Path("data/recapture"),
                  kind: Optional[str] = None) -> List[str]:
    """Saved sessions, newest first: folders named test* or calibration*."""
    d = Path(recapture_dir)
    if not d.is_dir():
        return []
    found = [p for p in d.iterdir() if p.is_dir()
             and (p.name.startswith("test") or p.name.startswith("calibration"))
             and (kind is None or infer_kind(p.name) == kind)]
    return [p.name for p in sorted(found, key=lambda p: p.stat().st_mtime, reverse=True)]
