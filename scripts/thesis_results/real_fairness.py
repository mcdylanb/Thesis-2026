"""Fairness arms on the real 2 Dec 2026 Test Trials (5 x 5-tile layout).

Usage: uv run --extra scout python scripts/thesis_results/real_fairness.py

Same protocol as fairness.py (Chapter V, simulation), on the real sessions:
each out/recapture_<name>/ holds calibration/ + test/ from `make
import-session` and the `make eval-real` output (radio map, windows,
scout.pt) in <eval>. Arms, all on the same Radio map and test windows:

  centre              always the middle of the area, on the windows k-NN
                      can score (a floor any method must beat)
  baseline            k-NN, k=3, one window at a time
  baseline_tuned      k chosen by leave-one-Reference-point-out on the
                      Calibration session only (fairness.tune_k)
  baseline_tuned_mem  baseline_tuned + running mean over the Trial
  scout               the trained Scout's fallback estimate
  scout_mem           scout + the same running mean
  proposed            from <eval>/proposed.json (Scout + Sniper, gate 0.6)

Writes scripts/thesis_results/results/real_fairness.json and prints a table.
"""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fairness import K_GRID, RunningMean, ScoutOnly, tune_k  # noqa: E402

from gateway.evaluate import evaluate  # noqa: E402
from gateway.io import read_jsonl  # noqa: E402
from gateway.knn import KnnLocalizer  # noqa: E402
from gateway.radiomap import RadioMap  # noqa: E402
from gateway.scout import MdnScout  # noqa: E402
from gateway.sim import load_layout  # noqa: E402

LAYOUT = Path("layouts/techhub_tiles_5x5.yaml")
SESSIONS = {   # name: (session dir, eval dir)
    "beacon": ("out/recapture_tiles", "out/recapture_tiles/eval"),
    "iphone": ("out/recapture_iphone", "out/recapture_iphone/eval_gate0.6"),
    "laptop_multi": ("out/recapture_multi_laptop", "out/recapture_multi_laptop/eval_gate0.6"),
    "iphone_multi": ("out/recapture_multi_iphone", "out/recapture_multi_iphone/eval_gate0.6"),
}


class Centre:
    """The middle of the area, only where `gate` (k-NN) gives an estimate."""

    def __init__(self, layout, gate):
        self.xy, self.gate = (layout.width_m / 2, layout.height_m / 2), gate

    def estimate(self, window):
        return self.xy if self.gate.estimate(window) is not None else None


def loo_mae(rm, cal_windows, truth, k):
    """The Calibration session's own leave-one-point-out error at k."""
    from gateway.evaluate import windows_by_trial
    per, errs = windows_by_trial(cal_windows, truth), []
    for trial in truth["trials"]:
        held = rm.points.pop(trial["id"], None)
        if held is None:
            continue
        try:
            knn = KnnLocalizer(rm, k=k)
            errs += [float(np.hypot(e[0] - held.x, e[1] - held.y))
                     for e in (knn.estimate(w) for w in per[trial["id"]]) if e]
        finally:
            rm.points[trial["id"]] = held
    return float(np.mean(errs)), len(errs)


def main():
    layout, out = load_layout(LAYOUT), {}
    for name, (sdir, edir) in SESSIONS.items():
        sdir, edir = Path(sdir), Path(edir)
        rm = RadioMap.load(edir / "radio_map.json")
        _, test = read_jsonl(edir / "test_windows.jsonl")
        _, cal = read_jsonl(edir / "calibration_windows.jsonl")
        truth = json.loads((sdir / "test" / "ground_truth.json").read_text())
        cal_truth = json.loads((sdir / "calibration" / "ground_truth.json").read_text())
        k = tune_k(edir, sdir)
        scout = MdnScout.load(edir / "scout.pt")
        knn3, knnk = KnnLocalizer(rm, k=3), KnnLocalizer(rm, k=k)
        arms = {
            "centre": Centre(layout, knn3),
            "baseline": knn3,
            "baseline_tuned": knnk,
            "baseline_tuned_mem": RunningMean(knnk),
            "scout": ScoutOnly(scout),
            "scout_mem": RunningMean(ScoutOnly(scout)),
        }
        row = {a: evaluate(loc, test, truth, layout)["overall"] for a, loc in arms.items()}
        row["proposed"] = json.loads((edir / "proposed.json").read_text())["proposed"]["overall"]
        row["k_tuned"] = k
        row["calibration_loo_mae_m"] = {kk: loo_mae(rm, cal, cal_truth, kk)[0] for kk in K_GRID}
        out[name] = row
    res = Path(__file__).resolve().parent / "results" / "real_fairness.json"
    res.write_text(json.dumps(out, indent=2))
    arms = ["centre", "baseline", "baseline_tuned", "baseline_tuned_mem", "scout", "scout_mem", "proposed"]
    print(f"{'device':<14}{'k':>3}  " + "".join(f"{a:>20}" for a in arms))
    for name, row in out.items():
        cells = []
        for a in arms:
            m = row.get(a)
            text = "-" if not m or m.get("mae_m") is None else f"{m['mae_m']:.2f} m / {m['n_estimates']}"
            cells.append(f"{text:>20}")
        print(f"{name:<14}{row['k_tuned']:>3}  " + "".join(cells))
    print("\ncalibration leave-one-point-out MAE by k:",
          {k: round(v, 2) for k, v in out["beacon"]["calibration_loo_mae_m"].items()})
    print(f"wrote {res}")


if __name__ == "__main__":
    main()
