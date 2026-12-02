import os
import time
from pathlib import Path

from gateway.clean_session import main, plan


def _touch(p: Path, age_s: float = 3600) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("x")
    t = time.time() - age_s
    os.utime(p, (t, t))
    return p


def _data(tmp_path: Path) -> Path:
    d = tmp_path / "data"
    _touch(d / "A1_20261202_101259.csv")
    _touch(d / "recapture" / "calibration" / "R01" / "A1_s.csv")
    _touch(d / "recapture" / "calibration" / "points_log.csv")
    _touch(d / "recapture" / "P02" / "A1_old.csv")
    _touch(d / "tests-2026-11-05" / "A1_t.csv")
    _touch(d / "4-sniffer-1-beacon-mode-irl" / "compiled_data" / "p1" / "data_p1.zip")
    _touch(d / "drive-download-20261029T051856Z-1-001" / "A1.csv")
    return d


def test_plan_keeps_the_pilot(tmp_path):
    d = _data(tmp_path)
    names = {p.relative_to(d).as_posix() for p in plan(d, d / "recapture")}
    assert names == {"A1_20261202_101259.csv", "recapture/calibration",
                     "recapture/P02", "tests-2026-11-05"}


def test_dry_run_moves_nothing(tmp_path):
    d = _data(tmp_path)
    assert main(["--data", str(d), "--session", str(d / "recapture")]) == 0
    assert (d / "A1_20261202_101259.csv").exists()


def test_confirm_archives_and_leaves_empty_calibration(tmp_path):
    d = _data(tmp_path)
    assert main(["--data", str(d), "--session", str(d / "recapture"), "--yes"]) == 0
    archived = next((d / "_archive").iterdir())
    assert (archived / "recapture" / "calibration" / "R01" / "A1_s.csv").exists()
    assert (archived / "A1_20261202_101259.csv").exists()
    assert list((d / "recapture" / "calibration").iterdir()) == []
    assert (d / "4-sniffer-1-beacon-mode-irl" / "compiled_data" / "p1" / "data_p1.zip").exists()
    assert (d / "drive-download-20261029T051856Z-1-001" / "A1.csv").exists()


def test_refuses_while_recording(tmp_path):
    d = _data(tmp_path)
    _touch(d / "A2_20261202_101259.csv", age_s=1)
    assert main(["--data", str(d), "--session", str(d / "recapture"), "--yes"]) == 1
    assert (d / "A2_20261202_101259.csv").exists()
