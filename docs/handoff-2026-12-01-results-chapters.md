# Handoff: results chapters and fair comparison (2026-12-01)

Context for a teammate's Claude session picking up PR #67
(`thesis/results-chapters` → `main`). Read this first, then `CLAUDE.md`,
`CONTEXT.md`, `docs/adr/0002-localization-algorithms.md` and
`docs/adr/0003-calibration-and-evaluation-protocol.md`.

## TL;DR

- The thesis manuscript now lives in `thesis/latex/`. The main file is
  `rec_manu_main.tex`, with chapters in `recommendations_sections/`.
  This is the version synced with the team's Prism (online LaTeX) project.
- Chapters IV (setup), V (results) and VI (conclusions) are written.
  **Every comparative result in them is simulated.** The measured
  Test-position session has been run (per the team) but its CSVs are not in
  the repo or on GitHub.
- The original draft claimed the proposed system beat the baseline
  (MAE 1.21 vs 1.30 m). That came from an **untuned baseline** (k = 3, the
  RADAR default). Once both systems are tuned the same way, they **tie**.
  The manuscript was rewritten to say so honestly.
- PR #67 has two commits:
  1. `c62c681`: the results chapters and analysis scripts
  2. `96b1e74`: the methodology rewritten to match the system as built

  CI passes locally (`make test`: 142 passed), and the manuscript compiles to
  32 pages with no errors.

## The two systems (unchanged code, see ADR-0002)

- **Baseline:** k-NN on one 1 s window at a time.
  - The feature vector is per-Anchor RSSI, z-scored within the window,
    concatenated with D-CFR, mean-centred per Anchor. Both blocks get equal
    weight.
  - Inverse-distance weighted. No memory across windows.
- **Proposed:** a coarse stage followed by a fine stage.
  - **Scout:** an MDN on RSSI. Gives a 95% bounding box and a fallback
    estimate.
  - **Sniper:** a 500-particle filter confined to the Scout's box. It scores
    particles by the Pearson correlation of D-CFR against the radio map, and
    **carries particles across windows** for a stationary target.
  - **Fallback:** when fewer than 3 Anchors are Sniper-ready, the Scout's
    estimate is used.

## What was done in this session

### 1. Fairness analysis (the key finding)
The original comparison had two imbalances:
- The Sniper's σ had been tuned, but the baseline's k had not.
- The Sniper has temporal memory and the baseline does not.

[`scripts/thesis_results/fairness.py`](../scripts/thesis_results/fairness.py)
re-evaluates the existing simulation runs (4 scenarios × 5 seeds) with these
arms:

| Arm | Meaning |
|---|---|
| `baseline` | k = 3 (literature default) |
| `baseline_tuned` | k ∈ {1,3,5,7,9} chosen by leave-one-Reference-point-out on **calibration data only** |
| `baseline_memory`, `baseline_tuned_mem` | estimate = running mean over the Test position |
| `scout_memory` | Scout fallback + running mean |
| `proposed` | default (σ = 2, jitter 0.3 m, 3 Anchors) |
| `proposed_nomemory` | particle filter reset every window |
| `proposed_tuned` | σ ∈ {0.5,1,2,4,8}, jitter ∈ {0.1,0.3,0.6}, min_anchors ∈ {2,3}, chosen with the same leave-one-out protocol |
| `proposed_tuned_nomem` | tuned, reset every window |

The script reproduces the stored thesis numbers exactly before adding the
new arms.
[`agg_fair.py`](../scripts/thesis_results/agg_fair.py) aggregates the results
into [`results/fair_summary.json`](../scripts/thesis_results/results/fair_summary.json),
which is the source of every number in Chapter V, and redraws the box plot,
CDF and scenario figures.

**Results (TechHub conditions, mean ± sd over 5 runs):**

| | Tuned baseline | Tuned proposed |
|---|---|---|
| MAE | 1.11 ± 0.15 | 1.15 ± 0.25 (per-run diff +0.03 ± 0.22: tie) |
| Median | 0.89 | 1.05 |
| p90 | 2.12 | 2.04 (not consistent across runs) |
| p90, Anchor loss | 2.48 | **2.28** (lower in 5/5 runs; the only consistent win) |
| MAE, low shadowing (3 dB) | **0.84** | 0.98 (baseline better) |

What the arms show:
- Tuning selected k = 5–9 for the baseline. For the proposed system it chose
  σ = 1–2 and jitter 0.1–0.3 m, and kept 3 Anchors.
- Without memory, the proposed system is worse than the tuned baseline
  (1.34 m). Memory is what lets it match the baseline.
- Adding memory to the tuned baseline doesn't change its MAE under TechHub
  conditions. Under Anchor loss it does help (1.20 m MAE, 2.14 m p90).
- By position, the proposed system wins at P1, P4, P7 and P8. P7 is the big
  win: 1.52 → 0.44 m. It loses at the other six. A high Sniper rate does not
  predict a win (P6 and P9 ran the Sniper over 90% of the time and lost).

**Hypothesis verdicts written into Chapter V:**
- Lower error: **not supported**
- Stability: **not supported**
- Robustness: **partially supported**

### 2. Manuscript rewrite
- **Chapter IV** (`rec_setup.tex`): adds an equal-tuning subsection, an
  evaluated-arms table, and per-run comparison statistics (a difference
  smaller than its run-to-run sd counts as no difference).
- **Chapter V** (`rec_results.tex`):
  - The calibration section is unchanged.
  - Everything after it is new: tuned parameters, main table (metrics as
    rows; default vs equally tuned), a temporal-memory section, a
    per-position table, robustness, clutter, a Limitations section, and the
    hypothesis evaluation.
- **Abstract** (`rec_manu_main.tex`) and **Chapter VI**
  (`rec_conclusion.tex`): rewritten to match. Two future-work items were
  added: validate on measured CSI and retune the Scout, and frame-level
  device identification.
- **Methodology** (`rec_methodology.tex`), in the second commit:
  - Device tagging now describes what the code does
    (`gateway/devices.py`, `gateway/features.py`): Records are grouped per
    window and per source MAC, then tagged by an allowlist where unlisted
    devices default to unwanted.
  - **Cooperation and visibility are set by the researchers in the allowlist,
    not inferred.** The firmware does not record frame type, association or
    SSID. The old text claimed inference from association frames, DHCP and
    BSSID, which the system cannot do.
  - Test conditions: the insufficient-CSI trial and the multi-device trial
    are dropped (multi-device moves to future work), and paired obstacle
    trials are added.
- **Smaller fixes:**
  - The garbled layout sentence now matches the deployed layout (Anchors on
    stands, not in corners).
  - Appendix H says "calibration area", not "trial area".
  - Objective 2 now describes separate roles for RSSI and CSI, not dynamic
    weighting.
  - Table widths were fixed so every table fits the page.
  - The IPO diagram was scaled to the column width.

## Decisions made with the user
- The moving-target tests are **out of scope**. The thesis is about
  stationary devices.
- Multi-device (wanted and unwanted transmitting together) moves to **future
  work**.
- The planned extra TechHub session covers paired obstacle trials: a metal
  cubicle frame, a cloth partition, and a person standing nearby.
- Quadrant testing is justified by the calibration result: one Anchor clears
  −80 dBm out to about 3.9 m.
- The **real test data comes first** once the CSVs are found. Do not
  fabricate measured data.

## Open items, in priority order
1. **Find the measured Test-position CSVs.** They're probably on a
   teammate's laptop, since `data/*` is git-ignored. Run the same pipeline
   and `fairness.py` arms on them. Those results take precedence over the
   simulated ones. Note that the simulator's CSI stability (~0.2) is far
   below the real value (~0.75), so the stability gate was disabled in
   simulation. Real data may favour the Sniper.
2. **Run the obstacle session** and add it to Chapters IV and V.
3. **Retune the Scout.** It currently isn't retuned per fold, so the proposed
   system still gets slightly less tuning than the baseline.
4. **222 vs 224 pairs** in Chapter V and Appendix H (path-loss fit vs
   correlation). This needs the calibration data to resolve.
5. The methodology uses future tense ("will be", about 30 times). Check the
   department's convention.
6. Cosmetic: duplicate `\section` after `\section*` in Appendices B, C and F;
   an orphaned heading at the bottom of the Recommendations page.
7. `make thesis` still compiles the old `thesis/main.tex`. Repoint it to
   `thesis/latex/rec_manu_main.tex`.

## Practical notes
- **Compiling locally** requires BasicTeX plus
  `latexmk ieeetran algorithms algorithmicx xurl` (installed via `tlmgr`).
  Then run:
  `cd thesis/latex && latexmk -pdf rec_manu_main.tex`
- **Prism images are not committed.** `thesis/latex/prism-uploads/` holds the
  IPO PNG, Gantt chart, TechHub photo and signed forms. A fresh clone
  therefore can't compile until those files are present. `main` has redacted
  copies under `thesis/prism-uploads/`.
- **Simulation runs** (`runs/<scenario>/s<seed>/{sim,eval}`) were produced by
  `scripts/thesis_results/runall.sh` and live in a temporary folder, not the
  repo. To regenerate them, run `runall.sh <dir> <python>` with the
  `layouts/techhub_trial_4p8.yaml` layout. The low-shadowing scenario
  (`shadow3`) is not in `runall.sh`; it used the same command with shadowing
  set to 3 dB.
- **Reproducing Chapter V:**
  `PYTHONPATH=<code> python scripts/thesis_results/fairness.py <dir>`, then
  `python scripts/thesis_results/agg_fair.py <dir> thesis/latex/figures/results`.
  The full run takes about 7 minutes.
- **Not committed on purpose:** research-paper PDFs (`RRL/`, `thesis/latex/RRL/`),
  signed forms, raw `data_20261007/`, compiled PDFs, `thesis/prism-upload/`
  and its zip, and the deletion of the old `thesis/main.tex` and
  `thesis/sections/`. The old files now live under `thesis/latex/sections/`.
