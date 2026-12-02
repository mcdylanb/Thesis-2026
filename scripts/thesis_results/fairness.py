"""Fairness arms for Chapter V, on the existing simulation runs.

Usage: python fairness.py <S> [scenario ...]
  <S>/code  gateway code the runs were made with (put it on PYTHONPATH)
  <S>/runs/<scenario>/s<seed>/{sim,eval}  outputs of runall.sh

Arms, all on the same radio map, Scout and test windows of each run:
  baseline            k-NN, k=3, one window at a time (the thesis baseline)
  baseline_tuned      k-NN with k chosen by leave-one-Reference-point-out on
                      the calibration session only (never on test windows)
  baseline_memory     baseline, estimate = running mean of its estimates
                      since the start of the Trial (same memory horizon as
                      the Sniper's particle filter)
  baseline_tuned_mem  baseline_tuned + the same running mean
  scout_memory        Scout fallback estimate + the same running mean
  proposed            Scout + Sniper as in the thesis (particles carry over)
  proposed_nomemory   proposed with the particle filter reset every window
  proposed_tuned      proposed with Sniper sigma, jitter and fallback
                      min_anchors chosen by the same leave-one-out protocol
  proposed_tuned_nomem  proposed_tuned, particle filter reset every window

Writes <S>/runs/fairness.json and prints a per-scenario table.
"""
import json
import statistics as st
import sys
from pathlib import Path

import numpy as np

import gateway.evaluate as _ev
from gateway.evaluate import evaluate, windows_by_trial
from gateway.io import read_jsonl
from gateway.knn import KnnLocalizer
from gateway.radiomap import RadioMap
from gateway.scout import MdnScout
from gateway.sim import load_layout
from gateway.sniper import ProposedLocalizer, SniperConfig

K_GRID = (1, 3, 5, 7, 9)

# Capture per-window errors: evaluate() passes each error list to metrics().
_calls = []
_orig_metrics = _ev.metrics


def _metrics(errors, *a, **kw):
    _calls.append([float(e) for e in errors])
    return _orig_metrics(errors, *a, **kw)


_ev.metrics = _metrics


class RunningMean:
    """Wraps a localizer: output = mean of its estimates since reset()."""

    def __init__(self, inner):
        self.inner, self.acc = inner, []

    def reset(self):
        self.acc = []
        if hasattr(self.inner, "reset"):
            self.inner.reset()

    def locate(self, window):
        loc = self.inner.locate(window) if hasattr(self.inner, "locate") else None
        if loc is None and not hasattr(self.inner, "locate"):
            est = self.inner.estimate(window)
            loc = None if est is None else {"x": est[0], "y": est[1]}
        if loc is None:
            return None
        self.acc.append((loc["x"], loc["y"]))
        x, y = np.mean(self.acc, axis=0)
        return {**loc, "x": float(x), "y": float(y)}


class ScoutOnly:
    """The proposed pipeline's fallback estimate (mean of the top kernel)."""

    def __init__(self, scout):
        self.scout = scout

    def locate(self, window):
        m = self.scout.predict(window)
        if m is None:
            return None
        x, y = m.mode_mean(self.scout.room)
        return {"x": x, "y": y}


class NoMemory:
    """Proposed pipeline with the particle set re-initialised every window."""

    def __init__(self, inner):
        self.inner = inner

    def reset(self):
        self.inner.reset()

    def locate(self, window):
        self.inner.reset()
        return self.inner.locate(window)


def tune_k(eval_dir: Path, sim_dir: Path) -> int:
    """Leave-one-Reference-point-out on the calibration session only."""
    rm = RadioMap.load(eval_dir / "radio_map.json")
    _, cal = read_jsonl(eval_dir / "calibration_windows.jsonl")
    truth = json.loads((sim_dir / "calibration" / "ground_truth.json").read_text())
    per = windows_by_trial(cal, truth)
    best = None
    for k in K_GRID:
        errs = []
        for trial in truth["trials"]:
            pid = next((p for p in rm.points if p == trial.get("point") or p == trial["id"]), None)
            if pid is None:
                continue
            held = rm.points.pop(pid)
            try:
                knn = KnnLocalizer(rm, k=k)
                for w in per[trial["id"]]:
                    est = knn.estimate(w)
                    if est is not None:
                        errs.append(float(np.hypot(est[0] - held.x, est[1] - held.y)))
            finally:
                rm.points[pid] = held
        mae = float(np.mean(errs)) if errs else float("inf")
        if best is None or mae < best[1]:
            best = (k, mae)
    return best[0]


SIGMA_GRID = (0.5, 1.0, 2.0, 4.0, 8.0)
JITTER_GRID = (0.1, 0.3, 0.6)
MIN_ANCHORS_GRID = (2, 3)


def tune_proposed(eval_dir: Path, sim_dir: Path, scout, seed: int):
    """Leave-one-Reference-point-out on the calibration session only, the
    same protocol as tune_k: the held-out point is removed from the Sniper's
    Radio map and its calibration windows are localized as a Trial.
    Limitation: the Scout is not retrained per fold (it was trained on all
    Reference points), so the Scout side is not re-tuned; only the Sniper's
    sigma, jitter and the fallback's min_anchors are."""
    rm = RadioMap.load(eval_dir / "radio_map.json")
    _, cal = read_jsonl(eval_dir / "calibration_windows.jsonl")
    truth = json.loads((sim_dir / "calibration" / "ground_truth.json").read_text())
    per = windows_by_trial(cal, truth)
    best = None
    for sigma in SIGMA_GRID:
        for jitter in JITTER_GRID:
            for ma in MIN_ANCHORS_GRID:
                cfg = SniperConfig(min_stability=0.0, seed=seed, sigma=sigma,
                                   jitter_m=jitter, min_anchors=ma)
                errs = []
                for trial in truth["trials"]:
                    pid = trial["id"]
                    if pid not in rm.points:
                        continue
                    held = rm.points.pop(pid)
                    try:
                        loc = ProposedLocalizer(scout, rm, cfg)
                        loc.reset()
                        for w in per[pid]:
                            r = loc.locate(w)
                            if r is not None:
                                errs.append(float(np.hypot(r["x"] - held.x, r["y"] - held.y)))
                    finally:
                        rm.points[pid] = held
                mae = float(np.mean(errs)) if errs else float("inf")
                if best is None or mae < best[1]:
                    best = ((sigma, jitter, ma), mae)
    return best[0]


def run_one(run_dir: Path, layout, seed: int) -> dict:
    ev, sim = run_dir / "eval", run_dir / "sim"
    rm = RadioMap.load(ev / "radio_map.json")
    scout = MdnScout.load(ev / "scout.pt")
    _, test = read_jsonl(ev / "test_windows.jsonl")
    truth = json.loads((sim / "test" / "ground_truth.json").read_text())
    cfg = SniperConfig(min_stability=0.0, seed=seed)
    k = tune_k(ev, sim)
    sigma, jitter, ma = tune_proposed(ev, sim, scout, seed)
    tcfg = dict(min_stability=0.0, seed=seed, sigma=sigma, jitter_m=jitter, min_anchors=ma)
    arms = {
        "baseline": KnnLocalizer(rm, k=3),
        "baseline_tuned": KnnLocalizer(rm, k=k),
        "baseline_memory": RunningMean(KnnLocalizer(rm, k=3)),
        "baseline_tuned_mem": RunningMean(KnnLocalizer(rm, k=k)),
        "scout_memory": RunningMean(ScoutOnly(scout)),
        "proposed": ProposedLocalizer(scout, rm, cfg),
        "proposed_nomemory": NoMemory(ProposedLocalizer(scout, rm, SniperConfig(min_stability=0.0, seed=seed))),
        "proposed_tuned": ProposedLocalizer(scout, rm, SniperConfig(**tcfg)),
        "proposed_tuned_nomem": NoMemory(ProposedLocalizer(scout, rm, SniperConfig(**tcfg))),
    }
    out = {"tuned_k": k, "tuned_sniper": [sigma, jitter, ma]}
    for name, loc in arms.items():
        _calls.clear()
        r = evaluate(loc, test, truth, layout)
        out[name] = {"overall": r["overall"],
                     "errors": _calls[-1],  # last metrics() call = pooled errors
                     "per_trial": {t["id"]: t["mae_m"] for t in r["trials"]},
                     "per_trial_fallback": {t["id"]: t.get("fallback_rate") for t in r["trials"]}}
    return out


def main():
    S = Path(sys.argv[1])
    scenarios = sys.argv[2:] or ["normal", "dropout", "phone", "shadow3"]
    layout = load_layout(S / "code" / "layouts" / "techhub_trial_4p8.yaml")
    res = {}
    for sc in scenarios:
        res[sc] = {}
        for rd in sorted((S / "runs" / sc).glob("s*")):
            seed = int(rd.name[1:])
            res[sc][rd.name] = run_one(rd, layout, seed)
            r = res[sc][rd.name]
            print(sc, rd.name, "k*", r["tuned_k"], "sniper* (sigma, jitter, min_anchors)", r["tuned_sniper"], flush=True)
    (S / "runs" / "fairness.json").write_text(json.dumps(res, indent=1))

    arms = [a for a in next(iter(next(iter(res.values())).values())) if not a.startswith("tuned_")]
    for sc, runs in res.items():
        print(f"\n== {sc} (mean ± sd over {len(runs)} runs)")
        print(f"{'arm':20s} {'MAE':>11s} {'p90':>11s} {'median':>7s} {'wins vs base':>12s}")
        base = [r["baseline"]["overall"]["mae_m"] for r in runs.values()]
        for a in arms:
            mae = [r[a]["overall"]["mae_m"] for r in runs.values()]
            p90 = [r[a]["overall"]["p90_m"] for r in runs.values()]
            med = [r[a]["overall"]["median_m"] for r in runs.values()]
            wins = sum(m < b for m, b in zip(mae, base))
            print(f"{a:20s} {st.mean(mae):.2f}±{st.stdev(mae):.2f}  {st.mean(p90):.2f}±{st.stdev(p90):.2f}"
                  f"  {st.mean(med):7.2f} {wins:>8d}/{len(mae)}")


if __name__ == "__main__":
    main()
