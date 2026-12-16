"""ENGINE VERIFICATION ONLY on a seeded SYNTHETIC fixture.
Proves the harness runs end-to-end. Output is labelled synthetic everywhere
and must never be quoted as strategy evidence."""
import json, random, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from src.backtest import evaluate, walk_forward
from src.market import fit_market_blend_weight
from src.util import write_json, now_iso

rng = random.Random(7)
teams = [f"T{i:02d}" for i in range(30)]
skill = {t: rng.gauss(0, 6) for t in teams}
records = []
for i in range(600):
    h, a = rng.sample(teams, 2)
    margin = skill[h]-skill[a] + 3.0 + rng.gauss(0, 12)
    model_p = 1/(1+pow(2.71828, -(skill[h]-skill[a]+3.0)/7.0))
    market_p = min(0.97, max(0.03, model_p + rng.gauss(0, 0.05)))
    price = round(market_p, 2)
    won = margin > 0
    records.append({"date_index": i, "model_prob": round(model_p,4), "market_prob": round(market_p,4),
                    "outcome": 1 if won else 0, "market_price": price, "won": won, "contracts": 10})
def fit(train):
    # calibrate: shrink train probs toward train base rate (simple, leakage-free)
    base = sum(r["outcome"] for r in train)/len(train)
    return lambda r: min(0.99, max(0.01, 0.8*r["model_prob"] + 0.2*base))
oos = walk_forward(records, fit, min_train=200)
rep = evaluate(oos)
blend = fit_market_blend_weight([r["model_prob"] for r in oos], [r["market_prob"] for r in oos], [r["outcome"] for r in oos])
out = {"data_basis": "SYNTHETIC FIXTURE (seed 7) — engine verification only, NOT strategy evidence and NOT from any official source",
       "generated_at": now_iso(), "n_oos": len(oos), "evaluation": rep, "market_blend_fit_on_oos_for_demo_only": blend,
       "warning": "Blend weight above is fitted on the same synthetic OOS set ONLY to exercise code paths; production fitting must use prior folds."}
write_json(Path("data/backtest_report.json"), out)
print(json.dumps({"n": rep["n"], "logloss_model": rep["logloss_model"], "logloss_market": rep.get("logloss_market"), "net_pnl": rep["net_pnl"]}, indent=2))
