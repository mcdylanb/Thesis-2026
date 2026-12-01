"""Result figures for Chapter V, from the simulation runs."""
import json, glob, sys
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

S, FIG = sys.argv[1], sys.argv[2]
summ = json.load(open(f"{S}/runs/summary.json"))
LOCS = ["baseline", "scout", "proposed"]
NAME = {"baseline": "k-NN baseline (RSSI+CSI)", "scout": "Scout only (RSSI)", "proposed": "Proposed (Scout + Sniper)"}
SHORT = {"baseline": "k-NN baseline", "scout": "Scout only", "proposed": "Proposed"}
COL = {"baseline": "#2a78d6", "scout": "#eb6834", "proposed": "#1baf7a"}
INK, INK2, GRID = "#0b0b0b", "#52514e", "#e4e3df"
plt.rcParams.update({"font.family": "serif", "font.size": 8, "axes.edgecolor": INK2,
                     "axes.labelcolor": INK, "xtick.color": INK2, "ytick.color": INK2,
                     "axes.spines.top": False, "axes.spines.right": False,
                     "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6,
                     "axes.axisbelow": True, "legend.frameon": False, "savefig.bbox": "tight"})
W = 3.5  # IEEE column width, inches

def errors(sc):
    out = {l: [] for l in LOCS}
    for f in sorted(glob.glob(f"{S}/runs/{sc}/s*/eval/errors.json")):
        e = json.load(open(f))
        for l in LOCS: out[l] += e[l]
    return {l: np.array(v) for l, v in out.items()}

e = errors("normal")

# Fig: box plot of per-window error
fig, ax = plt.subplots(figsize=(W, 2.4))
bp = ax.boxplot([e[l] for l in LOCS], widths=0.5, patch_artist=True, showfliers=True,
                medianprops=dict(color=INK, linewidth=1.2),
                flierprops=dict(marker="o", markersize=2, markerfacecolor=INK2, markeredgewidth=0, alpha=0.4),
                whiskerprops=dict(color=INK2), capprops=dict(color=INK2))
for patch, l in zip(bp["boxes"], LOCS):
    patch.set_facecolor(COL[l]); patch.set_edgecolor(INK2); patch.set_alpha(0.85)
ax.set_xticks([1, 2, 3], [SHORT[l] for l in LOCS])
ax.set_ylabel("Localization error (m)"); ax.grid(axis="x", visible=False)
for i, l in enumerate(LOCS, 1):
    ax.text(i + 0.3, np.median(e[l]), f"{np.median(e[l]):.2f}", va="center", fontsize=7, color=INK)
fig.savefig(f"{FIG}/error_boxplot.pdf"); plt.close(fig)

# Fig: CDF
fig, ax = plt.subplots(figsize=(W, 2.4))
styles = {"baseline": "-", "scout": "--", "proposed": "-"}
for l in LOCS:
    x = np.sort(e[l]); y = np.arange(1, x.size + 1) / x.size
    ax.plot(x, y, styles[l], color=COL[l], linewidth=2 if l == "proposed" else 1.5, label=NAME[l])
ax.axhline(0.9, color=INK2, linewidth=0.8, linestyle=":")
ax.text(4.1, 0.86, "90th percentile", fontsize=7, color=INK2, ha="right")
ax.set_xlim(0, 4.2); ax.set_ylim(0, 1.01)
ax.set_xlabel("Localization error (m)"); ax.set_ylabel("Cumulative probability")
ax.legend(loc="lower right", fontsize=7)
fig.savefig(f"{FIG}/error_cdf.pdf"); plt.close(fig)

# Fig: MAE and p90 per scenario, baseline vs proposed (two panels, one axis each)
SC = [("shadow3", "Low\nshadowing\n(3 dB)"), ("normal", "TechHub\nconditions\n(4.5 dB)"),
      ("dropout", "TechHub +\nAnchor loss"), ("phone", "Cross-\ndevice")]
fig, axes = plt.subplots(1, 2, figsize=(7.16, 2.3))
for ax, (metric, label) in zip(axes, [("mae_m", "MAE (m)"), ("p90_m", "90th-percentile error (m)")]):
    x = np.arange(len(SC)); w = 0.36
    for j, l in enumerate(["baseline", "proposed"]):
        m = [summ[s][l][metric][0] for s, _ in SC]; sd = [summ[s][l][metric][1] for s, _ in SC]
        bars = ax.bar(x + (j - 0.5) * (w + 0.02), m, w, yerr=sd, color=COL[l], label=SHORT[l],
                      error_kw=dict(ecolor=INK2, elinewidth=0.8, capsize=2))
        for xi, mi in zip(x + (j - 0.5) * (w + 0.02), m):
            ax.text(xi, 0.05, f"{mi:.2f}", ha="center", va="bottom", fontsize=6.5, color="white", rotation=90)
    ax.set_xticks(x, [t for _, t in SC], fontsize=7); ax.set_ylabel(label); ax.grid(axis="x", visible=False)
axes[0].legend(loc="upper left", fontsize=7)
fig.savefig(f"{FIG}/scenario_comparison.pdf"); plt.close(fig)

# Fig: Calibration Session coverage by distance (values from the session report)
bins = ["0–2", "2–4", "4–6", "6–8", "≥ 8"]; share = [100, 81, 28, 16, 5]
fig, ax = plt.subplots(figsize=(W, 2.1))
ax.bar(bins, share, 0.6, color="#2a78d6")
for i, v in enumerate(share):
    ax.text(i, v + 2, f"{v}%" if i < 4 else "≤ 5%", ha="center", fontsize=7, color=INK)
ax.set_ylim(0, 112); ax.set_xlabel("Distance from Anchor (m)")
ax.set_ylabel("Pairs above −80 dBm (%)"); ax.grid(axis="x", visible=False)
fig.savefig(f"{FIG}/coverage_by_distance.pdf"); plt.close(fig)

# Fig: fitted log-distance model
d = np.linspace(0.5, 10, 200); p = -66.4 - 10 * 2.29 * np.log10(d)
fig, ax = plt.subplots(figsize=(W, 2.1))
ax.fill_between(d, p - 4.5, p + 4.5, color="#2a78d6", alpha=0.18, linewidth=0, label="±1σ shadowing (4.5 dB)")
ax.plot(d, p, color="#2a78d6", linewidth=2, label="Fitted model")
ax.axhline(-80, color=INK2, linestyle=":", linewidth=0.9); ax.text(9.8, -79, "Sniper floor (−80 dBm)", ha="right", fontsize=7, color=INK2)
ax.axvline(3.9, color=INK2, linestyle="--", linewidth=0.8); ax.text(4.1, -93, "3.9 m", fontsize=7, color=INK2)
ax.set_xlabel("Distance from Anchor (m)"); ax.set_ylabel("RSSI (dBm)"); ax.legend(loc="upper right", fontsize=7)
fig.savefig(f"{FIG}/pathloss_fit.pdf"); plt.close(fig)
print("figures written")
