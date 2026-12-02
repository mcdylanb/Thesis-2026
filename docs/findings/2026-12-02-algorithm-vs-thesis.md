# Algorithm code vs. the thesis methodology

2026-12-02. Compares the localization code in `gateway/` with
`thesis/sections/methodology.tex` (Algorithms 1 and 2, the MDN, D-CFR and
Particle Filter subsections, and the device-classification section). The design
decisions behind the code are in `docs/adr/0002-localization-algorithms.md`.

**Overall:** the localization algorithms match the thesis. The thesis leaves
several parameters unstated and has two wording errors (items 1 and 3 below).
The main gap is device classification: the thesis describes four checks
before localization, and the code implements one of them.

## 1. How the data flows

```
Captures (A1..A4 CSVs)
  -> parser.py -> windowing.py -> rssi.py + csi.py -> features.py   (preprocess.py runs these)
  -> radiomap.py (from the Calibration session)   <- session_import.py, trials.py
  -> knn.py (baseline)   |   scout.py -> sniper.py (proposed)
  -> evaluate.py (metrics)
```

## 2. What each file does

### Preprocessing (shared by both systems)

| File | What it does |
|---|---|
| `gateway/parser.py` | Reads Anchor Capture lines (9-field wired and 15-field wireless Relay formats). Malformed lines are counted and dropped. |
| `gateway/windowing.py` | Cuts the data into **1 s windows on the laptop's clock**. The Anchors' own clocks aren't synchronized, so the laptop clock is the shared reference. A window is *sufficient* when at least `min_anchors` (3) Anchors heard the device in it. |
| `gateway/rssi.py` | Smooths RSSI with an **EWMA (alpha = 0.3)** and keeps the raw values. |
| `gateway/csi.py` | Remaps the ESP32's 64-entry LLTF buffer to subcarrier order and keeps **51 usable subcarriers**. It drops DC, the guard band, and +1, which the ESP32 marks invalid. Each Record is L2-normalized, and the window's Records are combined by **median**. **D-CFR** = differences between neighbouring subcarriers, 50 values. **Stability** = median pairwise Pearson rho between the D-CFRs of the Records in one window. |
| `gateway/features.py` | Builds one feature record per (window, device, Anchor): smoothed RSSI, an `above_floor` flag (-80 dBm), D-CFR, stability, and the number of valid CSI Records. |
| `gateway/preprocess.py` | Runs the steps above, with an optional MAC filter. |
| `gateway/devices.py` | Tags each MAC as wanted or unwanted from an authorized list. A MAC not on the list counts as unwanted. |

### Calibration and the Radio map

| File | What it does |
|---|---|
| `gateway/session_import.py`, `gateway/trials.py` | Turn the per-point folders into a session with known positions (`ground_truth.json`) and assign each window to its point. |
| `gateway/radiomap.py` | For each (Reference point, Anchor), stores the **mean RSSI, the median D-CFR and the median raw amplitude** over the point's sufficient windows. |

### Baseline: `gateway/knn.py` (Algorithm 1)

- **Weighted k-NN, k = 3**, with inverse-distance weights (the RADAR setting).
- The feature vector joins **z-scored RSSI** (z-scored across the Anchors within
  the window, which cancels a device's gain offset) with **mean-centred D-CFR**
  from each Anchor. Each block is scaled by 1/sqrt(dim), so RSSI and CSI carry
  equal weight.
- A missing Anchor is filled in at the RSSI floor with zero D-CFR.

### Proposed system: Scout -> Sniper (Algorithm 2)

**`gateway/scout.py`, the Scout (MDN):**

- Input: 4 z-scored smoothed RSSI values plus a 4-bit mask of which Anchors are
  present.
- One hidden layer of 64 units (tanh), outputting a **mixture of K = 3 diagonal
  Gaussians** over (x, y). Trained with negative log-likelihood (Bishop 1994).
- Training data: the Reference points plus copies perturbed with path-loss
  noise and dropped Anchors.
- Outputs: a **95 % bounding box** (made by sampling the mixture) and an
  **estimate** (the mean of the most probable Gaussian).

**`gateway/sniper.py`, the Sniper (particle filter) and the fallback rule:**

- An Anchor is *Sniper-ready* when it has **>= 3 valid CSI Records**,
  **stability >= 0.6** and **RSSI above -80 dBm**.
- The Sniper runs only when at least `min_anchors` (3) Anchors are ready.
  Otherwise Mode = `fallback` and the estimate is the Scout's.
- **500 particles** start uniformly inside the bounding box. Each particle looks
  up the stored D-CFR of its **nearest Reference point**.
- Weight: **w = prod over ready Anchors of exp(rho / sigma)**, with sigma = 2 and
  rho = Pearson correlation between the live and stored D-CFR. The estimate is the
  weighted centroid, followed by systematic resampling.
- The particles **carry over to the next window** of the same Trial with 0.3 m
  Gaussian jitter. Particles that leave the new bounding box are redrawn inside
  it.

### Evaluation and tools

- `gateway/evaluate.py`: MAE, RMSE, median and p90 error, zone accuracy,
  availability, latency per window, and the sufficient-window count per Trial
  (ADR-0003).
- `gateway/check_point.py`, `gateway/save_point.py`: the field tools (GOOD
  verdict, save a point).
- `gateway/sim.py`, `gateway/synth.py`: synthetic data for testing.
- `gateway/calibration_report.py`, `gateway/layout_search.py`,
  `gateway/plot_calibration.py`, `gateway/trim_ablation.py`: analysis of the
  Calibration session.

## 3. Comparison with the thesis

### Matches

- The two pipelines: a baseline that fuses RSSI and CSI directly, and Scout
  (MDN) -> 95 % bounding box -> Sniper (particle filter) with a fallback.
- Windowing, the minimum-Anchor sufficiency check, RSSI smoothing, CSI
  normalization.
- The D-CFR formula (adjacent-subcarrier differences, single antenna).
- Pearson correlation as the particle likelihood, resampling, and the weighted
  centroid.
- The metrics: accuracy, latency, availability, and the Mode logged per window.

### Differences the thesis should state

| # | Thesis says | Code does | Where in `methodology.tex` |
|---|---|---|---|
| 1 | **Fallback = centre of the bounding box** | Fallback = **mean of the most probable Gaussian** | Algorithm 2, final `Else` |
| 2 | "CSI observations are sufficient and stable", not defined | >= 3 valid CSI Records, stability >= 0.6, RSSI > -80 dBm, at >= 3 Anchors | Algorithm 2, `If` |
| 3 | Pearson weight, formula not given. The text also says "**Euclidean similarity**" and then gives Pearson. | w = prod exp(rho / sigma), sigma = 2; Pearson only | Particle Filter subsection. The "Euclidean" wording contradicts the equation. |
| 4 | "Scatter **thousands** of particles", fresh each window | **500**, carried over between windows with jitter | Algorithm 2 |
| 5 | Stored D-CFR "for location l_j" | Stored D-CFR of the **nearest Reference point** (no interpolation) | Particle Filter subsection |
| 6 | MDN input is "raw RSSI" in the IPO figure, "smoothed RSSI" in Algorithm 2 | Smoothed RSSI, **z-scored within the window, plus a presence mask**; K = 3 | IPO figure, Algorithm 2 |
| 7 | D-CFR from "raw CSI", N subcarriers | L2-normalized, median-aggregated, **51 subcarriers / 50 D-CFR values** (+1 dropped) | D-CFR subsection |
| 8 | Baseline "direct RSSI+CSI localization", method not named | **Weighted k-NN (k = 3)** over z-scored RSSI + D-CFR | Algorithm 1 |
| 9 | (not mentioned) | The stability gate is **off in simulation** (`MIN_STABILITY=0`) because the simulator can't reproduce real stability values | Report it only alongside simulated results |

### The gap: device classification

The methodology describes four checks before localization. A device only goes
to the MDN and particle filter when it is unwanted, non-cooperative, hidden or
low-visibility, and stationary ("Localization eligibility" row of the
classification table):

| Check | Code |
|---|---|
| Authorization (MAC against the authorized list) | Implemented: `gateway/devices.py` |
| Cooperation (association evidence) | Not implemented |
| Visibility (beacons, SSID) | Not implemented |
| Stationarity (RSSI variance + D-CFR correlation across windows) | Not implemented. Per-window stability exists; stability across windows does not. |

In practice the target is chosen **by its MAC in the layout** (`--device`,
`--beacon`), not by these checks. The device-detection test case
(classification accuracy, false-wanted rate, false-unwanted rate) currently has
no code to produce its numbers.

## 4. Next steps

1. **Wording (items 1-8):** update `methodology.tex` to match the code, which
   is the better-specified version. Small edits.
2. **Classification gap:** a scope decision for the team. Either implement
   stationarity and the eligibility gate, or present that section as the design,
   with only authorization implemented and the rest as future work.
