## Current status: read first

The TechHub Calibration session (29-30 Oct 2026) worked as a pilot only. With
corner Anchors the Sniper can run in 0.5 % of Beacon windows, so the layout
must change and the session must be recorded again before the Test-position
day. Findings, where every number comes from, and the next steps:
`docs/findings/2026-11-01-techhub-calibration.md`. Work is tracked in
GitHub issue #57 and its sub-issues.

Decided 2026-11-02 (#49, ADR-0003 Amendments): the recapture uses a
4.8 x 4.8 m trial area with the four Anchors on stands in a 2.4 m square,
21 Reference points: `layouts/techhub_trial_4p8.yaml`. The live checker
`make check-point` (#50) is done and must keep running on native Windows
(CI runs the tests on windows-latest).

2026-12-02: the recapture was actually recorded on a smaller area, 5 x 5
tiles (3.0 m), Anchors on the inner 1.8 m square, 12 Reference points and
4 Test positions: `layouts/techhub_tiles_5x5.yaml`. The saved folder names
(`data/recapture/calibration/R01`...) are kept, so in that layout an R name
does not give the 4.8 m spot. 11 of 12 points have < 30 sufficient windows;
the team accepted the data as is. No ADR-0003 Amendment records the change
yet. Test day, phone Trial and scoring: runbook step 10b
(`make import-session KIND=test`, `make eval-real`).
`make wizard` (`gateway/wizard.py` on `gateway/session_flow.py`) runs a
Beacon Test or Calibration session step by step; `make status` prints the
next step. Decided 2026-12-04: record a new Calibration (on the channel the
Tests use) before multi-device work; the wizard never writes into the
accepted `data/recapture/calibration`.

## Agent skills

### Issue tracker

Issues are tracked in GitHub Issues for `mcdylanb/Thesis-2026` via the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Triage labels

The five canonical triage labels are used as-is (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`). See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `CONTEXT.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.

### Tooling

Tool install (`uv`, `gh`, `make`, `latexmk`, Arduino IDE) and the Makefile targets are in `README.md`. Run `make test` before committing Python changes.
