# Progress report script: 2 December 2026

*Comparative Analysis of RSSI–CSI Localization of Hidden IoT Devices in
Cluttered Indoor Environments*

Spoken script, in date order. About 10–12 minutes. Lines in *[brackets]*
are slide or demo cues, not spoken.

---

## 0. Opening (30 s)

*[Title slide]*

Good morning. Today we will go through everything done on the thesis since
the proposal, in date order: what we built, what we measured, what went
wrong, and what we changed because of it. In short: the hardware and
software work from end to end, we ran our first real Calibration session,
and that session told us the Anchor layout must change before we collect
the final results.

---

## 1. April – June: proposal and panel revisions (1 min)

*[Slide: timeline, April–June]*

In late April we set up the manuscript and split it into chapters. In early
June we revised it for the panel. The Revision Response Log was evaluated on
**7 June**. The main changes:

- A shorter title: *Comparative Analysis of RSSI–CSI Localization of Hidden
  IoT Devices in Cluttered Indoor Environments*.
- A new subsection, *Operational Definition of Terms*: hidden IoT device,
  wanted and unwanted device, non-cooperative device, RSSI, CSI and the
  localization output.
- Clearer differences between the baseline and proposed system IPOs, and a
  note on how Algorithm 1 relates to Yang et al. and Li et al.
- How each non-functional requirement will be measured.
- Device classification, wanted versus unwanted, both in the method and in
  the output, with test cases for close-proximity devices.

---

## 2. July: first sniffing firmware and the processing pipeline (1 min)

*[Slide: ESP32 board photo, data-flow diagram]*

In July we started on hardware. On **13 July** the ESP32 firmware could
sniff both RSSI and CSI from WiFi frames, and it builds in both the Arduino
IDE and ESP-IDF. On **17–18 July** we built the first preprocessing pipeline
on the Gateway side, which turns raw sniffed lines into processed data, with
a real-time mode.

---

## 3. August: getting the data off the Anchors wirelessly (1.5 min)

*[Slide: architecture v1: Anchors → ESP-NOW → Relay → UART → Raspberry Pi]*

Our first wireless design used a Raspberry Pi. On **17–18 August** we added
a MATLAB visualizer that updates in real time, and an rsync script to pull
Captures from the Pi.

On **19–24 August** the Anchors started sending their data to a receiving
ESP32 over **ESP-NOW**, which passed it to the Pi over UART. By 24 August
three ESP32s were talking over ESP-NOW with CSI sniffing turned on.

On **28 August** we did our first two-Anchor capture: 3,760 CSI Records from
66 devices. This capture set the thresholds we use later. A strong device at
about −65 dBm gave a stable CSI pattern, with a correlation of about 0.75 to
0.8 within a window. Background devices at −85 dBm and below gave almost
none, 0.0 to 0.1, and sent only 0.02 to 0.2 frames per second. So we
learned two things: weak signals are useless for CSI, and we need our own
steady transmitter for calibration.

---

## 4. September: a simpler system and a written design (2 min)

*[Slide: architecture v2: Anchors → ESP-NOW → Relay → WiFi UDP → Laptop]*

On **10 September** the Relay began forwarding Captures to the laptop over
WiFi UDP. That made the Pi unnecessary, and on **18 September** we recorded
the decision (ADR-0001): **the laptop is the Gateway, and the Raspberry Pi
is retired.** One fewer device, no SSH setup and no sync loop.

On the same day we cleaned up the codebase for the team: one command
installs the tools, a Makefile runs each step, a glossary fixes our terms
(Anchor, Relay, Gateway, Beacon, Record, Trial), and a README helps new
members get started. We made the first wireless capture on the MP700 pocket
WiFi, and built a live CSI dashboard in Python.

That first capture showed a bug: **98 % of the Records were the Relay's own
UDP frames**, picked up by the Anchors. We fixed the Anchor firmware so it
drops the Relay's and the access point's frames before sending anything on.

*[Slide: the three localizers]*

Also on 18 September we wrote down the full design in two decision records,
checked against the primary sources:

- **ADR-0002, the algorithms.** The **baseline** is k-NN with k = 3 on RSSI
  plus CSI. The **Scout** is a mixture density network on RSSI that gives
  a likely area with a 95 % bounding box. The **Sniper** is a particle
  filter inside that box that uses the CSI pattern (D-CFR) to refine the
  estimate. If fewer than three Anchors hear the target well, the Sniper
  does not run and we fall back to the Scout.
- **ADR-0003, the protocol.** Six ESP32s: four Anchors, one Relay, one
  Beacon. A Calibration session over a grid of Reference points, then Test
  positions, at least 3 Trials each with at least 30 sufficient windows.
  The protocol was written before any results existed, so it cannot be
  tuned to them.

---

## 5. October: the full software pipeline, then the Beacon (1.5 min)

*[Demo or slide: simulator output and error plot]*

On **2 October** we built the whole localization pipeline and tested it on
simulated data:

- a spatial simulator that writes Captures in the same format as the real
  system, with known true positions,
- the Radio map, an evaluation harness and the k-NN baseline,
- a per-Anchor CSI stability score and an RSSI-floor flag,
- the MDN Scout with its bounding box and zone accuracy,
- the Sniper particle filter, the fallback rule, and the full proposed
  pipeline next to the baseline.

So by early October, any real capture could go through the full
comparison.

On **6 October** we wrote a capture runbook. A capture on **7 October**
turned out to have no Beacon in it: the device we had taken for the Beacon
was the Relay. That is why on **26 October** we wrote dedicated **Beacon
firmware**: an ESP32 that transmits steadily from a fixed MAC address. On
**29 October** we added more fields to every Record, 15 per line.

---

## 6. 29–30 October: the TechHub Calibration session (1 min)

*[Slide: TechHub floor plan, 62 points, Anchors in the corners]*

On **29 and 30 October** we ran our first real Calibration session in
TechHub: a 12 × 6 m room, four Anchors in the corners, and **62 Reference
points** on a 1.2 m grid, about 5 minutes of recording at each. Points 1 to
28 on day 1, points 29 to 62 on day 2.

---

## 7. 1–2 November: what the session told us (2 min)

*[Slide: coverage heatmap]*

We analysed the session on **1 November**. Every number comes from a
generated report, and the write-up is Appendix H of the thesis.

**The main finding: with corner Anchors, the Sniper can run in only 0.5 %
of Beacon windows.** The Sniper needs at least three Anchors above −80 dBm,
and most of the room had zero or one.

*[Slide: hear rate versus distance]*

**It is a distance problem.** Within 2 m of an Anchor, 100 % of points were
heard above the floor; at 2–4 m, 81 %; at 4–6 m, 28 %; beyond 8 m, 5 % or
less. The 15 hardest points all lie in the middle of the room, farthest
from every corner. The rule of thumb: **every point needs three Anchors
within about 4 m.** Lowering the threshold does not fix it, because below
about −85 dBm the CSI is unstable anyway.

Other findings:

- Trimming the start and end of each recording changes almost nothing, so
  about 5 minutes per point is enough.
- Drift overnight is small, −1 to +3 dB.
- RSSI falls with distance as expected (r = −0.78), which confirms we walked
  the points in the right order.
- Faults on Anchor A1 came from a high-voltage power bank, not the board. We
  now power every Anchor from a standard 5 V bank.

*[Slide: layout options A / B / C]*

On **2 November** we fitted a path-loss model to the session and searched
Anchor layouts. One Anchor reaches about 3.9 m. Covering the whole room
would need 11 to 13 Anchors. **We chose option B:** a **4.8 × 4.8 m trial
area** with our four Anchors on stands in a 2.4 m square, and **21
Reference points**. The model says this covers 100 % of the area, against
20 % with the same four Anchors in the corners. It needs no new hardware,
and the Calibration fits in one day.

So the October session counts as a **pilot**. It justified the final layout,
and we will record the Calibration again on the new one.

We also built **`make check-point`**, a live checker that tells the operator
on site whether the current point is good before moving on. Run over the 62
pilot points, it agrees with the full report on every one. The tests now run
on both Linux and native Windows.

---

## 8. 1 December: bringing the manuscript up to date (1 min)

*[Slide: endorsement letter vs manuscript]*

Yesterday we brought the manuscript in the repository in line with the
version the panel accepted. We restored the official title and the
subsection *Operational Device Classification Logic*, both of which were
missing from the repository copy, and synced the revised manuscript.

We also checked the December System Evaluation Endorsement letter, 34 items
over 15 objectives, against the manuscript. Most rows already match the
methodology. The gaps are mostly in the front matter: the abstract states
results we do not have yet, the introduction still names RSSI-only
trilateration and the Bunzel Building instead of the k-NN baseline and
TechHub. Six decisions are open on how far the letter and the thesis should
match.

---

## 9. What comes next (1 min)

*[Slide: remaining steps]*

In order:

1. **Hardware:** 5 V power for every Anchor, Beacon power, stands at table
   height, antenna orientation.
2. **Test positions:** place P1–P10 for the new layout.
3. **Capture day:** record two pilot points first as a check, then the full
   21-point Calibration, with the live checker running.
4. **Test-position day:** P1–P10, three Trials each, plus one Trial with a
   different device.
5. **Evaluation:** k-NN versus the Scout versus the Scout with the Sniper,
   on the real data.
6. **Thesis:** the results chapter and the pilot-to-final-layout section.

Alongside that, the code still needs a per-window result log, the standard
deviation of the error, ΔMAE for the disturbance Trials, Anchor uptime
reports, and device classification by cooperation, visibility and
stationarity, which the manuscript promises.

---

## 10. Closing (20 s)

To sum up: the system works from the Anchors to the results, the full
comparison runs on simulated data, and our first real session showed that
the Anchors must be closer together. We have a layout that fixes this, and
the next step is the capture day. We have **no real accuracy results yet**.
Those come from the Test-position day. Thank you, and we welcome your
questions.

---

## Backup: questions to expect

- **"Why not keep the whole room?"** It needs 11–13 Anchors; we have four.
  The thesis keeps the full-room plan as the design and reports the smaller
  trial area as a test-time hardware limit.
- **"Is 0.5 % a failure?"** It is a finding about Anchor spacing, not about
  the method, and it gave us the 4 m rule for any deployment: about one
  Anchor per 6 m² in an open room. Walls would shorten the range.
- **"Do you have accuracy numbers?"** Only a leave-one-out sanity check on
  the pilot, a median of 1.84 m, close to the 1.2 m grid spacing, so it says
  little about real accuracy. The real numbers come from the Test positions.
- **"Edge points of the new area?"** The model puts some at the −80 dBm
  floor. There the Sniper falls back to the Scout by design, and that
  fallback rate is one of the metrics we report.
