"""Aggregate fairness.json into the Chapter V numbers and figures.

Usage: python agg_fair.py <S> <FIGDIR>
Reads <S>/runs/fairness.json (from fairness.py), writes
<S>/runs/fair_summary.json, prints every number used in Chapter V, and
redraws error_boxplot.pdf, error_cdf.pdf and scenario_comparison.pdf.
"""
import json
import statistics as st
import sys

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

S, FIG = sys.argv[1], sys.argv[2]
res = json.load(open(f"{S}/runs/fairness.json"))
SCEN = ["normal", "dropout", "phone", "shadow3"]
ARMS = ["baseline", "baseline_tuned", "baseline_memory", "baseline_tuned_mem", "scout_memory",
        "proposed", "proposed_nomemory", "proposed_tuned", "proposed_tuned_nomem"]
KEYS = ["mae_m", "rmse_m", "median_m", "p90_m", "zone_accuracy", "latency_ms_mean",
        "latency_ms_p95", "fallback_rate", "bbox_hit_rate", "bbox_area_frac"]


def ms(v):
    return [st.mean(v), st.stdev(v)] if len(v) > 1 else [v[0], 0.0]


summ = {}
for sc in SCEN:
    runs = res[sc]
    summ[sc] = {"tuned_k": [r["tuned_k"] for r in runs.values()],
                "tuned_sniper": [r["tuned_sniper"] for r in runs.values()]}
    for a in ARMS:
        d = {}
        for k in KEYS:
            v = [r[a]["overall"].get(k) for r in runs.values()]
            if all(x is not None for x in v):
                d[k] = ms(v)
        e = np.concatenate([r[a]["errors"] for r in runs.values()])
        d.update(pooled_n=int(e.size), error_sd=float(e.std()),
                 within_1m=float((e <= 1).mean()), within_2m=float((e <= 2).mean()),
                 iqr=[float(np.percentile(e, 25)), float(np.percentile(e, 75))])
        ids = list(next(iter(runs.values()))[a]["per_trial"])
        d["per_trial"] = {i: st.mean(r[a]["per_trial"][i] for r in runs.values()) for i in ids}
        fb = {i: [r[a]["per_trial_fallback"].get(i) for r in runs.values()] for i in ids}
        d["per_trial_fallback"] = {i: (st.mean(v) if all(x is not None for x in v) else None)
                                   for i, v in fb.items()}
        summ[sc][a] = d
    pairs = {}
    for p, b in [("proposed_tuned", "baseline_tuned"), ("proposed_tuned", "baseline_tuned_mem"),
                 ("proposed", "baseline"), ("proposed_tuned", "baseline")]:
        for m in ["mae_m", "p90_m", "median_m"]:
            diff = [r[p]["overall"][m] - r[b]["overall"][m] for r in runs.values()]
            pairs[f"{p}-{b}:{m}"] = {"wins": sum(x < 0 for x in diff), "n": len(diff),
                                     "mean": st.mean(diff), "sd": st.stdev(diff)}
    summ[sc]["paired"] = pairs
json.dump(summ, open(f"{S}/runs/fair_summary.json", "w"), indent=1)

for sc in SCEN:
    s = summ[sc]
    print(f"\n==== {sc}  k*={s['tuned_k']}  sniper*={s['tuned_sniper']}")
    for a in ARMS:
        d = s[a]
        fb = d.get("fallback_rate", [None])[0]
        print(f"{a:21s} MAE {d['mae_m'][0]:.2f}±{d['mae_m'][1]:.2f} RMSE {d['rmse_m'][0]:.2f}±{d['rmse_m'][1]:.2f}"
              f" med {d['median_m'][0]:.2f}±{d['median_m'][1]:.2f} p90 {d['p90_m'][0]:.2f}±{d['p90_m'][1]:.2f}"
              f" sd {d['error_sd']:.2f} iqr {d['iqr'][0]:.2f}-{d['iqr'][1]:.2f}"
              f" <1 {d['within_1m']*100:.0f}% <2 {d['within_2m']*100:.0f}% zone {d['zone_accuracy'][0]*100:.0f}%"
              f" ms {d['latency_ms_mean'][0]:.2f}/{d['latency_ms_p95'][0]:.2f}"
              f" fb {'' if fb is None else f'{fb*100:.0f}%'} n {d['pooled_n']}"
              + (f" box {d['bbox_hit_rate'][0]*100:.1f}% area {d['bbox_area_frac'][0]*100:.0f}%" if "bbox_hit_rate" in d else ""))
    for k, v in s["paired"].items():
        print(f"  {k:45s} wins {v['wins']}/{v['n']}  diff {v['mean']:+.2f}±{v['sd']:.2f}")
print("\n==== per position (normal): baseline_tuned, proposed_tuned, fallback")
n = summ["normal"]
for i in n["baseline_tuned"]["per_trial"]:
    fb = n["proposed_tuned"]["per_trial_fallback"][i]
    print(i, f"{n['baseline'][ 'per_trial'][i]:.2f}", f"{n['baseline_tuned']['per_trial'][i]:.2f}",
          f"{n['proposed']['per_trial'][i]:.2f}", f"{n['proposed_tuned']['per_trial'][i]:.2f}",
          "" if fb is None else f"{fb*100:.0f}%")

# ---- figures -------------------------------------------------------------
COL = {"baseline_tuned": "#2a78d6", "proposed_tuned": "#1baf7a", "baseline": "#9cc3ee"}
SHORT = {"baseline": "Baseline ($k$=3)", "baseline_tuned": "Baseline (tuned)",
         "proposed_tuned": "Proposed (tuned)"}
INK, INK2, GRID = "#0b0b0b", "#52514e", "#e4e3df"
plt.rcParams.update({"font.family": "serif", "font.size": 8, "axes.edgecolor": INK2,
                     "axes.labelcolor": INK, "xtick.color": INK2, "ytick.color": INK2,
                     "axes.spines.top": False, "axes.spines.right": False,
                     "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6,
                     "axes.axisbelow": True, "legend.frameon": False, "savefig.bbox": "tight"})
W = 3.5
FIGARMS = ["baseline", "baseline_tuned", "proposed_tuned"]
err = {a: np.concatenate([r[a]["errors"] for r in res["normal"].values()]) for a in FIGARMS}

fig, ax = plt.subplots(figsize=(W, 2.4))
bp = ax.boxplot([err[a] for a in FIGARMS], widths=0.5, patch_artist=True,
                medianprops=dict(color=INK, linewidth=1.2),
                flierprops=dict(marker="o", markersize=2, markerfacecolor=INK2, markeredgewidth=0, alpha=0.4),
                whiskerprops=dict(color=INK2), capprops=dict(color=INK2))
for patch, a in zip(bp["boxes"], FIGARMS):
    patch.set_facecolor(COL[a]); patch.set_edgecolor(INK2); patch.set_alpha(0.85)
ax.set_xticks([1, 2, 3], [SHORT[a].replace(" (", "\n(") for a in FIGARMS])
ax.set_ylabel("Localization error (m)"); ax.grid(axis="x", visible=False)
for i, a in enumerate(FIGARMS, 1):
    ax.text(i + 0.3, np.median(err[a]), f"{np.median(err[a]):.2f}", va="center", fontsize=7, color=INK)
fig.savefig(f"{FIG}/error_boxplot.pdf"); plt.close(fig)

fig, ax = plt.subplots(figsize=(W, 2.4))
for a, ls in zip(FIGARMS, [":", "-", "-"]):
    x = np.sort(err[a]); y = np.arange(1, x.size + 1) / x.size
    ax.plot(x, y, ls, color=COL[a], linewidth=2 if a == "proposed_tuned" else 1.5, label=SHORT[a])
ax.axhline(0.9, color=INK2, linewidth=0.8, linestyle=":")
ax.text(4.1, 0.86, "90th percentile", fontsize=7, color=INK2, ha="right")
ax.set_xlim(0, 4.2); ax.set_ylim(0, 1.01)
ax.set_xlabel("Localization error (m)"); ax.set_ylabel("Cumulative probability")
ax.legend(loc="lower right", fontsize=7)
fig.savefig(f"{FIG}/error_cdf.pdf"); plt.close(fig)

SC = [("shadow3", "Low\nshadowing\n(3 dB)"), ("normal", "TechHub\nconditions\n(4.5 dB)"),
      ("dropout", "TechHub +\nAnchor loss"), ("phone", "Cross-\ndevice")]
fig, axes = plt.subplots(1, 2, figsize=(7.16, 2.3))
for ax, (metric, label) in zip(axes, [("mae_m", "MAE (m)"), ("p90_m", "90th-percentile error (m)")]):
    x = np.arange(len(SC)); w = 0.36
    for j, a in enumerate(["baseline_tuned", "proposed_tuned"]):
        m = [summ[s][a][metric][0] for s, _ in SC]; sd = [summ[s][a][metric][1] for s, _ in SC]
        ax.bar(x + (j - 0.5) * (w + 0.02), m, w, yerr=sd, color=COL[a], label=SHORT[a],
               error_kw=dict(ecolor=INK2, elinewidth=0.8, capsize=2))
        for xi, mi in zip(x + (j - 0.5) * (w + 0.02), m):
            ax.text(xi, 0.05, f"{mi:.2f}", ha="center", va="bottom", fontsize=6.5, color="white", rotation=90)
    ax.set_xticks(x, [t for _, t in SC], fontsize=7); ax.set_ylabel(label); ax.grid(axis="x", visible=False)
h, l = axes[0].get_legend_handles_labels()
fig.legend(h, l, loc="upper center", ncol=2, fontsize=7, bbox_to_anchor=(0.5, 1.06))
fig.savefig(f"{FIG}/scenario_comparison.pdf"); plt.close(fig)
print("figures written")
