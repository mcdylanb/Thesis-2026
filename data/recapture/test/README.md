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
