"""Real-data check for the action model: Bryan, Karlan & Zinman, "Referrals: Peer Screening and Enforcement in a
Consumer Credit Field Experiment" (AEJ: Micro), replication data doi:10.7910/DVN/PBQE5A (CC0, Harvard Dataverse).

A South African lender gave borrowers vouchers to refer friends. Referrers were randomly promised a bonus either if the
friend was approved or if the friend repaid; after approval, half of each group was surprised with a switch. So among
referred friends who got a loan, the repayment incentive in force is random (arms 2 and 3 have it, 1 and 4 do not):
a clean test of whether an extra collection push (a peer asked to see that the loan is repaid) cuts default.

Same tools as the action model in train_models.py: average effect with a bootstrap interval, then a cross-fitted
T-learner, and the doubly robust value of "target the incentive by predicted gain" against "everyone" and "no one".
Put Referrals_data.dta in external/referrals/ (download needs the Dataverse guestbook). Writes data/external_check.json.
Run: .venv/bin/python validate_referrals.py
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import KFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

HERE = Path(__file__).parent
SRC = HERE / "external" / "referrals" / "Referrals_data.dta"
SEED = 9

d = pd.read_stata(SRC, convert_categoricals=False)
d = d[d.charged_off.notna() & d.treatment.isin([1, 2, 3, 4])].copy()          # referred friends who got a loan
d["A"] = d.treatment.isin([2, 3]).astype(int)                                  # repayment incentive in force at repayment time
d["y"] = d.charged_off.astype(int)                                             # loan charged off (default)
X_COLS = ["referred_female", "referred_age", "referred_disposableincome", "referred_applicationscore", "referred_requestedamount", "referred_requestedterm"]
X = d[X_COLS].astype(float)
X = X.fillna(X.median())
p_treat = d.A.mean()                                                           # randomised: the assignment chance is the share treated
print(f"referred borrowers with a loan: {len(d)}; with incentive {int(d.A.sum())}, without {int((1 - d.A).sum())}; defaults {int(d.y.sum())}")

# 1. average effect, bootstrap interval
def ate(df): return df.y[df.A == 1].mean() - df.y[df.A == 0].mean()
rs = np.random.RandomState(SEED)
boots = [ate(d.iloc[rs.randint(0, len(d), len(d))]) for _ in range(2000)]
eff = dict(rate_without=float(d.y[d.A == 0].mean()), rate_with=float(d.y[d.A == 1].mean()), ate=float(ate(d)),
           lo=float(np.percentile(boots, 5)), hi=float(np.percentile(boots, 95)))
print(f"default without incentive {eff['rate_without']:.1%}, with {eff['rate_with']:.1%}: effect {eff['ate'] * 100:+.1f} pp (90% interval {eff['lo'] * 100:+.1f} to {eff['hi'] * 100:+.1f})")

# 2. cross-fitted T-learner and doubly robust policy values (outcome: default, lower is better)
mu = np.zeros((len(d), 2))
for tr, te in KFold(5, shuffle=True, random_state=SEED).split(X):
    for a in (0, 1):
        m = tr[d.A.values[tr] == a]
        if d.y.values[m].min() == d.y.values[m].max():                         # no defaults in the fold: use the rate
            mu[te, a] = d.y.values[m].mean(); continue
        mod = make_pipeline(StandardScaler(), LogisticRegression(C=0.3, max_iter=2000)).fit(X.values[m], d.y.values[m])
        mu[te, a] = mod.predict_proba(X.values[te])[:, 1]
A, y = d.A.values, d.y.values
prop = np.where(A == 1, p_treat, 1 - p_treat)
def dr(pick):
    """Doubly robust default rate if each borrower got `pick` (0/1)."""
    n = np.arange(len(d))
    return float(np.mean(mu[n, pick] + (A == pick) / prop * (y - mu[n, A])))
gain = mu[:, 0] - mu[:, 1]                                                     # predicted drop in default from the incentive
target = (gain > np.median(gain)).astype(int)                                  # same budget as treating half
pols = {"No one": np.zeros(len(d), int), "Everyone": np.ones(len(d), int), "Random half": None, "Model's top half": target}
vals = {}
for n_, pk in pols.items():
    if pk is None:
        vals[n_] = float(np.mean([dr((rs.rand(len(d)) < .5).astype(int)) for _ in range(200)]))
    else:
        vals[n_] = dr(pk)
diff = []
for _ in range(1000):
    i = rs.randint(0, len(d), len(d)); n = np.arange(len(i))
    sub = lambda pk: np.mean(mu[i][n, pk[i]] + (A[i] == pk[i]) / prop[i] * (y[i] - mu[i][n, A[i]]))
    diff.append(sub(np.ones(len(d), int)) - sub(target))
for n_, v in vals.items(): print(f"policy {n_:16s} default rate {v:.1%}")
# does the predicted gain sort the observed gain? halves of predicted gain
halves = []
for h in (0, 1):
    m = target == h
    halves.append(dict(half="top" if h else "bottom", pred=float(gain[m].mean()),
                       obs=float(y[m & (A == 0)].mean() - y[m & (A == 1)].mean()), n=int(m.sum())))
print("predicted vs observed drop by half:", [(x["half"], round(x["pred"], 3), round(x["obs"], 3)) for x in halves])
out = dict(source="Bryan, Karlan & Zinman, Referrals (AEJ: Micro), doi:10.7910/DVN/PBQE5A", n=len(d), treated=int(A.sum()), defaults=int(y.sum()),
           effect=eff, policies=vals, halves=halves, ci_top_half_vs_everyone=(float(np.percentile(diff, 5)), float(np.percentile(diff, 95))), features=X_COLS)
(HERE / "data" / "external_check.json").write_text(json.dumps(out, indent=1))
print("wrote data/external_check.json")
