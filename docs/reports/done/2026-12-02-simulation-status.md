# Simulation: what was built and what the thesis still needs (2 Dec 2026)

Companion to `2026-12-02-progress-report-script.md` and
`2026-12-02-results-findings-hurdles.md`.

## 0. The one thing to know first

**The thesis does not mention simulation.** `methodology.tex` plans every
measurement as an IRL Trial in TechHub (Steps 1–8). The simulator is a tool we
built so the three localizers could be written and tested before real data
existed. If simulated numbers go into the report or the thesis, they must be
presented as **pre-deployment validation of the pipeline**, not as results,
and the methodology would need a short paragraph saying so.

---

## How it works (high level)

One command, `make eval`, runs the whole chain. Each box is one module in
`gateway/`.

```mermaid
flowchart TD
    L["<b>1. Layout file</b><br/>layouts/*.yaml<br/>room · 4 Anchors · Reference points · P1–P10 · physics"]

    subgraph SIM["2. Simulator: gateway/sim.py"]
        direction LR
        R["RSSI model<br/>path loss + shadowing + jitter"]
        C["CSI model<br/>wall reflections, 64 subcarriers"]
        D["Device differences<br/>TX offset · gain · tilt"]
    end

    L --> SIM
    SIM --> CAL["<b>Calibration session</b><br/>Beacon at every Reference point"]
    SIM --> TEST["<b>Test session</b><br/>target at P1–P10, ~40 windows each"]
    SIM --> GT[("ground_truth.json<br/>true x, y")]

    CAL --> PP["<b>3. Preprocess</b>: gateway/preprocess.py<br/>1 s windows · smoothed RSSI · D-CFR<br/>stability score · above −80 dBm flag"]
    TEST --> PP

    PP -->|calibration windows| RM["<b>4. Radio map</b>: gateway/radiomap.py<br/>stored RSSI + D-CFR per Reference point"]
    GT --> RM

    PP -->|test windows| LOC

    subgraph LOC["5. Three localizers, same windows"]
        direction TB
        KNN["<b>k-NN baseline</b><br/>gateway/knn.py<br/>k = 3 on RSSI + D-CFR"]
        SC["<b>Scout</b>: gateway/scout.py<br/>MDN on RSSI → 95 % box"]
        RULE{"≥ 3 Anchors<br/>Sniper-ready?"}
        SN["<b>Sniper</b>: gateway/sniper.py<br/>particle filter in the box<br/>D-CFR, Pearson"]
        FB["<b>Fallback</b><br/>mean of the Scout's<br/>most likely kernel"]
        SC --> RULE
        RULE -->|yes| SN
        RULE -->|no| FB
    end

    RM --> KNN
    RM --> SC
    RM --> SN

    LOC --> EV["<b>6. Evaluate</b>: gateway/evaluate.py<br/>compare each estimate with the truth"]
    GT --> EV
    EV --> OUT["<b>7. Results</b><br/>MAE · RMSE · median · p90 · zone accuracy<br/>fallback rate · latency<br/>out/eval/proposed.json"]
```

**In words:**

1. **Layout file:** describes the room, where the four Anchors stand, the
   Reference points, the Test positions P1–P10, and the signal physics.
2. **Simulator:** places a virtual Beacon at each spot and writes what each
   Anchor would hear, in **the same file format as the real Gateway**, plus
   the true positions.
3. **Preprocess:** cuts the stream into 1 s windows and computes per Anchor
   the smoothed RSSI, the CSI pattern (D-CFR), its stability, and whether it
   is above the −80 dBm floor. This is the same code that runs on real
   Captures.
4. **Radio map:** from the Calibration windows, stores what each Anchor heard
   at each Reference point.
5. **Localizers:** every test window goes to all three methods.
   - k-NN finds the 3 closest Reference points.
   - The proposed pipeline runs the Scout to get a likely area, then runs the
     Sniper inside it when at least 3 Anchors are good enough. Otherwise it
     falls back to the Scout's best guess.
6. **Evaluate:** compares every estimate with the true position.
7. **Results:** one comparison table and a JSON file.

**Real data uses the same chain.** For a real session, steps 1–2 are replaced
by the field recordings: `make import-session` writes the same folders and the
same `ground_truth.json` from the surveyed points, and steps 3–7 run
unchanged.

---

## 1. What was built

| Part | What it does | Command | Issue |
|---|---|---|---|
| Spatial simulator (`gateway/sim.py`) | Reads a layout file (room, Anchors, Reference points, Test positions) and writes Captures in the **same format the real Gateway lands**, plus the true positions | `make sim` | #25 ✅ |
| RSSI model | Log-distance path loss, shadowing per (Anchor, spot), jitter per packet, a sensitivity floor | | #25 ✅ |
| CSI model | Ray model with wall reflections up to 4 bounces, over 64 subcarriers. DC, guard and the bad +1 subcarrier behave as on the real ESP32 | | #25 ✅ |
| Device differences | TX offset, gain and spectral tilt per device, so a Beacon and a phone differ at the same spot | `--target phone` | #25 ✅ |
| Traffic types | Steady (Beacon, 20 Hz) and sporadic (ambient IoT, ~0.1 packets/s) | | #25 ✅ |
| Faults on demand | Anchor dropout, malformed lines, fixed seed | `--dropout`, `--malformed`, `--seed` | #25 ✅ |
| Radio map + evaluation harness | Joins windows to true positions; MAE, RMSE, median, p90, zone accuracy, availability, latency | `make eval-baseline` | #26 ✅ |
| k-NN baseline | k = 3, inverse-distance weighted, RSSI + D-CFR (ADR-0002) | | #26 ✅ |
| CSI stability score + RSSI-floor flag | Per Anchor per window: the inputs to the fallback rule | | #23 ✅ |
| MDN Scout | RSSI → mixture of 3 Gaussians, 95 % box, fallback estimate | `make eval-scout` | #27 ✅ |
| Sniper + fallback rule | Particle filter inside the box using D-CFR (Pearson); falls back to the Scout when fewer than 3 Anchors are ready | `make eval` | #28 ✅ |
| Real-physics layout | The 4.8 m trial layout carries the RSSI fitted to the TechHub pilot (−66.4 dBm at 1 m, n = 2.29, 4.5 dB) | | #49 ✅ |
| Tests | Whole suite, including the simulator's physics checks | `make test` | **194 passed** (today) |

Because the simulator writes the real Capture format, **the same code runs on
simulated and real Trials**. Nothing in the pipeline knows which is which.

---

## 2. Simulated results

All three runs: 10 Test positions, about 40 windows each (408–410 estimates),
CSI stability gate off (`--min-stability 0`, see §4).

### 2.1 2 October: placeholder 8 × 6 m room (first run, in the journal)

| Localizer | MAE | Median | p90 | Zone acc. | Fallback | ms/window |
|---|---|---|---|---|---|---|
| k-NN | 1.22 m | 0.87 m | 2.78 m | 67 % | – | 0.05 |
| Scout | 1.16 m | 1.08 m | 1.92 m | 70 % | – | 1.0 |
| **Proposed** | **0.47 m** | **0.34 m** | **0.82 m** | **89 %** | 2 % | 1.57 |

### 2.2 Rerun today: surveyed 12 × 6 m TechHub, corner Anchors, default physics

| Localizer | MAE | Median | p90 | Zone acc. | Fallback | ms/window |
|---|---|---|---|---|---|---|
| k-NN | 1.91 m | 1.83 m | 3.37 m | 80 % | – | 0.05 |
| Scout | 1.85 m | 1.70 m | 3.83 m | 84 % | – | 0.83 |
| **Proposed** | **1.06 m** | **0.68 m** | **2.12 m** | **91 %** | 2 % | 1.62 |

⚠ This run is **too optimistic**. Its default physics puts −40 dBm at 1 m,
about 26 dB stronger than TechHub measured (−66.4 dBm). So it shows a 2 %
fallback rate where the real pilot could run the Sniper in only 0.5 % of
windows.

### 2.3 Rerun today: 4.8 × 4.8 m trial area, Anchors on stands, **RSSI fitted to TechHub**

| Localizer | MAE | Median | p90 | Zone acc. | Fallback | ms/window |
|---|---|---|---|---|---|---|
| k-NN | 1.20 m | 1.21 m | 1.90 m | 74 % | – | 0.04 |
| Scout | 1.18 m | 1.15 m | 2.65 m | 83 % | – | 0.86 |
| **Proposed** | **0.99 m** | **0.85 m** | **1.98 m** | 78 % | **18 %** | 1.18 |

This is the **most realistic run** we have: the layout we will deploy, with
real signal fade. What it says:

- The proposed pipeline still has the lowest MAE and median, but the margin
  over k-NN shrinks from 0.75 m (8 × 6 m run) to 0.21 m.
- The Sniper falls back in 18 % of windows, mostly at the edges (P8 27 %,
  P10 10 %). That matches the layout search, which put the edges right at
  the −80 dBm floor.
- The Scout's zone accuracy (83 %) beats the proposed pipeline (78 %): P9 and
  P10 sit near zone edges. The Test positions are provisional until #52.
- The Scout's box covers 62 % of the trial area, above the < 60 % target.

### What these numbers can and cannot claim

- ✅ The full pipeline runs end to end and produces every metric the
  methodology names (except those in §3 marked missing).
- ✅ Under the same conditions, adding CSI refinement lowers the error in
  every simulated layout.
- ❌ Not real accuracy. The CSI stability gate is off, and the simulated CSI
  is not yet matched to real Captures (#40).

---

## 3. Thesis requirements against what the simulation covers

Requirements are from `methodology.tex` (§Comparison, Functional
Requirements, IRL Steps 1–8) and Appendix F.

| Thesis requirement | Where | Status in simulation |
|---|---|---|
| Baseline: direct RSSI + CSI | Algorithm 1 | ✅ k-NN (ADR-0002) |
| MDN coarse zone with 95 % box | §MDN, Algorithm 2 | ✅ |
| Particle filter on D-CFR, Pearson similarity | §PF | ✅, gate off on simulated data |
| Fallback to the MDN when CSI degrades | Algorithm 2 | ✅ rule built; fallback rate measured |
| MAE, RMSE, median, p90 error | §Comparison, Step 3 | ✅ |
| Coarse-zone accuracy | Step 3 | ✅ (2 × 2 zones) |
| Processing time per window | Step 4 | ✅ |
| End-to-end live latency | Step 4 | ❌ offline only; a live mode is not built |
| Usable estimate / availability rate | Step 4 | ✅ |
| Packet sufficiency rate | Steps 4–5 | ✅ in the preprocessing summary |
| Estimate stability (std of error) | Step 5, Appendix F | ❌ #62 |
| ΔMAE under disturbance | Step 5, Appendix F | ❌ #63. The simulator can drop an Anchor, but no disturbance Trials are scored |
| Anchor reduction tolerance (3 of 4, 2 of 4) | Step 5 | 🟡 simulator supports it (`--dropout`); not run or reported (#29) |
| Cross-device Trial | ADR-0003, #54 | 🟡 simulator supports it (`--target phone`); not reported (#29) |
| D-CFR vs raw amplitude (justifies D-CFR) | §D-CFR, ADR-0002 | ❌ #29 |
| Per-window output record (device, category, x/y, mode, sufficiency, latency) | Functional Req., p. 10 | 🟡 harness keeps mode and latency; no device id or category in the log (#61) |
| Wanted / unwanted classification | Functional Req., Step 2A | 🟡 tags by authorized list only; the simulator places ambient devices but classification is not scored |
| Four-label classification (cooperation, visibility, stationarity, eligibility) + its 5 metrics | §Operational Device Classification | ❌ #65 |
| Close-proximity wanted + unwanted pair | Step 2A | ❌ #65 |
| Unit and integration testing | §Testing plan | ✅ 194 tests, CI on Linux and Windows |
| Simulator matches reality: RSSI | (needed if sim results are quoted) | ✅ fitted on the 4.8 m layout; ❌ still default on the 12 × 6 m layout |
| Simulator matches reality: CSI stability | (same) | ❌ #40: simulated ≈ 0.2 against real ≈ 0.75 |

**Count:** 11 done, 5 partly done, 7 not done.

---

## 4. Known limits of the simulator

1. **CSI is too unstable in simulation.** Same-spot D-CFR stability is about
   0.2 against 0.75 on real Captures. At the 0.6 gate, no simulated window
   lets the Sniper run, so every simulated run turns the gate off. Fix: #40,
   which needs the real noise characterization (#24 part 2).
2. **Two physics knobs are modelling choices, not physics:** 4 reflection
   orders instead of 1, and an effective phase wavelength of 8 m. Without
   them the simulated CSI is flat or identical everywhere. The thesis must say
   so if it quotes simulated numbers.
3. **The 12 × 6 m layout still uses the old RSSI defaults** (−40 dBm at 1 m),
   so it overstates coverage. Copying the fitted physics block from
   `techhub_trial_4p8.yaml` is a one-line fix.
4. **Open room only.** No walls inside, no people, no furniture.

---

## 5. What is left, in order of value for the thesis

1. **#29 ablation tables**: D-CFR vs raw, k-NN weight sweep, cross-device,
   Anchor dropout, RSSI-only k-NN. All the knobs exist; this is one script
   that runs them and writes LaTeX tables.
2. **#62 and #63**: std of error and ΔMAE. Small additions to
   `evaluate.py`, needed for Step 5 and Appendix F.
3. **#61**: per-window result log with device id, category and mode.
4. **#40**: match the simulated CSI to real stability, then turn the 0.6 gate
   back on and rerun §2.
5. **#65**: device classification and its metrics. The largest gap against
   the manuscript.
6. **Decide** whether simulated results go into the thesis at all. If yes,
   add a pre-deployment validation paragraph to the methodology.
