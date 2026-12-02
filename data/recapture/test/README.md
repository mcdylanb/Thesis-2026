# Beacon Test Trials, 2026-12-02 (5 x 5-tile layout)

Saved as P1-P4, but the Beacon was **not** on the layout's Test positions
(the tile centres). It stood on these Reference point marks:

| Folder | Mark | x, y (m) |
|---|---|---|
| P1 | R04 | 1.2, 1.8 |
| P2 | R13 | 1.2, 0.6 |
| P3 | R06 | 2.4, 1.8 |
| P4 | R08 | 0.6, 1.2 |

So these are revisits of trained spots (recorded 1-2 h after Calibration),
not held-out Test positions (ADR-0003). Import with the mapping:

    make import-session KIND=test SESSION_SRC=data/recapture/test LAYOUT=layouts/techhub_tiles_5x5.yaml REAL=out/recapture_tiles AT="P1=R04 P2=R13 P3=R06 P4=R08"

Field notes per point are in `points_log.csv`. P1 and P2 are noted
"after reset"; what was reset is not recorded yet.

# Phone and laptop Test Trials, 2026-12-02 evening

Cross-device Trials on the same 5 x 5-tile layout. The Beacon was off. The
devices joined an Android phone's own 2.4 GHz hotspot (never `TP-Link_40F1`),
and the Windows laptop pinged the iPhone at 20 Hz (`scripts/phone_pinger.py`).
MACs are in `layouts/techhub_tiles_5x5.yaml` (`iphone`, `laptop`, `android`).

**Channel 6, not 11.** The hotspot would not land on channel 11, so the
TP-Link, the Relay and all four Anchors were moved to channel 6 for these
Trials. Calibration and the Beacon Trials above were on channel 11.

Every Trial sits on a Reference point mark, so these are revisits, not
held-out Test positions (ADR-0003). `points_log.csv` in each folder says
"SHORT 0.0 min": `save-point` counts the Beacon, which was off; ignore it.

## `iphone/`: the iPhone alone

| Folder | iPhone on | Recorded |
|---|---|---|
| P1 | R04 (1.2, 1.8) | 18:04 |
| P2 | R13 (1.2, 0.6) | 18:52 (re-recorded: the 18:17 listener wrote nothing) |
| P3 | R06 (2.4, 1.8) | 18:26 |
| P4 | R08 (0.6, 1.2) | 18:35 |

    make import-session KIND=test DEVICE=iphone SESSION_SRC=data/recapture/test/iphone LAYOUT=layouts/techhub_tiles_5x5.yaml REAL=out/recapture_iphone AT="P1=R04 P2=R13 P3=R06 P4=R08"

## `multi/`: the iPhone and the laptop at once

Each recording holds both devices on different marks. Import it twice, once
per device, with that device's marks:

| Folder | iPhone on | Laptop on | Recorded |
|---|---|---|---|
| P1 | R04 | R11 (1.8, 1.2) | 19:28 |
| P2 | R13 | R03 (0.6, 1.8) | 19:36 |
| P3 | R06 | R02 (1.8, 2.4) | 19:43 |
| P4 | R08 | R14 (1.8, 0.6) | 19:51 (data stopped after about 4 min) |

    make import-session KIND=test DEVICE=iphone SESSION_SRC=data/recapture/test/multi LAYOUT=layouts/techhub_tiles_5x5.yaml REAL=out/recapture_multi_iphone AT="P1=R04 P2=R13 P3=R06 P4=R08"
    make import-session KIND=test DEVICE=laptop SESSION_SRC=data/recapture/test/multi LAYOUT=layouts/techhub_tiles_5x5.yaml REAL=out/recapture_multi_laptop AT="P1=R11 P2=R03 P3=R02 P4=R14"

The laptop's MediaTek Wi-Fi 6E card was switched out of 802.11ax in Device
Manager before these runs; in Wi-Fi 6 mode the Anchors barely capture it.

## `multi_first/`: the first combined run

P1 = iPhone on R04, laptop on R11, recorded 19:08 with the laptop still in
Wi-Fi 6 mode, so it holds good iPhone data but almost no laptop data. It
was replaced in `multi/` by the 19:28 run and is kept as an extra iPhone
Trial at R04.

For every import, copy the Calibration session next to the test session
before scoring: `cp -r out/recapture_tiles/calibration out/recapture_<name>/`,
then `make eval-real REAL=out/recapture_<name> LAYOUT=layouts/techhub_tiles_5x5.yaml`.
