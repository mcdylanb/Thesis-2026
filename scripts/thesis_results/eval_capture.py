"""Run gateway.sniper's proposed pipeline and also save per-window errors."""
import json, sys
from pathlib import Path
import gateway.evaluate as ev
from gateway.sim import load_layout
from gateway.sniper import SniperConfig, run_proposed

calls = []
_orig = ev.metrics
def metrics(errors, *a, **k):
    calls.append(list(errors))
    return _orig(errors, *a, **k)
ev.metrics = metrics

sim, layout, out, seed = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), int(sys.argv[4])
res = run_proposed(sim, load_layout(layout), out, SniperConfig(min_stability=0.0, seed=seed))
n_trials = len(res["proposed"]["trials"])
overall = [c for i, c in enumerate(calls) if (i + 1) % (n_trials + 1) == 0]
assert len(overall) == 3, len(overall)
names = ["baseline", "scout", "proposed"]
for name, errs in zip(names, overall):
    assert abs(sum(errs) / len(errs) - res[name]["overall"]["mae_m"]) < 1e-9
json.dump(dict(zip(names, overall)), open(out / "errors.json", "w"))
print("ok", {n: round(res[n]["overall"]["mae_m"], 3) for n in names})
