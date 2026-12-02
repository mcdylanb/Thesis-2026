"""Demo: run the Scout on a real capture and draw where it puts the Beacon.

    uv run --extra scout --extra viz python scripts/demo_scout_viz.py \
        --capture data --stamp 20261202_094250 \
        --layout layouts/demo_tiles_6x5.yaml --truth 1.8 1.5 --out out/demo_tiles

No Calibration was recorded for the demo area, so the Radio map is
*simulated* from the layout (RSSI fitted to TechHub) and the Scout is trained
on it. The real capture's windows then go through the real preprocessing and
the trained Scout. k-NN and the Sniper need a recorded Radio map (real D-CFR),
so they are not shown. Writes scout_demo.gif (one frame per window) and
scout_summary.png.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation, PillowWriter
from matplotlib.patches import Rectangle
import numpy as np

from gateway.evaluate import preprocess_session
from gateway.io import read_jsonl
from gateway.preprocess import PreprocessConfig, run
from gateway.radiomap import build_radio_map
from gateway.scout import MdnScout, bbox
from gateway.sim import load_layout, main as sim_main

TILE = 0.6


def build_scout(layout_path: Path, out: Path):
    sim_dir = out / "sim"
    sim_main(["--layout", str(layout_path), "--out", str(sim_dir),
              "--session", "calibration", "--seed", "1"])
    meta, windows, truth = preprocess_session(sim_dir / "calibration",
                                              out / "sim_calibration_windows.jsonl")
    rmap = build_radio_map(windows, meta, truth)
    layout = load_layout(layout_path)
    scout, _ = MdnScout.from_radio_map(rmap, (layout.width_m, layout.height_m))
    return scout, layout


def real_windows(capture: Path, stamp: str, mac: str, out: Path):
    files = sorted(capture.glob(f"A*_{stamp}.csv"))
    dest = out / "real_windows.jsonl"
    run(PreprocessConfig(inputs=files, out=dest, mac_filter=[mac]))
    _, windows = read_jsonl(dest)
    return [w for w in windows if w["sufficient"]]


def draw_room(ax, layout, rssi=None):
    w, h = layout.width_m, layout.height_m
    for x in np.arange(0, w + 1e-9, TILE):
        ax.axvline(x, color="#999", lw=0.5, alpha=0.5)
    for y in np.arange(0, h + 1e-9, TILE):
        ax.axhline(y, color="#999", lw=0.5, alpha=0.5)
    for a, (x, y) in layout.anchors.items():
        label = a if rssi is None or rssi.get(a) is None else f"{a}\n{rssi[a]:.0f} dBm"
        ax.plot(x, y, "s", ms=13, color="#1f4e79", mec="white", mew=1.5, zorder=5)
        ax.annotate(label, (x, y), textcoords="offset points",
                    xytext=(10 if x < w / 2 else -10, 10 if y < h / 2 else -22),
                    ha="left" if x < w / 2 else "right", fontsize=9,
                    color="#1f4e79", weight="bold", zorder=6)
    ax.set_xlim(-0.25, w + 0.25)
    ax.set_ylim(-0.25, h + 0.25)
    ax.set_aspect("equal")
    ax.set_xlabel("x (m)  ·  grid = 60 cm tiles")
    ax.set_ylabel("y (m)")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--capture", type=Path, default=Path("data"))
    ap.add_argument("--stamp", required=True)
    ap.add_argument("--layout", type=Path, default=Path("layouts/demo_tiles_6x5.yaml"))
    ap.add_argument("--truth", type=float, nargs=2, default=None, metavar=("X", "Y"))
    ap.add_argument("--mac", default="68:fe:71:fa:df:fc")
    ap.add_argument("--out", type=Path, default=Path("out/demo_tiles"))
    args = ap.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)

    scout, layout = build_scout(args.layout, args.out)
    windows = real_windows(args.capture, args.stamp, args.mac, args.out)
    if not windows:
        raise SystemExit("no sufficient windows in the capture")
    room = (layout.width_m, layout.height_m)
    gx, gy = np.meshgrid(np.linspace(0, room[0], 121), np.linspace(0, room[1], 101))
    grid = np.column_stack([gx.ravel(), gy.ravel()])

    frames = []
    for w in windows:
        mix = scout.predict(w)
        pdf = np.exp(mix.log_pdf(grid)).reshape(gx.shape)
        rssi = {a: (o or {}).get("rssi") for a, o in w["anchors"].items()}
        frames.append({"pdf": pdf / pdf.sum(), "est": mix.mode_mean(room),
                       "box": bbox(mix, room), "rssi": rssi})

    ests = np.array([f["est"] for f in frames])
    truth = tuple(args.truth) if args.truth else None
    errs = np.hypot(*(ests - truth).T) if truth else None

    # --- animation: one frame per 1 s window --------------------------------
    fig, ax = plt.subplots(figsize=(7, 6.2))

    def frame(i):
        ax.clear()
        f = frames[i]
        ax.imshow(f["pdf"], origin="lower", extent=(0, room[0], 0, room[1]),
                  cmap="Oranges", alpha=0.9, zorder=1)
        draw_room(ax, layout, f["rssi"])
        x0, y0, x1, y1 = f["box"]
        ax.add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, fill=False, ec="#c0392b",
                               lw=2, ls="--", zorder=4, label="Scout 95 % box"))
        ax.plot(*ests[: i + 1].T, ".", color="#555", ms=6, zorder=4, label="earlier windows")
        ax.plot(*f["est"], "o", ms=12, color="#c0392b", mec="white", mew=2, zorder=7,
                label="Scout estimate")
        if truth:
            ax.plot(*truth, "*", ms=20, color="#27ae60", mec="white", mew=1.5, zorder=8,
                    label="true Beacon spot")
        title = f"Window {i + 1}/{len(frames)}"
        if truth:
            title += f"  ·  error {errs[i]:.2f} m"
        ax.set_title(title, fontsize=12)
        ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.12), ncol=2, fontsize=8,
                  frameon=False)
        fig.tight_layout()

    anim = FuncAnimation(fig, frame, frames=len(frames))
    anim.save(args.out / "scout_demo.gif", writer=PillowWriter(fps=1))
    plt.close(fig)

    # --- summary: all windows together --------------------------------------
    fig, (ax, bx) = plt.subplots(1, 2, figsize=(12, 5.4),
                                 gridspec_kw={"width_ratios": [1.35, 1]})
    mean_pdf = np.mean([f["pdf"] for f in frames], axis=0)
    ax.imshow(mean_pdf, origin="lower", extent=(0, room[0], 0, room[1]),
              cmap="Oranges", alpha=0.9, zorder=1)
    med_rssi = {a: np.median([f["rssi"][a] for f in frames if f["rssi"].get(a) is not None])
                for a in layout.anchors}
    draw_room(ax, layout, med_rssi)
    ax.plot(*ests.T, ".", color="#555", ms=8, zorder=4, label="estimate per window")
    centre = np.median(ests, axis=0)
    ax.plot(*centre, "o", ms=13, color="#c0392b", mec="white", mew=2, zorder=7,
            label="median estimate")
    if truth:
        ax.plot(*truth, "*", ms=22, color="#27ae60", mec="white", mew=1.5, zorder=8,
                label="true Beacon spot")
        ax.plot([truth[0], centre[0]], [truth[1], centre[1]], color="#c0392b", lw=1, ls=":")
    ax.set_title(f"Scout over {len(frames)} windows (averaged probability)")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.12), ncol=3, fontsize=8,
              frameon=False)

    names = list(layout.anchors)
    vals = [med_rssi[a] for a in names]
    bars = bx.bar(names, [v + 100 for v in vals], bottom=-100, color="#1f4e79")
    bx.axhline(-80, color="#c0392b", ls="--", lw=1.5)
    bx.text(len(names) - 0.5, -79.3, "−80 dBm floor (Sniper)", color="#c0392b",
            ha="right", fontsize=9, bbox=dict(fc="white", ec="none", pad=1))
    for b, v in zip(bars, vals):
        bx.text(b.get_x() + b.get_width() / 2, v + 0.6, f"{v:.0f}", ha="center", fontsize=10)
    bx.set_ylim(-95, -55)
    bx.set_ylabel("median Beacon RSSI (dBm)")
    d = {a: np.hypot(x - truth[0], y - truth[1]) for a, (x, y) in layout.anchors.items()} \
        if truth else None
    bx.set_title("Signal per Anchor" + (f"  (all {list(d.values())[0]:.1f} m from the Beacon)"
                                         if d and np.ptp(list(d.values())) < 0.01 else ""))
    if truth:
        txt = (f"median error {np.median(errs):.2f} m   ·   mean {errs.mean():.2f} m   ·   "
               f"max {errs.max():.2f} m   ·   {len(frames)} windows")
        fig.text(0.5, 0.005, txt, ha="center", fontsize=10)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(args.out / "scout_summary.png", dpi=150)

    summary = {"windows": len(frames), "estimates": ests.tolist(),
               "median_estimate": centre.tolist(), "median_rssi": med_rssi,
               "truth": truth,
               "errors_m": None if errs is None else errs.tolist()}
    (args.out / "scout_demo.json").write_text(json.dumps(summary, indent=2, default=float))
    print(json.dumps({k: summary[k] for k in ("windows", "median_estimate", "median_rssi")},
                     default=float))
    if errs is not None:
        print(f"error median {np.median(errs):.2f} m, mean {errs.mean():.2f}, max {errs.max():.2f}")
    print(f"wrote {args.out}/scout_demo.gif and scout_summary.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
