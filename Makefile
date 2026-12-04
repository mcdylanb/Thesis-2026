# Gateway toolchain. Every target lists its Windows equivalent for teammates
# running native Windows Python (no make): run those in PowerShell instead.
#
# One-time: install uv (macOS: brew install uv | Windows: winget install astral-sh.uv)

UV      ?= uv
RUN     := $(UV) run
DATA    ?= data
OUT     ?= out/windows.jsonl
SYNTH   ?= synth_data
SIM     ?= sim_data
LAYOUT  ?= layouts/techhub_default.yaml
SIM_MIN_STABILITY ?= 0
SESSION_SRC ?= data/4-sniffer-1-beacon-mode-irl/compiled_data
REAL    ?= out/techhub
FAULTS  ?= --fault A1:p28,p47,p53,p57,p61
PORT    ?= /dev/ttyUSB0
BIND_IP ?= 0.0.0.0
UDP_PORT ?= 5555
ANCHOR  ?= A1
IP      ?=
KIND    ?= calibration
DEVICE  ?=
AT      ?=
MIN_STABILITY ?=
POINT   ?=
SAVE_SESSION ?= data/recapture/calibration
NOTE    ?=
REPLACE ?=
FORCE   ?=
CONFIRM ?=
SAVE_LAYOUT ?= layouts/techhub_tiles_5x5.yaml
STAMP   ?=
TRUTH   ?=
DEMO_LAYOUT ?= layouts/demo_tiles_6x5.yaml
FILE    ?= $(lastword $(sort $(wildcard $(DATA)/$(ANCHOR)_*.csv)))

.PHONY: help setup test synth sim import-session calibration-report trim-ablation calibration-plots layout-search eval eval-real eval-baseline eval-scout preprocess wizard status listen check-point save-point clean-session demo-viz phone-ping capture dashboard replay thesis clean

help:
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-14s %s\n", $$1, $$2}'

setup: ## Create .venv with dev+capture+viz+scout+wizard extras | win: uv sync --extra dev --extra capture --extra viz --extra scout --extra wizard
	$(UV) sync --extra dev --extra capture --extra viz --extra scout

test: ## Run the pytest suite                      | win: uv run --extra dev --extra scout pytest
	$(RUN) --extra dev --extra scout pytest

synth: ## Generate a synthetic Trial's Captures      | win: uv run python -m gateway.synth --out synth_data
	$(RUN) python -m gateway.synth --out $(SYNTH)

sim: ## Simulated calibration + test sessions      | win: uv run python -m gateway.sim --layout layouts/techhub_default.yaml --out sim_data
	$(RUN) python -m gateway.sim --layout $(LAYOUT) --out $(SIM)

import-session: ## Real per-point zips in SESSION_SRC -> REAL (KIND=test DEVICE=phone AT="P1=R04 ...") | win: uv run python -m gateway.session_import --src data/4-sniffer-1-beacon-mode-irl/compiled_data --out out/techhub
	$(RUN) python -m gateway.session_import --src $(SESSION_SRC) --out $(REAL) --layout $(LAYOUT) --session $(KIND) $(if $(DEVICE),--device $(DEVICE)) $(if $(AT),--at $(AT))

calibration-report: ## Radio map + quality report for REAL | win: uv run python -m gateway.calibration_report --session out/techhub/calibration --out out/techhub/report --fault A1:p28,p47,p53,p57,p61
	$(RUN) python -m gateway.calibration_report --session $(REAL)/calibration --out $(REAL)/report $(FAULTS)

trim-ablation: ## Trimmed vs untrimmed Radio map for REAL  | win: run the import-session line, then again with --untrimmed --out out/techhub_untrimmed, then uv run python -m gateway.trim_ablation --trimmed out/techhub --untrimmed out/techhub_untrimmed --out out/techhub/trim_ablation
	$(RUN) python -m gateway.session_import --src $(SESSION_SRC) --out $(REAL) --layout $(LAYOUT)
	$(RUN) python -m gateway.session_import --src $(SESSION_SRC) --out $(REAL)_untrimmed --layout $(LAYOUT) --untrimmed
	$(RUN) python -m gateway.trim_ablation --trimmed $(REAL) --untrimmed $(REAL)_untrimmed --out $(REAL)/trim_ablation

calibration-plots: ## Heatmaps over the room for REAL (after the two above) | win: uv run --extra viz python -m gateway.plot_calibration --report out/techhub/report/report.json --loo out/techhub/trim_ablation/loo.json --out out/techhub/plots
	$(RUN) --extra viz python -m gateway.plot_calibration --report $(REAL)/report/report.json --loo $(REAL)/trim_ablation/loo.json --layout $(LAYOUT) --out $(REAL)/plots

layout-search: ## Anchor layouts vs the REAL fitted signal fade | win: uv run python -m gateway.layout_search --report out/techhub/report/report.json --layout layouts/techhub_default.yaml --out out/techhub/layout_search
	$(RUN) python -m gateway.layout_search --report $(REAL)/report/report.json --layout $(LAYOUT) --out $(REAL)/layout_search

eval: sim ## k-NN, Scout and proposed side by side   | win: run the sim line, then uv run --extra scout python -m gateway.sniper --sim sim_data --layout layouts/techhub_default.yaml --out out/eval --min-stability 0
	$(RUN) --extra scout python -m gateway.sniper --sim $(SIM) --layout $(LAYOUT) --out out/eval --min-stability $(SIM_MIN_STABILITY)

eval-real: ## k-NN, Scout and proposed on REAL/calibration + REAL/test (MIN_STABILITY=0 -> REAL/eval_gate0) | win: uv run --extra scout python -m gateway.sniper --sim out/recapture_tiles --layout layouts/techhub_tiles_5x5.yaml --out out/recapture_tiles/eval
	$(RUN) --extra scout python -m gateway.sniper --sim $(REAL) --layout $(LAYOUT) --out $(REAL)/eval$(if $(MIN_STABILITY),_gate$(MIN_STABILITY)) $(if $(MIN_STABILITY),--min-stability $(MIN_STABILITY))

eval-baseline: sim ## k-NN baseline on simulated data            | win: run the sim line, then uv run python -m gateway.evaluate --sim sim_data --layout layouts/techhub_default.yaml --out out/eval
	$(RUN) python -m gateway.evaluate --sim $(SIM) --layout $(LAYOUT) --out out/eval

eval-scout: sim ## MDN Scout next to the k-NN baseline      | win: run the sim line, then uv run --extra scout python -m gateway.scout --sim sim_data --layout layouts/techhub_default.yaml --out out/eval
	$(RUN) --extra scout python -m gateway.scout --sim $(SIM) --layout $(LAYOUT) --out out/eval

preprocess: ## Windows+features from captures in DATA  | win: uv run python -m gateway --in data --out out/windows.jsonl --summary
	$(RUN) python -m gateway --in $(DATA) --out $(OUT) --summary

wizard: ## Guided session: checks, record, save, score (arrow keys) | win: uv run --extra scout --extra wizard python -m gateway.wizard
	$(RUN) --extra scout --extra wizard python -m gateway.wizard

status: ## Where is this session, and what to run next | win: uv run python -m gateway.wizard status
	$(RUN) python -m gateway.wizard status

listen: ## Wireless: land the Relay's UDP stream   | win: uv run python scripts/relay_udp_listener.py --outdir data
	$(RUN) python scripts/relay_udp_listener.py --bind-ip $(BIND_IP) --port $(UDP_PORT) --outdir $(DATA)

check-point: ## Live: does this point have 3 strong Anchors? | win: uv run python -m gateway.check_point --data data
	$(RUN) python -m gateway.check_point --data $(DATA)

phone-ping: ## Phone target: ping IP=<phone-ip> at 20 Hz | win: uv run python scripts/phone_pinger.py 192.168.x.y
	@test -n "$(IP)" || { echo "usage: make phone-ping IP=<phone-ip>"; exit 2; }
	$(RUN) python scripts/phone_pinger.py $(IP)

save-point: ## After GOOD: copy the point to SAVE_SESSION/POINT | win: uv run python -m gateway.save_point R01 --session data/recapture/calibration
	$(if $(POINT),,$(error give the point: make save-point POINT=R01))
	$(RUN) python -m gateway.save_point $(POINT) --data $(DATA) --session $(SAVE_SESSION) --layout $(SAVE_LAYOUT) $(if $(NOTE),--note "$(NOTE)") $(if $(REPLACE),--replace) $(if $(FORCE),--force)

clean-session: ## Archive old captures before a session (CONFIRM=1 to move) | win: uv run python -m gateway.clean_session --yes
	$(RUN) python -m gateway.clean_session --data $(DATA) $(if $(CONFIRM),--yes)

demo-viz: ## Scout picture of a capture: STAMP=... TRUTH="1.8 1.5" | win: uv run --extra scout --extra viz python scripts/demo_scout_viz.py --stamp <stamp> --truth 1.8 1.5
	$(if $(STAMP),,$(error give the capture stamp: make demo-viz STAMP=20261202_094250))
	$(UV) run --extra scout --extra viz python scripts/demo_scout_viz.py --capture $(DATA) --stamp $(STAMP) --layout $(DEMO_LAYOUT) $(if $(TRUTH),--truth $(TRUTH))

capture: ## Serial fallback: PORT=/dev/cu.usbserial-XXXX | win: uv run python scripts/uart_listener_2.py --port COM3 --outdir data
	$(RUN) python scripts/uart_listener_2.py --port $(PORT) --outdir $(DATA)

dashboard: ## Live plots of the newest ANCHOR Capture   | win: uv run python scripts/live_csi_dashboard.py --data data --anchor A1
	$(RUN) python scripts/live_csi_dashboard.py --data $(DATA) --anchor $(ANCHOR)

replay: ## Play back FILE=data/A1_x.csv offline       | win: uv run python scripts/live_csi_dashboard.py --file data/A1_x.csv --from-start --replay-rate 6
	$(RUN) python scripts/live_csi_dashboard.py --file $(FILE) --from-start --replay-rate 6

thesis: ## Build thesis/main.pdf with latexmk       | win: cd thesis; latexmk -pdf main.tex
	cd thesis && latexmk -pdf main.tex

clean: ## Remove build outputs and caches          | win: remove .venv, out/, synth_data/, sim_data/, thesis build files by hand
	rm -rf .venv out $(SYNTH) $(SIM) .pytest_cache
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
	-cd thesis 2>/dev/null && latexmk -C main.tex
