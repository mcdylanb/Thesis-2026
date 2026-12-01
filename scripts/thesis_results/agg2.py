import json, sys, glob, statistics as st
import numpy as np
S = sys.argv[1]
keys = ["mae_m","rmse_m","median_m","p90_m","zone_accuracy","availability","latency_ms_mean","latency_ms_p95","fallback_rate"]
locs = ["baseline","scout","proposed"]
out = {}
for sc in ["normal","dropout","phone","shadow3"]:
    runs = sorted(glob.glob(f"{S}/runs/{sc}/s*/eval/proposed.json"))
    errs = {l: [] for l in locs}; seedvals = {l: {k: [] for k in keys} for l in locs}
    for f in runs:
        d = json.load(open(f)); e = json.load(open(f.replace("proposed.json","errors.json")))
        for l in locs:
            errs[l] += e[l]
            for k in keys:
                v = d[l]["overall"].get(k)
                if v is not None: seedvals[l][k].append(v)
    res = {}
    for l in locs:
        a = np.array(errs[l])
        r = {k: [st.mean(v), st.stdev(v)] for k, v in seedvals[l].items() if v}
        r["pooled_n"] = int(a.size); r["pooled_mae"] = float(a.mean()); r["error_sd"] = float(a.std(ddof=0))
        r["pooled_median"] = float(np.median(a)); r["pooled_p90"] = float(np.percentile(a, 90))
        r["iqr"] = [float(np.percentile(a,25)), float(np.percentile(a,75))]
        r["within_1m"] = float((a <= 1.0).mean()); r["within_2m"] = float((a <= 2.0).mean())
        res[l] = r
    b = seedvals["baseline"]["mae_m"]; p = seedvals["proposed"]["mae_m"]
    res["paired"] = {"wins": sum(pp < bb for pp, bb in zip(p, b)), "n": len(b),
                     "diff_mean": st.mean([pp - bb for pp, bb in zip(p, b)]),
                     "diff_sd": st.stdev([pp - bb for pp, bb in zip(p, b)])}
    out[sc] = res
for l in locs:
    out.setdefault("delta_mae", {})[l] = out["dropout"][l]["mae_m"][0] - out["normal"][l]["mae_m"][0]
json.dump(out, open(f"{S}/runs/summary.json","w"), indent=1)
for sc in ["normal","dropout","phone","shadow3"]:
    print("==", sc, out[sc]["paired"])
    for l in locs:
        r = out[sc][l]
        print(f"  {l:9s} MAE {r['mae_m'][0]:.2f}±{r['mae_m'][1]:.2f} RMSE {r['rmse_m'][0]:.2f} med {r['median_m'][0]:.2f} p90 {r['p90_m'][0]:.2f} zone {r['zone_accuracy'][0]*100:.0f}% sd {r['error_sd']:.2f} <1m {r['within_1m']*100:.0f}% <2m {r['within_2m']*100:.0f}% ms {r['latency_ms_mean'][0]:.3f} fb {r.get('fallback_rate',[None])[0]} n {r['pooled_n']}")
print("dMAE", out["delta_mae"])
