"""Robustness: rerun the whole pipeline on 20 other random draws of the same dummy world.

One test window on one random draw can flatter a model. Here generate_data.py builds 20 more draws (different seeds,
same built-in relationships) of both the 140-dealer network and the pilot network, train_models.py runs on each in
metrics-only mode, and the spread of the results is written to data/robustness.json for the dashboard and the notes.
Run: .venv/bin/python robustness.py   (about 5 minutes; draws go to .seeds/, which git ignores)
"""
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

HERE = Path(__file__).parent
PY = sys.executable
SEEDS = range(1, 21)

def run(seed):
    out = HERE / ".seeds" / str(seed)
    for extra in ([], ["--pilot"]):
        subprocess.run([PY, "generate_data.py", "--seed", str(seed), "--out", str(out)] + extra, cwd=HERE, check=True, capture_output=True)
    r = subprocess.run([PY, "train_models.py"], cwd=HERE, capture_output=True, text=True, env={**os.environ, "UC09_DATA": str(out), "UC09_QUICK": "1"})
    line = next((l for l in r.stdout.splitlines() if l.startswith("METRICS ")), None)
    if line is None:
        print(f"seed {seed} failed:\n{r.stderr[-800:]}"); return None
    m = json.loads(line[8:]); m["seed"] = seed
    print(f"seed {seed:2d}: model ÷ Act rule {m['cost_model'] / m['cost_act']:.2f}  AUC {m['auc_model']:.2f} vs {m['auc_rule']:.2f}  "
          f"action model ÷ plan for all {m['act_model'] / m['act_plan']:.2f}  ARI {m['ari']:.2f}", flush=True)
    return m

with ThreadPoolExecutor(4) as ex:
    runs = [m for m in ex.map(run, SEEDS) if m]

def q(vals):
    v = np.array(vals, float)
    return dict(median=float(np.median(v)), lo=float(np.percentile(v, 10)), hi=float(np.percentile(v, 90)), min=float(v.min()), max=float(v.max()))
best_simple = [min(m["cost_act"], m["cost_any"], m["cost_none"]) for m in runs]
summary = dict(
    n=len(runs),
    ratio_vs_act=q([m["cost_model"] / m["cost_act"] for m in runs]),
    ratio_vs_best_simple=q([m["cost_model"] / b for m, b in zip(runs, best_simple)]),
    beats_best_simple=int(sum(m["cost_model"] < b for m, b in zip(runs, best_simple))),
    auc_model=q([m["auc_model"] for m in runs]), auc_rule=q([m["auc_rule"] for m in runs]),
    test_pos=q([m["test_pos"] for m in runs]),
    per_dealer_vs_flat=q([m["pd_model"] / m["pd_flat"] for m in runs]),
    calibrated=int(sum(m["calibrated"] for m in runs)),
    ari=q([m["ari"] for m in runs]), sil_k4_best=int(sum(m["sil_best_k"] == 4 for m in runs)),
    act_vs_plan=q([m["act_model"] / m["act_plan"] for m in runs]), act_vs_none=q([m["act_model"] / m["act_none"] for m in runs]),
    act_vs_rule=q([m["act_model"] / m["act_rule"] for m in runs]), act_beats_plan=int(sum(m["act_model"] < m["act_plan"] for m in runs)),
)
(HERE / "data" / "robustness.json").write_text(json.dumps(dict(summary=summary, runs=runs), indent=1))
print(json.dumps(summary, indent=1))
