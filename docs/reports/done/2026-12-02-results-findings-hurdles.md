# Results, findings and hurdles: 2 December 2026

Companion to `2026-12-02-progress-report-script.md`. Every number below comes
from a journal entry (`journal/`), a generated report (`out/techhub/`) or the
findings file (`docs/findings/2026-11-01-techhub-calibration.md`).

**Status in one line:** the system works from the Anchors to the results, the
full comparison runs on simulated data, and the first real session (TechHub,
29–30 Oct) was a pilot. It showed the Anchors were too far apart. There are
**no real accuracy results yet**.

---

## 1. Test results, in date order

### 1.1 First hardware capture: 17 July (2 Anchors, serial)

| Measure | Result |
|---|---|
| CSI lines captured | A1 486, A2 462 |
| Clean lines | 948 of 949 (1 mangled first line) |
| Devices sniffed passively | 3, with clear spatial difference (one device −45.9 dBm at A1 vs −29.2 dBm at A2) |
| Windows after preprocessing | 120, of which 105 sufficient (**87.5 % usable**, 2-Anchor rule) |
| Tests passing | 45 |

### 1.2 Two-Anchor capture: 28 August (Pi era)

| Measure | Result |
|---|---|
| CSI Records | 3,760 from 66 MACs |
| CSI stability, strong device (−65 dBm) | ρ ≈ 0.75–0.8 |
| CSI stability, ambient devices (≤ −85 dBm) | ρ ≈ 0.0–0.1 |
| Ambient device frame rate | 0.02–0.2 frames/s |

**Why it matters:** these numbers set the Sniper's thresholds (−80 dBm floor,
0.6 stability) and showed we need our own steady transmitter, the Beacon.

### 1.3 First wireless capture: 18 September (Anchor → Relay → laptop)

| Measure | Result |
|---|---|
| CSI Records | 6,108 in 3 min 22 s (~30 per second) |
| RSSI range | −21 to −85 dBm, channel 11 |
| Share that was the Relay's own frames | **98 %** (5,977), fixed in firmware (#33) |

### 1.4 Simulated comparison: 2 October

Held-out simulated session (seed 42), default noise. Settings were tuned on a
separate validation simulation.

| Localizer | MAE | Median | p90 | Zone accuracy | Latency per window |
|---|---|---|---|---|---|
| k-NN baseline | 1.22 m | 0.87 m | 2.78 m | 67 % | 0.05 ms |
| Scout (MDN) | 1.16 m | 1.08 m | 1.92 m | 70 % | 1.0 ms |
| **Scout + Sniper (proposed)** | **0.47 m** | **0.34 m** | **0.82 m** | **89 %** | 1.57 ms |

- The Scout's 95 % box contained the true position 100 % of the time and
  covered about 50 % of the room.
- Fallback rate: 2 %.
- k-NN with no noise: MAE 0.59 m, zone accuracy 90 %.

**Caveat:** this is simulated. To make the simulation work, the Sniper's CSI
stability gate was turned off (`--min-stability 0`), because no simulated
window reached 0.6 (see hurdle 2.3). It shows the pipeline works, not how
accurate it is in a real room.

### 1.5 TechHub Calibration session: 29–30 October (the pilot)

12 × 6 m room, four Anchors in the corners, 62 Reference points on a 1.2 m
grid, Beacon `68:fe:71:fa:df:fc`.

| Measure | Result |
|---|---|
| **Windows where the Sniper can run** (≥ 3 Anchors above −80 dBm) | **0.5 %** |
| Anchor readings above the floor | 32 % |
| Points with too few windows (< 30) | 9: p10, p12, p20, p22, p23, p46, p47, p54, p57 |
| Points with no usable window at all | 4: p10, p20, p23, p57 |
| Points in the Radio map | 58 of 62 |
| RSSI vs distance | r = −0.78 over 224 pairs (walk order confirmed) |
| Hear rate, day 1 → day 2 | A1 70 → 65 %, A2 59 → 74 %, A3 62 → 96 %, A4 70 → 93 % |
| Overnight drift (fixed-MAC devices) | −1 to +3 dB (one −8 dB outlier at A1) |
| Median recording per point | 6.4 min |
| Trimmed vs untrimmed windows | median RSSI change 0.05 dB, max 2.16 dB, no Anchor changed > 3 dB |
| Leave-one-out k-NN (sanity check only) | median 1.84 m trimmed, 2.11 m untrimmed |

**Share of readings above −80 dBm, by distance to the Anchor:**

| Distance | Pairs | Observed | Model |
|---|---|---|---|
| 0–2 m | 12 | 100 % | 99 % |
| 2–4 m | 36 | 81 % | 68 % |
| 4–6 m | 36 | 28 % | 32 % |
| 6–8 m | 58 | 16 % | 12 % |
| 8 m and more | 101 | 2 % | 2 % |

**Path-loss fit:** RSSI = −66.4 dBm − 22.9 log10(d), shadowing 4.5 dB. One
Anchor reaches **3.9 m** at −80 dBm (2.9 m with a 3 dB margin).

### 1.5b Pilot accuracy, leave-one-point-out per window (run 2 Dec)

Each of the 58 mapped points was hidden from the Radio map in turn, and every
Beacon window recorded at it was located with the other 57 points. The Scout
was retrained without the hidden point each time, and the Sniper used the
real 0.6 stability gate. 12,487 windows in total. The zones are the layout's
six 4 × 3 m zones.

| Method | Estimates | MAE | RMSE | Median | p90 | Zone accuracy | Sniper ran |
|---|---|---|---|---|---|---|---|
| **k-NN** | 77 % | **2.31 m** | 2.70 m | **1.89 m** | 4.49 m | **57 %** | – |
| Scout | 77 % | 2.50 m | 2.91 m | 2.46 m | 4.53 m | 48 % | – |
| Proposed | 77 % | 2.50 m | 2.91 m | 2.46 m | 4.53 m | 48 % | **0 %** |
| *Always guess the room centre* | | *3.74 m* | | *3.84 m* | | *1 in 6 zones* | |

- **The proposed method is identical to the Scout** because the Sniper ran in
  0 % of windows, so every estimate was the fallback. With corner Anchors
  this pilot cannot test the proposed method at all.
- k-NN does best and beats a centre guess, but only 11 of 58 points have a
  median error within one grid step (1.2 m). The worst are in the middle
  band (p3 6.1 m, p5 5.7 m), where no Anchor is within 4 m.
- 23 % of windows had too few Anchors for any estimate.
- **This is not a final accuracy result.** The windows come from the same
  session as the map and are tested at grid points, not off-grid Test
  positions on another day (ADR-0003). The error also can't go much below
  1.2 m, because the nearest remaining point is at least 1.2 m away.

### 1.6 Layout search: 2 November

| Option | Anchors | Area that meets the rule |
|---|---|---|
| A: whole room | 11 on stands, 13 on walls only | 12 × 6 m |
| **B: chosen** | **4, on stands** | **4.8 × 4.8 m** |
| C: middle | 6 or 8 | 9 × 4.5 m or 10.2 × 5.1 m |

The same four Anchors cover **20 %** of the 4.8 m area in its corners, **67 %**
at the wall midpoints, and **100 %** in a 2.4 m square. The live checker
(`make check-point`), replayed over all 62 pilot points, agrees with the full
report on every one.

---

## 2. Main findings

1. **The corner layout cannot test the Sniper.** 0.5 % of windows qualify, and
   only one point (p56) comes close. On that data the comparison would be
   k-NN against the Scout only.
2. **The cause is distance.** Every point needs three Anchors within about
   4 m. The 15 hardest points are all in the middle band (x = 3.6–8.4 m),
   farthest from every corner.
3. **Lowering the threshold does not help.** At −85 dBm only 12 % of windows
   qualify, at −88 dBm 23 %. Below about −85 dBm the CSI is unstable anyway.
4. **Calibration records weak signal; it cannot fix it.** Swapping Anchors
   between corners keeps the same distances.
5. **Five minutes per point is enough**, because trimming makes no difference.
6. **The room is stable overnight.** A day-to-day drift of a few dB is small
   next to the 4.5 dB spread from spot to spot.
7. **Rule for deployment:** about one Anchor per 6 m² in an open room. Walls
   would shorten the range. This goes in the thesis as a limitation.
8. **In simulation the proposed pipeline beats both baselines** (MAE 0.47 m
   against 1.22 m), but only once the CSI gate is relaxed.

---

## 3. Hurdles and how we got past them

### 3.1 Hardware and firmware

| When | Hurdle | Cause | Fix |
|---|---|---|---|
| Jul | No CSI at all (`csi_cb_count = 0`) | No OFDM traffic on the sniffed channel | Set the channel to one with an active transmitter |
| Jul | `Resource busy` on both serial ports | Arduino Serial Monitor held the ports | Close every monitor before logging |
| Jul | One subcarrier read ~3 against ~25 for its neighbours | ESP32 marks the first CSI word invalid | Drop subcarrier +1 by default (51 → 50 D-CFR values) |
| Jul | Phones invisible or with a changing MAC | ESP32 is 2.4 GHz only; phones randomize MACs | Use our own Beacon with a fixed MAC |
| Sep | Flashing failed, serial output garbled | Clone USB-serial chip cannot hold 921,600 baud | 115,200 baud everywhere |
| Sep | Anchor sent its data to no one | Stale Relay MAC from an older board | Use the MAC esptool prints |
| Sep | **98 % of a capture was the Relay itself** | The Relay's UDP uplink is WiFi traffic the Anchors sniff | Anchors drop the Relay's and access point's frames (#33) |
| Oct | 7 Oct capture had no Beacon | The device taken for the Beacon was the Relay | Dedicated Beacon firmware (26 Oct) |
| Oct–Nov | Faults on A1 at 5 points | A 100 W high-voltage power bank | Standard 5 V banks for every Anchor; board is fine |

### 3.2 System design

| Hurdle | What we did |
|---|---|
| The Raspberry Pi added a device, an SSH setup and a sync loop | The Relay sends over WiFi UDP to the laptop; Pi retired (ADR-0001) |
| The methodology named three localizers but no settings | Wrote ADR-0002 (k, mixture size, fallback rule) and ADR-0003 (protocol) before any results, checked against primary sources |
| The spec contradicted itself on the fallback estimate (box centre or kernel mean) | Chose the mean of the most probable kernel; the box centre can fall between two likely spots |
| Test positions on a zone edge gave coin-flip zone scores (P6: 0 %) | Moved the split; positions within 0.3 m of an edge are rejected |
| Tests failed on Windows (line endings) | Fixtures written as bytes; CI now runs on Linux and native Windows |

### 3.3 Simulation and analysis

| Hurdle | Status |
|---|---|
| Simulated CSI was too flat: no window reached the 0.6 stability gate, so the Sniper never ran on simulated data | Worked around with `--min-stability 0`. The real fix, matching the simulator to real Captures, is still open (#40) |
| The Scout's box covers ~50 % of the room; shrinking it lowered the hit rate to ~80 % | Threshold fixed at < 60 %; area reported as a result |
| The full-room design needs 11–13 Anchors; we have four | Option B, a 4.8 × 4.8 m area; the full room stays the design and the reduction is reported as a hardware limit |

### 3.4 Manuscript

| Hurdle | Status |
|---|---|
| The June manuscript was edited outside the repository, so the repo copy lost the title and a whole subsection | Restored 1 Dec from the Revision Response Log |
| The December endorsement letter (34 items) and the manuscript disagree in places | Reviewed in #64; decisions A–F are still open |

---

## 4. Still open

- **Real accuracy numbers:** capture day (#53), Test-position day (#54),
  evaluation (#55).
- **Edge points of the new area:** the model puts some at the −80 dBm floor,
  so the Sniper may fall back there by design.
- **Simulator CSI** to match real stability (#40).
- **Code the manuscript promises:** per-window result log (#61), error
  standard deviation (#62), ΔMAE (#63), Anchor uptime (#60), and device
  classification by cooperation, visibility and stationarity (#65).
