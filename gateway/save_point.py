"""Save the point just recorded into its own named folder.

    make save-point POINT=R01                       # Calibration point
    make save-point POINT=P3 SAVE_SESSION=data/recapture/test

After `check-point` says GOOD and `make listen` is stopped, this copies the
newest `make listen` session in data/ (every `A<n>_<stamp>.csv` sharing the
newest stamp) to `<session>/<POINT>/`. That is the folder shape
`gateway.session_import --src <session>` reads, so the day's recordings can
be imported without renaming anything by hand.

- POINT must be a Reference point (R01...) or Test position (P1...) of the
  layout, so a typo can't create a folder the import will never find.
- Files are copied, not moved, and each copy is checked by size; data/ keeps
  the originals as a backup.
- A point already saved is not overwritten. With --replace (a re-recorded
  point) the old folder is moved to `<session>/_superseded/<POINT>_<stamp>/`,
  which the import ignores.
- Refused unless `make listen` was restarted for this point: a recording
  (stamp) already saved under another point is rejected, since its first
  Beacon Records belong to that other point.
- Refused when the Beacon was heard for less than 4:30 (30 s settle plus
  the 4 min the import keeps), the `check-point` GOOD length. --force
  overrides it; the log row then says SHORT.
- Every save appends one row to `<session>/points_log.csv` (point, stamp,
  rows per Anchor, time, note): the session's field log.
"""

from __future__ import annotations

import argparse
import csv
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Sequence

from gateway.sim import load_layout, reference_grid

CAPTURE_NAME = re.compile(r"^(A\d+)_(.+)\.csv$")  # make listen: <Anchor>_<stamp>.csv
LOG_NAME = "points_log.csv"
LOG_FIELDS = ["point", "stamp", "anchors", "rows", "saved_at", "note"]
MIN_BEACON_S = 270.0   # 30 s settle + 4 min kept (session_import DEFAULT_TRIM)


def newest_session(data_dir: Path) -> List[Path]:
    """Every Anchor's Capture with the newest file's stamp, sorted by Anchor."""
    files = [p for p in data_dir.glob("A*_*.csv") if CAPTURE_NAME.match(p.name)]
    if not files:
        return []
    newest = max(files, key=lambda p: p.stat().st_mtime)
    stamp = CAPTURE_NAME.match(newest.name).group(2)
    return sorted(p for p in files if CAPTURE_NAME.match(p.name).group(2) == stamp)


def layout_points(layout_path: Path) -> List[str]:
    layout = load_layout(layout_path)
    return [n for n, _, _ in reference_grid(layout)] + list(layout.test_positions)


def layout_beacon_mac(layout_path: Path) -> Optional[str]:
    layout = load_layout(layout_path)
    return next((d.mac.lower() for d in layout.devices.values() if d.role == "beacon"), None)


def beacon_span_s(captures: Sequence[Path], mac: str) -> float:
    """Seconds from the first to the last Beacon Record over all Captures."""
    mac = mac.lower()
    times = []
    for path in captures:
        with open(path, newline="") as fh:
            for row in csv.DictReader(fh):
                fields = (row.get("line") or "").split(",")
                if len(fields) > 3 and fields[3].lower() == mac:
                    times.append(int(row["host_ns"]))
    return (max(times) - min(times)) / 1e9 if times else 0.0


def _saved_stamps(session_dir: Path) -> Dict[str, str]:
    """stamp -> point of every earlier save in this session's log."""
    log = session_dir / LOG_NAME
    if not log.exists():
        return {}
    with open(log, newline="") as fh:
        return {r["stamp"]: r["point"] for r in csv.DictReader(fh)}


def _rows(path: Path) -> int:
    with open(path, "rb") as fh:
        return max(sum(1 for _ in fh) - 1, 0)  # minus the header


def save_point(point: str, data_dir: Path, session_dir: Path, valid: Sequence[str],
               expect_anchors: int = 4, replace: bool = False,
               note: str = "", beacon_mac: Optional[str] = None,
               min_beacon_s: float = MIN_BEACON_S,
               force: bool = False) -> Dict[str, object]:
    """Copy the newest session to <session_dir>/<point>/; returns a summary.
    Raises ValueError for a bad point, no recording, or an existing folder."""
    if point not in valid:
        raise ValueError(f"{point} is not a point of the layout. Valid: {', '.join(valid)}")
    captures = newest_session(data_dir)
    if not captures:
        raise ValueError(f"no make listen Captures (A<n>_<stamp>.csv) in {data_dir}")
    stamp = CAPTURE_NAME.match(captures[0].name).group(2)

    earlier = _saved_stamps(session_dir).get(stamp)
    if earlier is not None and earlier != point:
        raise ValueError(
            f"recording {stamp} was already saved as {earlier}: make listen was not "
            f"restarted for {point}. Ctrl-C make listen, start it again, and record "
            f"{point} from the beginning.")
    span = beacon_span_s(captures, beacon_mac) if beacon_mac else None
    short = span is not None and span < min_beacon_s
    if short and not force:
        raise ValueError(
            f"the Beacon was heard for only {span / 60:.1f} min (need "
            f"{min_beacon_s / 60:.1f}). Keep recording until check-point says GOOD; "
            f"--force (FORCE=1) saves it anyway, marked SHORT.")
    if short:
        note = f"SHORT {span / 60:.1f} min. {note}".strip()

    dest = session_dir / point
    if dest.exists() and any(dest.iterdir()):
        if not replace:
            raise ValueError(f"{dest} already holds a recording. Re-recorded? "
                             f"Run again with --replace (REPLACE=1).")
        old = sorted(dest.glob("A*_*.csv"))
        old_stamp = CAPTURE_NAME.match(old[0].name).group(2) if old else "unknown"
        superseded = session_dir / "_superseded" / f"{point}_{old_stamp}"
        superseded.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(dest), str(superseded))
    dest.mkdir(parents=True, exist_ok=True)

    rows: Dict[str, int] = {}
    for src in captures:
        target = dest / src.name
        shutil.copy2(src, target)
        if target.stat().st_size != src.stat().st_size:
            raise OSError(f"copy of {src.name} is incomplete")
        rows[CAPTURE_NAME.match(src.name).group(1)] = _rows(target)

    missing = expect_anchors - len(rows)
    log = session_dir / LOG_NAME
    new_log = not log.exists()
    with open(log, "a", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=LOG_FIELDS)
        if new_log:
            w.writeheader()
        w.writerow({"point": point, "stamp": stamp, "anchors": len(rows),
                    "rows": " ".join(f"{a}={n}" for a, n in rows.items()),
                    "saved_at": datetime.now().isoformat(timespec="seconds"),
                    "note": note})
    return {"point": point, "stamp": stamp, "dest": dest, "rows": rows,
            "missing_anchors": max(missing, 0), "beacon_s": span}


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("point", help="Reference point (R01...) or Test position (P1...)")
    ap.add_argument("--data", type=Path, default=Path("data"),
                    help="where make listen writes (default: data)")
    ap.add_argument("--session", type=Path, default=Path("data/recapture/calibration"),
                    help="session folder the point folders go in")
    ap.add_argument("--layout", type=Path, default=Path("layouts/techhub_trial_4p8.yaml"))
    ap.add_argument("--anchors", type=int, default=4, help="Anchors expected (default 4)")
    ap.add_argument("--replace", action="store_true",
                    help="point re-recorded: move the old folder to _superseded/")
    ap.add_argument("--note", default="", help="field note for points_log.csv")
    ap.add_argument("--force", action="store_true",
                    help="save a recording shorter than 4:30 (logged as SHORT)")
    args = ap.parse_args(argv)

    try:
        s = save_point(args.point, args.data, args.session, layout_points(args.layout),
                       args.anchors, args.replace, args.note,
                       beacon_mac=layout_beacon_mac(args.layout), force=args.force)
    except (ValueError, OSError) as exc:
        print(f"[save-point] NOT SAVED: {exc}", file=sys.stderr)
        return 1
    beacon = "" if s["beacon_s"] is None else f", Beacon heard {s['beacon_s'] / 60:.1f} min"
    print(f"[save-point] {s['point']} saved -> {s['dest']}  (session {s['stamp']}{beacon})")
    for anchor, n in s["rows"].items():
        print(f"  {anchor}: {n} rows")
    if s["missing_anchors"]:
        print(f"[save-point] WARNING: only {len(s['rows'])} Anchors recorded; "
              f"note it and consider re-recording this point.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
