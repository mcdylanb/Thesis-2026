# First real accuracy results: TechHub, 2 December 2026

The first localization results on real data: one Calibration session and
Test Trials with three devices (the Beacon, an iPhone and a Windows laptop),
all on the 5 x 5-tile layout. Every number below can be regenerated from the
committed data (see "Where the numbers come from").

**In one line:** on the Beacon and the iPhone, the Scout locates the device
about **0.7 m** from its true spot. That beats always guessing the middle of
the area (0.9 m) and a fairly tuned k-NN baseline (0.75–0.8 m). The Sniper
added nothing at the ADR settings, and the laptop was not located better
than a guess. These are **revisits of trained spots**, not held-out Test
positions, and every Trial is a single recording.

---

## 1. What was recorded

| Session | Device | Where | Channel | Recordings |
|---|---|---|---|---|
| Calibration | Beacon | 12 Reference points, 0.6 m apart | 11 | 12 (R04 is the only one with >= 30 sufficient windows) |
| Test | Beacon | R04, R13, R06, R08 | 11 | 4 |
| Test | iPhone alone | R04, R13, R06, R08 | 6 | 4 |
| Test | iPhone + laptop at once | iPhone R04, R13, R06, R08; laptop R11, R03, R02, R14 | 6 | 4 (+1 earlier run kept as an extra) |

**The area:** 5 x 5 floor tiles of 60 cm (3.0 x 3.0 m) inside TechHub. Anchors
A1–A4 stand on the inner 1.8 m square, one tile in from each edge
(`layouts/techhub_tiles_5x5.yaml`).

**Test Trials sit on Reference point marks.** The team placed the Test
devices on Calibration marks rather than the planned tile centres. Each Test
Trial is therefore a revisit of a spot the Radio map was trained on, recorded
1–8 hours later. ADR-0003 asks for held-out positions; these results measure
how well a trained spot is recognised again.

**The phones ran on channel 6.** The phones' hotspot would not land on channel
11, so the TP-Link, the Relay and all four Anchors were moved to channel 6 for
the iPhone and laptop Trials. The Radio map was recorded on channel 11.

---

## 2. Results

Mean error in metres over every window that produced an estimate. Lower is
better. All methods use the same Radio map and the same windows.

| Method | Beacon | iPhone | Laptop | iPhone (combined runs) |
|---|---|---|---|---|
| Estimates scored | 64 | **326** | 56 | 14 |
| Guess the middle of the area | 0.88 | 0.89 | 0.86 | 0.84 |
| k-NN, k = 3 (baseline as in the thesis) | 0.76 | 0.83 | 0.99 | 0.94 |
| k-NN, k tuned on Calibration only (k = 9) | 0.75 | 0.81 | **0.88** | **0.84** |
| k-NN tuned + memory | 0.74 | 0.80 | 0.87 | 0.87 |
| Scout | 0.67 | 0.75 | 0.95 | 0.86 |
| Scout + memory | **0.63** | **0.68** | 0.93 | 0.95 |
| Proposed, ADR gate 0.6 | 0.67 (Sniper ran 0 %) | 0.75 (0 %) | 0.96 (36 %) | 0.86 (0 %) |
| Proposed, no stability gate | 0.72 (25 %) | 0.77 (68 %) | 0.95 (43 %) | 0.88 (7 %) |

"Memory" averages a method's estimates over the Trial, which matches the
Sniper's particle filter carrying over from window to window (the same
fairness arms as Chapter V, `scripts/thesis_results/fairness.py`).

**Medians and zones** (best method per device): Beacon Scout + memory, median
0.61 m, zone accuracy 55 %. iPhone Scout + memory, median 0.63 m, zone
accuracy 82 %. Zone accuracy is a coarse measure here: R04 sits 0.3 m from
a zone edge.

### What the results show

1. **The Scout beats the tuned baseline on the two devices with enough data.**
   Scout vs tuned k-NN: 0.67 vs 0.75 m (Beacon), 0.75 vs 0.81 m (iPhone).
   With memory on both sides: 0.63 vs 0.74 m and 0.68 vs 0.80 m.
2. **The iPhone result is close to the Beacon's.** The Radio map was built
   with the Beacon, and the iPhone, a different device on a different
   channel, came within 0.05–0.08 m of the Beacon's error.
3. **The Sniper did not help.** At the ADR's stability gate (0.6) it ran in
   0 % of the Beacon and iPhone windows, so "proposed" equals the Scout.
   Without the gate it ran on 25–68 % of windows and made the mean slightly
   worse.
4. **The laptop was not located.** Every method is at or worse than guessing
   the middle. Its Wi-Fi card (MediaTek Wi-Fi 6E) had to be forced out of
   802.11ax before the Anchors could see it at all, and even then it sent few
   packets the Anchors could use.
5. **The Radio map itself is weak.** Leaving one Reference point out and
   locating it from the other 11 gives 0.87 m at best (k = 7–9), against
   0.77 m for guessing the middle on those same points. Tuning picks the
   largest k because averaging many points pulls estimates toward the middle.
   Twelve points with fewer than 30 sufficient windows each don't separate
   well.

---

## 3. Limits (state these with the numbers)

- **Revisits, not held-out positions.** Every Test Trial sits on a Reference
  point mark. Held-out accuracy would likely be worse.
- **One Trial per position.** ADR-0003 asks for at least 3. The iPhone has a
  second Trial at R04 (`multi_first/`).
- **Few sufficient windows.** Only R04 in Calibration reached 30. Each Anchor
  forwards about 1–2 packets per second of all traffic, so most 1-second
  windows lack enough Anchors. Only 18 % (Beacon) to 59 % (iPhone) of Test
  windows produced an estimate.
- **Channel change.** Radio map on channel 11, phone Trials on 6.
- **Small area.** 3.0 x 3.0 m, so guessing the middle is never more than
  about 1.3 m wrong. Compare every result with the 0.84–0.89 m floor.
- **Combined runs were thin for the iPhone** (14 estimates), and the last
  combined run lost its data after about 4 minutes.

---

## 4. Figure

![iPhone quick test at R04](figures/iphone_quicktest_R04.png)

A 1-minute check before the iPhone Trials, with the iPhone on R04: k-NN
0.63 m off, Scout 0.79 m off, both pulled toward A4, which heard the
iPhone 28 dB louder than it heard the Beacon at the same spot.

---

## 5. Where the numbers come from

Data (committed): `data/recapture/calibration/`, `data/recapture/test/`
(the README there lists every mark, time and import command).

```sh
# Beacon (channel 11)
make import-session SESSION_SRC=data/recapture/calibration LAYOUT=layouts/techhub_tiles_5x5.yaml REAL=out/recapture_tiles
make import-session KIND=test SESSION_SRC=data/recapture/test LAYOUT=layouts/techhub_tiles_5x5.yaml REAL=out/recapture_tiles AT="P1=R04 P2=R13 P3=R06 P4=R08"
make eval-real REAL=out/recapture_tiles LAYOUT=layouts/techhub_tiles_5x5.yaml
# iPhone, laptop, combined iPhone: see data/recapture/test/README.md, then
# eval-real into <out>/eval_gate0.6 (and MIN_STABILITY=0 into eval_gate0)
uv run --extra scout python scripts/thesis_results/real_fairness.py
```

`real_fairness.py` writes `scripts/thesis_results/results/real_fairness.json`
(every arm, every device). It reads the Beacon from `out/recapture_tiles/eval`
and the others from `out/recapture_<name>/eval_gate0.6`.

---

## 6. Next

1. ADR-0003 Amendment: the 5 x 5 layout, revisit Trials, 1 Trial each,
   channel 6 for the phones.
2. Update the results chapter (PR #67 used simulation) with these real
   numbers next to the simulated ones.
3. If there is another session: held-out Test positions (the tile
   centres), 3 Trials each, and everything on one channel.
