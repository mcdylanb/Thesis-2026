# Data-gathering demo: step by step

How we record one Calibration session, shown live. Each step lists what to
**do**, what to **say**, and what the audience should **see**. The detail and
troubleshooting are in `docs/wireless-capture-runbook.md`; this is the demo
version.

```
Beacon ──WiFi frames──▶ Anchors A1–A4 ──ESP-NOW (ch 11)──▶ Relay ──WiFi UDP──▶ MP700 ──▶ Laptop (make listen)
```

**Roles:** an *operator* at the laptop and a *field person* who moves the
Beacon. Two terminals open on the laptop.

**Two setups.** The steps are the same; only the area, the layout file and
the point names change.

| | Full trial area (capture day) | Small demo area (test run, as on 2 Dec) |
|---|---|---|
| Area | 4.8 × 4.8 m (8 × 8 tiles) | 3.6 × 3.0 m (6 × 5 tiles of ~60 cm) |
| Anchors | on stands, 2.4 m square inside the area | the four corners, counter-clockwise: A1 (0, 0), A2 (3.6, 0), A3 (3.6, 3.0), A4 (0, 3.0) |
| Layout file | `layouts/techhub_trial_4p8.yaml` | `layouts/demo_tiles_6x5.yaml` |
| Points | R01…R25 (21 Reference points) | P1 = centre (1.8, 1.5); T01…T42 tile corners |
| Save with | `make save-point POINT=R01` | `make save-point POINT=P1 SAVE_LAYOUT=layouts/demo_tiles_6x5.yaml SAVE_SESSION=data/demo` |
| Radio map | recorded (Calibration) | simulated from the TechHub signal fit |
| Methods shown | k-NN, Scout, Scout + Sniper | Scout only |

---

## Before the demo (not shown, ~30 min)

| # | Do | Check |
|---|---|---|
| 1 | Mark the 4.8 × 4.8 m area and the 21 Reference points on the floor tiles (`layouts/techhub_trial_4p8.yaml`) | Points labelled R01…R25, no R07/R09/R17/R19 |
| 2 | Put the four Anchors on 77 cm stands: A4 at R07 (1.2, 1.2), A3 at R09 (3.6, 1.2), A1 at R17 (1.2, 3.6), A2 at R19 (3.6, 3.6), each on a **standard 5 V** power bank | Measure and photograph the positions |
| 3 | MP700 on, 2.4 GHz **channel 11 fixed** | Runbook step 2 |
| 4 | Laptop on `TP-Link_40F1`, static IP `192.168.0.197`, VPN off | `ping 192.168.0.1` replies |
| 5 | Relay powered | Its Serial Monitor shows `wifi_connected … channel=11` |
| 6 | `make test` | All pass |
| 7 | Beacon on USB serial for a moment | `INFO,beacon,… rate_hz=20,sent=…,fail=0`: `sent` climbs by ~100 every 5 s |
| 8 | `make clean-session`, then `make clean-session CONFIRM=1` (stop `make listen` first) | Old captures move to `data/_archive/<time>/`; `data/recapture/calibration/` is empty |

*Small demo area instead:* mark 6 × 5 tiles, put the Anchors on the four
corners (A1 bottom-left, then counter-clockwise), and mark the centre P1 at
3 tiles across, 2.5 tiles up.

---

## Part 1: Show the chain is alive (2 min)

**Step 1. Start the listener** (terminal 1)

```sh
make listen
```

- **Say:** "The laptop is the Gateway. It receives everything the Relay
  forwards over WiFi."
- **See:** a status line every 5 s with `heartbeats` climbing. `lines=0` is
  expected: nothing is transmitting yet.

**Step 2. Switch on the Beacon** and place it on **R01**.

- **Say:** "The Beacon is an ESP32 that transmits steadily from a fixed MAC.
  It stands in for the hidden IoT device."
- **See:** `make listen` prints `new anchor A1 -> data/A1_<stamp>.csv` …
  up to A4, and `lines` starts climbing.

**Step 3 (optional). Show the live signal** (terminal 2)

```sh
make dashboard ANCHOR=A1
```

- **Say:** "This is the raw CSI and RSSI from one Anchor, live."
- **See:** a moving CSI heatmap and RSSI trace. Close it before step 3b.

**Step 3b. Anchor signal check: are the Anchors reliable?** (terminal 2)

Put the Beacon on **R13**, the centre of the area, and run

```sh
make check-point          # Windows: uv run python -m gateway.check_point --data data
```

- **Say:** "Before recording any point, we check that every Anchor hears the
  Beacon reliably. *Heard* is the share of 1 s windows in which the Anchor
  received the Beacon. *Above −80* is the share where the signal was strong
  enough for CSI. An Anchor is *strong* when it is above −80 dBm in more than
  half of the windows."
- **See:** all four Anchors `strong` within about 30 s. R13 is about 1.7 m
  from every Anchor.
- **If an Anchor is weak at the centre**, it is the hardware, not the
  distance. Check its power bank (standard 5 V), its antenna orientation and
  its stand before going on.
- **Also check one Anchor reads within ~5 dB of the others** at the centre.
  On 2 Dec, A4 read −76 dBm against −67 to −71 for the others at the same
  2.3 m. It was still `strong`, but an 8 dB offset pulls every estimate away
  from it. Turn or reseat its antenna and swap its power bank.

**Step 3c. Record-rate check** (30 s, while step 3b runs)

The Beacon sends 20 frames/s, and each Anchor should pass on most of them.
In terminal 1, `make listen`'s `lines` count should climb by about
**40–80 per second** with four Anchors (the October pilot gave ~14 per
Anchor per second).

- **If it climbs by only a few per second**, stop and fix it before
  recording. On 2 Dec it was ~0.5 per Anchor per second, in bursts: only 12
  of 95 seconds had any data. At that rate a 4:30 point gives fewer than the
  30 sufficient windows `check-point` needs.
- Check, in order: the Beacon's `INFO` line (`rate_hz=20`, `fail=0`), an
  Anchor's `STATUS` line (`sent_fail`, `dropped`), the Relay's heartbeat
  `rx`. See the runbook's "Heartbeats arrive but `lines=0`" table.

**Show what an unreliable layout looks like** (replay of the October pilot
with corner Anchors):

```sh
uv run python -m gateway.check_point --data out/techhub/calibration/p56 --layout layouts/techhub_default.yaml --once --span 0
```

```
Anchor   heard    median  above -80  status
A1        39 %   -76 dBm       39 %  weak
A2        74 %   -90 dBm        0 %  weak
A3        98 %   -77 dBm       98 %  strong
A4        98 %   -80 dBm       80 %  strong

WEAK: 2/4 Anchors strong (the Sniper needs 3); sufficient windows 148 (need 30).
```

- **Say:** "This was the *best* point of the old layout, and it still had
  only two strong Anchors. A middle-of-the-room point such as p35 had zero.
  That is why we moved the Anchors closer together."

---

## Part 2: Record one point (the loop, ~5 min per point)

**Step 4. Start a fresh recording for the point.** In terminal 1, Ctrl-C,
then `make listen` again.

- **Why:** every point gets its own session stamp, so its files can't mix
  with the previous point's.
- The field person steps **away** from the Beacon. A body between the
  Beacon and an Anchor costs several dB.

**Step 5. Check the point live** (terminal 2)

```sh
make check-point          # Windows: uv run python -m gateway.check_point --data data
```

- **Say:** "Every 3 seconds this checks whether at least three Anchors hear
  the Beacon above −80 dBm, which the Sniper needs. It tells us on the spot
  whether the point is good, so we don't find out days later."
- **See:** each Anchor's signal over the last 30 s, then a verdict:

| Verdict | Do |
|---|---|
| `KEEP RECORDING` | wait (a point needs about 4:30) |
| `GOOD` | go to step 6 |
| `WEAK` | check the weak Anchor's power, antenna, line of sight; if it stays weak, finish anyway and write a note |
| `NO BEACON` | Beacon on? listener running? |

No pilot point replays as `GOOD` (the corner layout never reached 3 strong
Anchors), so show `GOOD` live on the new layout. It needs about 4:30 of
recording at the point.

**Step 6. Stop and save the point into its named folder**

At `GOOD`: Ctrl-C `make check-point`, Ctrl-C `make listen`, then

```sh
make save-point POINT=R01                       # Windows: uv run python -m gateway.save_point R01 --session data/recapture/calibration
make save-point POINT=R01 NOTE="A2 weak"        # with a field note
```

- **Say:** "This copies the point's four Anchor files into a folder named
  after the point, and logs it."
- **See:**

  ```
  [save-point] R01 saved -> data/recapture/calibration/R01  (session 20261203_091500)
    A1: 2410 rows
    A2: 3122 rows
    A3: 1980 rows
    A4: 2765 rows
  ```

What it does:

- Copies the newest recording (`data/A1…A4_<stamp>.csv`) to
  `data/recapture/calibration/R01/`. The originals stay in `data/` as a
  backup, and each copy is checked by size.
- Adds a row to `data/recapture/calibration/points_log.csv`: point, stamp,
  rows per Anchor, time, note.
- Refuses a typo (`R1`), and refuses to overwrite a saved point.
- **Refuses a recording already saved as another point.** This happens when
  `make listen` wasn't restarted (step 4). On 2 Dec, R02's folder held R01's
  data for this reason. Restart `make listen` and record the point again.
- **Refuses less than 4:30 of Beacon data** (the `GOOD` length). `FORCE=1`
  saves it anyway and logs it as `SHORT`.
- Warns if fewer than four Anchors recorded.
- **Re-recording a point:** `make save-point POINT=R01 REPLACE=1`. The old
  recording moves to `_superseded/`.

**Step 7. Move the Beacon to the next point** and repeat steps 4–6.

- **Pilot check:** record **R01 and R03 first**. Both must end `GOOD` before
  the rest of the session (#53).

---

## Part 3: After the last point (2 min)

**Step 8. Look at the session folder**

```
data/recapture/calibration/
├── points_log.csv
├── R01/  A1_<stamp>.csv  A2_…  A3_…  A4_…
├── R02/  …
└── R25/
```

- **Say:** "One folder per point, named after the point. That is exactly the
  shape our import reads, so nothing is renamed by hand."

**Step 9. Import and check the same evening**

```sh
make import-session  SESSION_SRC=data/recapture/calibration LAYOUT=layouts/techhub_trial_4p8.yaml REAL=out/recapture
make calibration-report REAL=out/recapture FAULTS=
```

- **Say:** "The import trims each point to 4 minutes after a 30 s settle and
  builds the Radio map. The report flags any point with too few good windows,
  so we can re-record it the next morning before the Anchors move."

**Step 10. Back up**

- Zip `data/recapture/calibration/` and upload it the same day.
- Write the journal entry: board MACs, channel, Anchor positions, notes.
- **Do not move the Anchors** before the Test-position day.

---

## Part 4: Show where the algorithm puts the Beacon (2 min)

Works right after any recording, including the small demo area, with no
Calibration needed.

**Step 11. Draw the Scout's estimate**

```sh
make demo-viz STAMP=20261202_094250 TRUTH="1.8 1.5"
# Windows: uv run --extra scout --extra viz python scripts/demo_scout_viz.py --stamp 20261202_094250 --truth 1.8 1.5
# a saved point instead of data/:  make demo-viz DATA=data/demo/P1 STAMP=... TRUTH="1.8 1.5"
```

`STAMP` is the part after `A1_` in the file name. `TRUTH` is where the
Beacon really was, in metres from A1's corner. Leave it out to show the
estimate only. It takes about 30 s and writes to `out/demo_tiles/`:

| File | Shows | Use |
|---|---|---|
| `scout_summary.png` | Tile grid with the averaged probability heatmap, each window's estimate, the median estimate, the true spot; signal per Anchor against the −80 dBm floor | The slide |
| `scout_demo.gif` | One frame per 1 s window: heatmap, 95 % box, estimate, error | Play it live |
| `scout_demo.json` | Every estimate, error and median RSSI | Numbers for charts |

- **Say:** "Each second, the Scout turns the four signal strengths into a
  probability map of where the device is. The red dot is its best guess,
  the dashed box is where it is 95 % sure the device is, and the star is
  where we actually put it."
- **Be clear about what it is:** the demo area has no recorded Calibration,
  so the Scout is trained on a Radio map *simulated* from the signal model we
  fitted in TechHub. The input is the real capture. k-NN and the Sniper need
  a recorded Radio map with real CSI, so they come after the capture day.

**Result of the 2 Dec test run** (Beacon at the centre P1, 10 usable
windows):

| | |
|---|---|
| Median estimate | (1.97, 1.15) m against the true (1.80, 1.50) m |
| Error | median **0.54 m**, mean 0.71 m, worst 1.49 m |
| Signal | A1 −68, A2 −71, A3 −67, A4 −76 dBm; all four above the −80 dBm floor at 2.3 m |

Seven of ten windows were within about 0.6 m. Windows 3–5 jumped about
1.3 m toward A3 when A1's signal dipped.

---

## Quick reference card

```
start:      make clean-session CONFIRM=1           → data/ archived, calibration/ empty
once:       Beacon at the centre, make check-point → all 4 strong, within ~5 dB
            make listen lines climb 40–80/s        → record rate OK

per point:  Ctrl-C + make listen        → fresh recording
            make check-point            → wait for GOOD
            Ctrl-C both
            make save-point POINT=Rxx   → copied to data/recapture/calibration/Rxx/
            move the Beacon

show it:    make demo-viz STAMP=<stamp> TRUTH="x y"   → out/demo_tiles/scout_summary.png + .gif
```

## Lessons from the 2 Dec test run

1. **Low record rate.** ~0.5 Beacon records per Anchor per second, in bursts,
   against 20 frames/s sent. Find the cause before the capture day (step 3c).
2. **A4 reads ~8 dB weak** at the same distance as the others. Check its
   antenna and power bank (step 3b).
3. **Small area, strong signal.** At 2.3 m all four Anchors cleared −80 dBm,
   which agrees with the "three Anchors within about 4 m" rule from the
   pilot.
4. **The chain to a picture works:** capture → preprocessing → Scout →
   visualization ran on the real files without changes.

## Known gaps before the real capture day

- **Import of Test positions:** `make save-point` accepts P1–P10
  (`SAVE_SESSION=data/recapture/test`), but `gateway.session_import` only
  accepts Reference points so far. It needs a small change before the
  Test-position day (#54).
- The `make import-session` / `calibration-report` targets default to the
  pilot's paths, layout and A1 fault list. Always pass the variables shown in
  step 9, so the recapture lands in `out/recapture/` and never overwrites the
  pilot in `out/techhub/`.
- The import needs **all 21 points** saved. Before that it stops with
  `no recording for Rxx`, which also works as a check that nothing was
  missed.
