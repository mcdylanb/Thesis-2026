"""Clear data/ before a Calibration session: archive, never delete.

    make clean-session              # dry run: lists what would move
    make clean-session CONFIRM=1    # moves it

Moves to `data/_archive/<YYYYMMDD_HHMMSS>/`, keeping each item's path under
data/:

- loose `make listen` Captures, `data/A<n>_<stamp>.csv` (they would confuse
  `check-point` and `save-point`, which read the newest session in data/);
- everything inside the session folder (`data/recapture/` by default), so
  the new session starts with an empty `calibration/` and a fresh
  `points_log.csv`;
- earlier test folders, `data/tests-*`.

Kept where they are: the October pilot (`4-sniffer-1-beacon-mode-irl`),
the Drive download, and `_archive/` itself. Refuses while a Capture in data/
was written in the last 30 s (a `make listen` is still recording): stop it
first.
"""

from __future__ import annotations

import argparse
import re
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Sequence

CAPTURE_NAME = re.compile(r"^A\d+_.+\.csv$")
KEEP = {"4-sniffer-1-beacon-mode-irl", "_archive"}
KEEP_PREFIX = ("drive-download-",)
ACTIVE_S = 30.0


def plan(data_dir: Path, session_dir: Path) -> List[Path]:
    """Every path under data_dir that the cleanup would move."""
    items: List[Path] = [p for p in sorted(data_dir.glob("A*_*.csv"))
                         if CAPTURE_NAME.match(p.name)]
    if session_dir.is_dir():
        items += sorted(p for p in session_dir.iterdir() if p.name != ".DS_Store")
    items += sorted(p for p in data_dir.glob("tests-*") if p.is_dir())
    return [p for p in items
            if p.name not in KEEP and not p.name.startswith(KEEP_PREFIX)]


def recently_written(data_dir: Path, within_s: float = ACTIVE_S) -> List[Path]:
    now = time.time()
    return [p for p in data_dir.glob("A*_*.csv")
            if CAPTURE_NAME.match(p.name) and now - p.stat().st_mtime < within_s]


def archive(items: Sequence[Path], data_dir: Path, stamp: Optional[str] = None) -> Path:
    dest_root = data_dir / "_archive" / (stamp or datetime.now().strftime("%Y%m%d_%H%M%S"))
    for p in items:
        target = dest_root / p.relative_to(data_dir)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(p), str(target))
    return dest_root


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--data", type=Path, default=Path("data"))
    ap.add_argument("--session", type=Path, default=Path("data/recapture"),
                    help="folder whose contents are archived (default data/recapture)")
    ap.add_argument("--yes", action="store_true", help="move (default: dry run)")
    args = ap.parse_args(argv)

    busy = recently_written(args.data)
    if busy:
        print(f"[clean-session] NOT CLEANED: {busy[0].name} was written in the last "
              f"{ACTIVE_S:.0f} s. Stop make listen first.", file=sys.stderr)
        return 1
    items = plan(args.data, args.session)
    if not items:
        print("[clean-session] nothing to archive; data/ is clean.")
        return 0
    print(f"[clean-session] {'moving' if args.yes else 'would move'} {len(items)} item(s) "
          f"to {args.data / '_archive'}/<now>/:")
    for p in items:
        print(f"  {p}")
    if not args.yes:
        print("[clean-session] dry run. Run again with CONFIRM=1 (--yes) to move them.")
        return 0
    dest = archive(items, args.data)
    (args.session / "calibration").mkdir(parents=True, exist_ok=True)
    print(f"[clean-session] archived to {dest}. Ready: {args.session / 'calibration'} is empty.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
