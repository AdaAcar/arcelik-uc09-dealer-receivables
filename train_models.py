"""Phase 2 models for use case 09 · Dealer credit & receivables early warning.

1. Supervised: chance that a dealer goes 90+ days overdue (more than 2% of its balance over 90 days
   past due) at any month-end in the next 3 months, scored at each month-end from payment history,
   DSO trend and limit use. Baseline: the phase 1 warning rules.
2. Unsupervised: k-means clusters of dealers by payment behaviour over the last 12 months,
   each turned into a collection strategy.

Reads data/*.csv (from generate_data.py). Writes:
  data/model_features.csv    one row per dealer-month: features, target, split, risk score
  data/dealer_segments.csv   one row per dealer: behaviour features and segment
  data/dealer_month.csv      + risk_90p_3m, model_flag, y_90p_next_3m columns
  model.js                   predictions, segments and evaluation for the dashboard
Seeded, so reruns are identical. Run: .venv/bin/python train_models.py
"""
import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import adjusted_rand_score, average_precision_score, roc_auc_score, silhouette_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

HERE = Path(__file__).parent
DATA = Path(os.environ.get("UC09_DATA", HERE / "data"))   # robustness.py points this at other random draws
QUICK = bool(os.environ.get("UC09_QUICK"))                 # metrics only: no files written
SEED = 9
SHARE90 = 0.02                  # "goes 90+" = more than 2% of the balance over 90 days past due (scale-free, so small dealers count too)
HORIZON = 3                     # months ahead

# ---------- 0-2. load, target and features (a function, so the pilot network gets exactly the same features) ----------
def load(folder):
    dm = pd.read_csv(folder / "dealer_month.csv")
    dm = dm[[c for c in dm.columns if c not in ("risk_90p_3m", "model_flag", "y_90p_next_3m")]]   # rerun-safe
    dealers = pd.read_csv(folder / "dealers.csv")
    inv = pd.read_csv(folder / "invoices.csv", parse_dates=["invoice_date", "due_date"])
    pay = pd.read_csv(folder / "payments.csv", parse_dates=["payment_date"])
    # actions.csv is NOT used: it is the collections log written after the flags fired (known only after the outcome).
    months = sorted(dm.month.unique())
    T = {m: k for k, m in enumerate(months)}
    dm["t"] = dm.month.map(T)
    dm = dm.merge(dealers[["dealer_id", "region", "tier", "payment_terms_days"]], on="dealer_id").sort_values(["dealer_id", "t"]).reset_index(drop=True)
    month_end = {m: pd.Timestamp(m) + pd.offsets.MonthEnd(0) for m in months}

    # target
    dm["is90"] = (dm.od_90p > SHARE90 * dm.outstanding).astype(int)
    g = dm.groupby("dealer_id")
    fut = pd.concat([g.is90.shift(-k) for k in range(1, HORIZON + 1)], axis=1)
    dm["y"] = fut.max(axis=1).where(fut.notna().all(axis=1))            # NaN when the 3 months ahead are not yet known

    # features: everything known at month-end t
    def lag(col, k):
        return g[col].shift(k)
    F = pd.DataFrame(index=dm.index)
    F["limit_use"] = dm.limit_use
    F["limit_use_chg3"] = dm.limit_use - lag("limit_use", 3)
    F["dso_chg3"] = (dm.dso_days - lag("dso_days", 3)).clip(-120, 120)     # DSO jumps when orders are blocked; cap the outliers
    F["share_31_90"] = (dm.od_31_60 + dm.od_61_90) / dm.outstanding.clip(lower=1)
    F["share_61_90"] = dm.od_61_90 / dm.outstanding.clip(lower=1)
    F["had_90p_6m"] = pd.concat([lag("is90", k) for k in range(1, 7)], axis=1).max(axis=1).fillna(0)
    F["sales_chg3"] = dm.sales_3m / lag("sales_3m", 3).clip(lower=1) - 1
    F["orders_blocked_share"] = dm.orders_blocked / (dm.sales_month + dm.orders_blocked).clip(lower=1)
    F["collateral_cover"] = (dm.collateral / dm.outstanding.clip(lower=1)).clip(upper=2)
    # Tier, region and payment terms were tried and dropped: once payment behaviour is known they add nothing
    # and flip sign (CV average precision 0.84 with them vs 0.90 without).

    # payment history from the raw tables: how late each payment came, and how often invoices are paid in parts
    pay = pay.merge(inv[["invoice_id", "due_date", "amount_try"]].rename(columns={"amount_try": "inv_amt"}), on="invoice_id")
    pay["days_after_due"] = (pay.payment_date - pay.due_date).dt.days
    pay["partial"] = (pay.amount_try < pay.inv_amt - 1).astype(int)
    ph = {}
    for did, P in pay.groupby("dealer_id"):
        d0, a0, l0, p0 = P.payment_date.values, P.amount_try.values, P.days_after_due.values, P.partial.values
        for m in months:
            E = month_end[m].to_datetime64()
            w3 = (d0 <= E) & (d0 > E - np.timedelta64(91, "D"))
            w6 = (d0 <= E - np.timedelta64(91, "D")) & (d0 > E - np.timedelta64(182, "D"))
            w12 = (d0 <= E) & (d0 > E - np.timedelta64(182, "D"))
            wavg = lambda w: float(np.average(l0[w], weights=a0[w])) if w.any() else np.nan
            ph[(did, m)] = (wavg(w3), wavg(w6), float(p0[w12].mean()) if w12.any() else np.nan)
    ph = pd.DataFrame([(d, m, *v) for (d, m), v in ph.items()], columns=["dealer_id", "month", "pay_late_3m", "pay_late_prev3m", "partial_share_6m"])
    dm = dm.merge(ph, on=["dealer_id", "month"], how="left")
    F["pay_late_3m"] = dm.pay_late_3m
    F["pay_late_chg"] = dm.pay_late_3m - dm.pay_late_prev3m
    F["partial_share_6m"] = dm.partial_share_6m
    return dm, F, dealers, pay, months, T, month_end

dm, F, dealers, pay, months, T, month_end = load(DATA)
g = dm.groupby("dealer_id")
FEATS = list(F.columns)
LABEL = {
    "limit_use": "Limit use", "limit_use_chg3": "Change in limit use, 3 months", "dso_chg3": "Change in DSO, 3 months",
    "share_31_90": "Balance 31–90 days overdue", "share_61_90": "Balance 61–90 days overdue",
    "had_90p_6m": "Was 90+ in the last 6 months", "sales_chg3": "Change in sales, 3 months", "orders_blocked_share": "Share of orders blocked",
    "collateral_cover": "Collateral ÷ balance", "pay_late_3m": "Days late at payment",
    "pay_late_chg": "Change in days late at payment", "partial_share_6m": "Payments made in parts",
}

# ---------- 3. population and time split (set aside the test months first) ----------
ok = (dm.t >= 3) & (dm.is90 == 0)                 # 3 months of history; dealer not already 90+
TRAIN = (dm.t >= T["2025-02"]) & (dm.t <= T["2025-10"])
EMBARGO = (dm.t >= T["2025-11"]) & (dm.t <= T["2026-01"])   # their 3-month outcome window runs into the test period
TEST = (dm.t >= T["2026-02"]) & (dm.t <= T["2026-07"])      # most recent labelled months; outcomes run to Oct 2026
dm["split"] = np.select([ok & TRAIN, ok & EMBARGO, ok & TEST, ok & dm.y.isna()], ["train", "embargo", "test", "score"], "")
dm.loc[dm.is90 == 1, "split"] = "already_90p"
tr, te = dm.index[dm.split == "train"], dm.index[dm.split == "test"]
med = F.loc[tr].median()                          # imputation values from training rows only
X = F.fillna(med)
print(f"rows  train {len(tr)} ({int(dm.y[tr].sum())} pos)  test {len(te)} ({int(dm.y[te].sum())} pos)  "
      f"embargo {int((dm.split == 'embargo').sum())}  score {int((dm.split == 'score').sum())}")

# ---------- 4. choose the model with time-series CV inside the training months only ----------
cands = {
    "Logistic regression, C=0.3": lambda: make_pipeline(StandardScaler(), LogisticRegression(C=0.3, max_iter=2000)),
    "Logistic regression, C=1": lambda: make_pipeline(StandardScaler(), LogisticRegression(C=1.0, max_iter=2000)),
    "Gradient boosting": lambda: HistGradientBoostingClassifier(max_depth=3, learning_rate=0.05, max_iter=200, min_samples_leaf=30, random_state=SEED),
}
cv = {n: [] for n in cands}
for v in range(T["2025-08"], T["2025-10"] + 1):           # validate on Aug, Sep, Oct 2025
    fit_i = dm.index[(dm.split == "train") & (dm.t <= v - HORIZON)]   # purge: outcomes must end before v
    val_i = dm.index[(dm.split == "train") & (dm.t == v)]
    if dm.y[val_i].sum() == 0 or dm.y[fit_i].sum() == 0: continue
    for n, mk in cands.items():
        m = mk().fit(X.loc[fit_i, FEATS], dm.y[fit_i])
        cv[n].append(average_precision_score(dm.y[val_i], m.predict_proba(X.loc[val_i, FEATS])[:, 1]))
cv = {n: float(np.mean(s)) for n, s in cv.items()}
for n, s in cv.items(): print(f"cv  {n:28s} avg precision {s:.3f}")
best = max(cv, key=cv.get)
# prefer the logistic model when it is within 0.02: its drivers can be read straight off the coefficients
if not best.startswith("Logistic") and cv[best] - max(v for n, v in cv.items() if n.startswith("Logistic")) < 0.02:
    best = max((n for n in cv if n.startswith("Logistic")), key=cv.get)
print("chosen:", best)
model = cands[best]().fit(X.loc[tr, FEATS], dm.y[tr])

# ---------- 4b. calibration, decided on the training months only ----------
# The cost threshold assumes "28%" means 28%. Out-of-fold scores for May–Oct 2025 (each month scored by a model fit on
# months whose outcomes ended before it) show whether the model is over- or under-confident. A Platt rescaling fitted on
# them is kept only if it improves their Brier score in a second purged split, so the test months play no part.
from sklearn.metrics import brier_score_loss
oof = []
for v in range(T["2025-05"], T["2025-10"] + 1):
    fit_i = dm.index[(dm.split == "train") & (dm.t <= v - HORIZON)]; val_i = dm.index[(dm.split == "train") & (dm.t == v)]
    if dm.y[fit_i].sum() == 0: continue
    m = cands[best]().fit(X.loc[fit_i, FEATS], dm.y[fit_i])
    oof.append(pd.DataFrame(dict(t=dm.t[val_i], p=m.predict_proba(X.loc[val_i, FEATS])[:, 1], y=dm.y[val_i])))
oof = pd.concat(oof)
lg = lambda p: np.log(np.clip(p, 1e-4, 1 - 1e-4) / (1 - np.clip(p, 1e-4, 1 - 1e-4)))
a_, b_ = oof[oof.t <= T["2025-07"]], oof[oof.t >= T["2025-08"]]
platt_chk = LogisticRegression(C=1e6).fit(lg(a_.p.values)[:, None], a_.y) if a_.y.nunique() == 2 else None
brier_raw, brier_cal = brier_score_loss(b_.y, b_.p), (brier_score_loss(b_.y, platt_chk.predict_proba(lg(b_.p.values)[:, None])[:, 1]) if platt_chk else np.inf)
CALIBRATE = brier_cal < brier_raw
platt = LogisticRegression(C=1e6).fit(lg(oof.p.values)[:, None], oof.y) if CALIBRATE else None
score = (lambda Xs: platt.predict_proba(lg(model.predict_proba(Xs)[:, 1])[:, None])[:, 1]) if CALIBRATE else (lambda Xs: model.predict_proba(Xs)[:, 1])
print(f"calibration check (train months): Brier raw {brier_raw:.4f}, rescaled {brier_cal:.4f} -> {'rescale' if CALIBRATE else 'keep raw scores'}")

# ---------- 5. threshold from costs (not 0.5) ----------
# Missed case (dealer goes 90+ and we did nothing): the bad debt early action would have prevented.
#   = 25% loss rate on the balance not covered by collateral, for an average dealer that went 90+ in training.
# False alarm (we act on a dealer that would have paid): margin on the orders we hold back.
#   = 20% of 3 months' sales held back × 18% gross margin, for an average dealer in training.
# A true alarm costs no lost sales: a dealer that goes 90+ gets its orders blocked anyway.
LOSS_RATE, HOLD_SHARE, MARGIN = 0.25, 0.20, 0.18
pos_tr = tr[dm.y[tr] == 1]
C_MISS = round(LOSS_RATE * dm.unsecured[pos_tr].mean(), -4)
C_FALSE = round(HOLD_SHARE * MARGIN * dm.sales_3m[tr].mean(), -4)
THR = C_FALSE / (C_FALSE + C_MISS)
print(f"cost of a miss ₺{C_MISS:,.0f}  cost of a false alarm ₺{C_FALSE:,.0f}  threshold {THR:.3f}")

# ---------- 6. baseline: the phase 1 rules ----------
dm["n_flags"] = dm.flag_overdue_rising_3m + dm.flag_limit_use_90 + dm.flag_90p_share_10
dm["p_raw"] = model.predict_proba(X[FEATS])[:, 1]
dm["p"] = score(X[FEATS])

def cost(y, act):
    fn, fp = int(((y == 1) & ~act).sum()), int(((y == 0) & act).sum())
    return dict(cost=fn * C_MISS + fp * C_FALSE, tp=int(((y == 1) & act).sum()), fp=fp, fn=fn, tn=int(((y == 0) & ~act).sum()), flagged=int(act.sum()))

# ---------- 7. the test months (never used to fit or tune; robustness.py's fresh draws are the clean check) ----------
yt, pt, nt = dm.y[te].astype(int), dm.p[te], dm.n_flags[te]
res = {
    "No action": cost(yt, np.zeros(len(te), bool)),
    "Rule: Act (2+ flags)": cost(yt, (nt >= 2).values),
    "Rule: any flag": cost(yt, (nt >= 1).values),
    "Model": cost(yt, (pt >= THR).values),
}
auc = dict(model=roc_auc_score(yt, pt), rule=roc_auc_score(yt, nt))
ap = dict(model=average_precision_score(yt, pt), rule=average_precision_score(yt, nt), base=float(yt.mean()))
print(f"test  ROC AUC model {auc['model']:.3f} vs rule {auc['rule']:.3f} · avg precision model {ap['model']:.3f} vs rule {ap['rule']:.3f} (base rate {ap['base']:.3f})")
for n, r in res.items(): print(f"test  {n:22s} cost ₺{r['cost'] / 1e6:6.1f}M  caught {r['tp']:3d}/{int(yt.sum())}  false alarms {r['fp']:3d}  flagged {r['flagged']}")
# dealer level: of dealers that went 90+ in the test window, how many were flagged at least once before their first 90+ month
first90 = dm[(dm.t >= T["2026-03"]) & (dm.is90 == 1)].groupby("dealer_id").t.min()
fresh = [d for d, t0 in first90.items() if not dm[(dm.dealer_id == d) & (dm.t == t0 - 1)].is90.any()]
def early(d, col_fn):
    t0 = first90[d]
    rows = dm[(dm.dealer_id == d) & (dm.t >= t0 - HORIZON) & (dm.t < t0) & (dm.split == "test")]
    return bool(col_fn(rows).any()) if len(rows) else None
dlv = {n: [early(d, f) for d in fresh] for n, f in
       [("model", lambda r: r.p >= THR), ("act", lambda r: r.n_flags >= 2), ("any", lambda r: r.n_flags >= 1)]}
print("dealers newly 90+ in Mar-Jul 2026 warned ahead:", {n: f"{sum(1 for x in v if x)}/{sum(1 for x in v if x is not None)}" for n, v in dlv.items()})

# calibration in the test months
bins = [0, .05, .1, .2, .4, 1.01]
cal = [dict(lo=lo, hi=min(hi, 1), n=int(((pt >= lo) & (pt < hi)).sum()), pred=float(pt[(pt >= lo) & (pt < hi)].mean()) if ((pt >= lo) & (pt < hi)).any() else None,
            obs=float(yt[(pt >= lo) & (pt < hi)].mean()) if ((pt >= lo) & (pt < hi)).any() else None) for lo, hi in zip(bins, bins[1:])]

ptr = dm.p_raw[te]
cal_raw = [dict(lo=lo, hi=min(hi, 1), n=int(((ptr >= lo) & (ptr < hi)).sum()), pred=float(ptr[(ptr >= lo) & (ptr < hi)].mean()) if ((ptr >= lo) & (ptr < hi)).any() else None,
                obs=float(yt[(ptr >= lo) & (ptr < hi)].mean()) if ((ptr >= lo) & (ptr < hi)).any() else None) for lo, hi in zip(bins, bins[1:])]

# each dealer's own costs: a miss loses 25% of *its* uncovered balance, a false alarm costs margin on *its* orders,
# so the threshold is per dealer. All approaches are scored with these per-dealer costs.
cmiss_i, cfa_i = LOSS_RATE * dm.unsecured[te].values, HOLD_SHARE * MARGIN * dm.sales_3m[te].values
thr_i = cfa_i / np.maximum(cfa_i + cmiss_i, 1)
def cost_i(act): return float((((yt.values == 1) & ~act) * cmiss_i + ((yt.values == 0) & act) * cfa_i).sum())
per_dealer = {"No action": cost_i(np.zeros(len(te), bool)), "Rule: Act (2+ flags)": cost_i((nt >= 2).values), "Rule: any flag": cost_i((nt >= 1).values),
              "Model, one threshold": cost_i((pt >= THR).values), "Model, threshold per dealer": cost_i((pt.values >= thr_i))}
for n, v in per_dealer.items(): print(f"per-dealer costs  {n:28s} ₺{v / 1e6:6.1f}M")

# sensitivity: does the model still beat the rules if the cost assumptions are halved or doubled?
sens = []
for lr_ in (LOSS_RATE / 2, LOSS_RATE, LOSS_RATE * 2):
    for hs_ in (HOLD_SHARE / 2, HOLD_SHARE, HOLD_SHARE * 2):
        cm, cf = lr_ * dm.unsecured[pos_tr].mean(), hs_ * MARGIN * dm.sales_3m[tr].mean(); th = cf / (cf + cm)
        c = lambda act: (((yt == 1) & ~act).sum() * cm + ((yt == 0) & act).sum() * cf)
        best_rule = min(c((nt >= 2).values), c((nt >= 1).values), c(np.zeros(len(te), bool)))
        sens.append(dict(loss=lr_, hold=hs_, thr=float(th), model=float(c((pt >= th).values)), rule=float(best_rule)))
print("sensitivity (loss rate, hold share): model ÷ best simple approach " + "  ".join(f"({x['loss']:.3g},{x['hold']:.2g}) {x['model'] / x['rule']:.2f}" for x in sens))

# ---------- 8. drivers ----------
# Importance = how much average precision drops on the training months when the feature is shuffled.
# Direction = the feature's median for rows that went 90+ against rows that did not (training months),
# shown instead of raw coefficients, which can flip sign between correlated features.
pi = permutation_importance(model, X.loc[tr, FEATS], dm.y[tr], scoring="average_precision", n_repeats=30, random_state=SEED)
coef = model[-1].coef_[0] if best.startswith("Logistic") else np.zeros(len(FEATS))
ytr = dm.y[tr]
drivers = sorted([dict(f=f, label=LABEL[f], imp=float(pi.importances_mean[j]), coef=float(coef[j]),
                       went=float(X.loc[tr][ytr == 1][f].median()), stayed=float(X.loc[tr][ytr == 0][f].median()))
                  for j, f in enumerate(FEATS)], key=lambda d: -d["imp"])
print("drivers:", ", ".join(f"{d['f']} {d['imp']:.3f} ({d['stayed']:.2f}→{d['went']:.2f}, coef {d['coef']:+.2f})" for d in drivers))
# per-row reasons: features pushing this dealer's score up, where the push agrees with the overall direction
agree = np.array([np.sign(coef[j]) == np.sign(next(d for d in drivers if d["f"] == f)["went"] - next(d for d in drivers if d["f"] == f)["stayed"]) for j, f in enumerate(FEATS)])
if best.startswith("Logistic"):
    sc = model[0]
    contrib = (X[FEATS].values - sc.mean_) / sc.scale_ * coef * agree
else:
    contrib = None

# ---------- 9. segments: k-means on 12-month payment behaviour ----------
END, START = month_end[months[-1]], month_end[months[-12]] - pd.offsets.MonthEnd(1)
W = pay[(pay.payment_date > START) & (pay.payment_date <= END)].copy()
W["q"] = ((W.payment_date.dt.year - START.year) * 12 + W.payment_date.dt.month - START.month - 1) // 3   # quarter 0..3
seg = pd.DataFrame(index=dealers.dealer_id)
seg["days_late"] = W.groupby("dealer_id").apply(lambda P: np.average(P.days_after_due, weights=P.amount_try), include_groups=False)
qlate = W.groupby(["dealer_id", "q"]).apply(lambda P: np.average(P.days_after_due, weights=P.amount_try), include_groups=False).unstack()
seg["late_trend"] = (qlate[3] - qlate[0]).clip(-60, 60)   # last quarter minus first quarter of the 12 months, capped
seg["late_spread"] = W.groupby("dealer_id").days_after_due.std()
seg["partial_share"] = W.groupby("dealer_id").partial.mean()
last12 = dm[dm.t > dm.t.max() - 12]
seg["share_90p"] = last12.groupby("dealer_id").apply(lambda r: r.od_90p.sum() / max(r.outstanding.sum(), 1), include_groups=False)
seg["limit_use"] = last12.groupby("dealer_id").limit_use.mean()
seg = seg.fillna(seg.median())
SEGF = list(seg.columns)
Zs = StandardScaler().fit_transform(seg[SEGF])
elbow, sil = [], []
for k in range(2, 9):
    km = KMeans(n_clusters=k, n_init=30, random_state=SEED).fit(Zs)
    elbow.append(dict(k=k, inertia=float(km.inertia_))); sil.append(dict(k=k, score=float(silhouette_score(Zs, km.labels_))))
    print(f"k={k}  inertia {km.inertia_:7.1f}  silhouette {sil[-1]['score']:.3f}")
K = 4   # elbow bends at 3-4; silhouette has a local peak at 4 (6-7 score higher but split off tiny groups); 4 strategies a credit team can run
km = KMeans(n_clusters=K, n_init=30, random_state=SEED).fit(Zs)
seg["cluster"] = km.labels_
cent = seg.groupby("cluster")[SEGF].mean()

# name each cluster from its centre, so names survive a rerun with different cluster numbers
names = {}
left = list(cent.index)
def take(c, nm): names[c] = nm; left.remove(c)
take(cent.loc[left].share_90p.idxmax(), "Chronic arrears")
take(cent.loc[left].late_trend.idxmax(), "Slipping")
take(cent.loc[left].days_late.idxmin(), "Pays on time")
take(left[0], "Steady late payers")
ACTION = {
    "Pays on time": "Keep terms and automated reminders; offer a limit increase at the next review.",
    "Steady late payers": "Move every invoice to DBS and call 5 days before each due date.",
    "Slipping": "Call this week, freeze the limit and ask for a guarantee top-up.",
    "Chronic arrears": "Cash in advance on new orders, agree a payment plan, start legal review.",
}
ORDER = ["Pays on time", "Steady late payers", "Slipping", "Chronic arrears"]
seg["segment"] = seg.cluster.map(names)
truth = pd.read_csv(DATA / "truth_profiles.csv").set_index("dealer_id").reindex(seg.index)
ari = adjusted_rand_score(truth.profile, seg.segment)
print(f"segments vs built-in profiles: adjusted Rand {ari:.2f}")
print(pd.crosstab(seg.segment, truth.profile))

lastm = dm[dm.t == dm.t.max()].set_index("dealer_id")
sales12 = last12.groupby("dealer_id").sales_month.sum()
SEGS = []
for nm in ORDER:
    ids = seg.index[seg.segment == nm]
    c = cent.loc[seg.cluster[ids[0]]]
    SEGS.append(dict(name=nm, n=len(ids), balance=float(lastm.outstanding[ids].sum()), overdue=float(lastm.overdue[ids].sum()),
                     sales12=float(sales12[ids].sum()), unsecured=float(lastm.unsecured[ids].sum()), action=ACTION[nm],
                     centre={f: float(c[f]) for f in SEGF}, risk=float(dm[(dm.t == dm.t.max()) & dm.dealer_id.isin(ids)].p.where(lambda s: dm.is90 == 0).mean())))
    print(f"{nm:20s} n={len(ids):3d}  balance ₺{SEGS[-1]['balance'] / 1e6:6.0f}M  days late {c.days_late:5.1f}  trend {c.late_trend:+5.1f}  90+ {c.share_90p:.1%}")

# ---------- 9b. action model: which collection action works for which dealer ----------
# Data: a randomised collections pilot on a separate network of 280 dealers (data/pilot/, built by
# `generate_data.py --pilot` with the same dealer behaviour). At each month-end from Feb 2025, pilot dealers with debt
# more than 30 days overdue were randomly given no action (40%), a reminder call, a limit freeze + guarantee request,
# or a payment plan (20% each). Because the draw is random with known chances, comparing actions is fair.
# Outcome: 90+ at the month-end 3 months later (more than 2% of the balance over 90 days past due), so a dealer already
# 90+ can also be cured. Learner: one logistic regression per action (T-learner) or one pooled model with action
# interactions (S-learner), picked on the training months. Policy: per dealer, the action with the lowest expected
# cost = chance of 90+ × bad debt if 90+ + cost of the action. The model is then applied to the 140 dealers.
ARMS = ["none", "call", "freeze", "plan"]
ARM_LABEL = {"none": "No action", "call": "Reminder call", "freeze": "Limit freeze + guarantee", "plan": "Payment plan"}
AF = ["s90", "share_61_90", "share_31_90", "pay_late_chg", "limit_use", "collateral_cover"]   # compact: ~250 cases per action in training
LABEL["s90"] = "Balance 90+ days overdue"
pdm, PF, pdealers, _, _, PT, _ = load(DATA / "pilot")
pil = pd.read_csv(DATA / "pilot" / "pilot_actions.csv")
ARM_P = pil.groupby("action").chance.first().to_dict()

def action_frame(frame, feats):
    frame = frame.copy()
    frame["y_q"] = frame.groupby("dealer_id").is90.shift(-HORIZON)        # 90+ at the month-end 3 months later
    feats = feats.copy(); feats["s90"] = frame.od_90p / frame.outstanding.clip(lower=1)
    return frame, feats
pdm, PF = action_frame(pdm, PF)
_, MF = action_frame(dm, F)
U = pdm.reset_index().merge(pil, on=["dealer_id", "month"]).set_index("index")
U = U[U.y_q.notna()]
U_tr, U_te = U[(U.t >= PT["2025-02"]) & (U.t <= PT["2025-10"])], U[(U.t >= PT["2026-02"]) & (U.t <= PT["2026-07"])]
amed = PF.loc[U_tr.index, AF].median()
XP, XM = PF[AF].fillna(amed), MF[AF].fillna(amed)
print(f"pilot decisions with an outcome: {len(U)} (train {len(U_tr)}, test {len(U_te)}); " + ", ".join(f"{a} {int((U.action == a).sum())}" for a in ARMS))

LOSS_Q, CALL_COST, HOLD_FREEZE, PLAN_RATE = 0.25, 10_000, 0.20, 0.02
def bad_debt(fr, idx): return LOSS_Q * fr.unsecured[idx].values                      # lost if the dealer is 90+ at quarter end
def act_cost(fr, idx):                                                                  # cost of each action, per dealer
    return np.column_stack([np.zeros(len(idx)), np.full(len(idx), CALL_COST),
                            HOLD_FREEZE * MARGIN * fr.sales_3m[idx].values,             # 20% of 3 months' orders held back × margin
                            PLAN_RATE * fr.overdue[idx].values + CALL_COST])            # payment plan: 2% financing cost on overdue + set-up

def fit_t(units, C=0.3):
    M = {a: make_pipeline(StandardScaler(), LogisticRegression(C=C, max_iter=3000)).fit(XP.loc[units.index[units.action == a]], units.y_q[units.action == a]) for a in ARMS}
    return lambda Xs: np.column_stack([M[a].predict_proba(Xs)[:, 1] for a in ARMS])
def fit_s(units, C=0.3):
    inter = ["s90", "share_61_90", "pay_late_chg", "limit_use"]
    Z = lambda Xs, act: np.column_stack([Xs.values] + [(act == a)[:, None] * np.c_[np.ones(len(Xs)), Xs[inter].values] for a in ARMS[1:]])
    sc = StandardScaler().fit(Z(XP.loc[units.index], units.action.values))
    m = LogisticRegression(C=C, max_iter=3000).fit(sc.transform(Z(XP.loc[units.index], units.action.values)), units.y_q)
    return lambda Xs: np.column_stack([m.predict_proba(sc.transform(Z(Xs, np.array([a] * len(Xs)))))[:, 1] for a in ARMS])
def choose(fr, idx, P): return np.argmin(P * bad_debt(fr, idx)[:, None] + act_cost(fr, idx), axis=1)

def dr_cost(units, pick, P):
    """Doubly robust estimate of the average cost per decision if every dealer got `pick`.
    P: each action's predicted chance of 90+ for these units, from a model fit on other months. The known pilot
    chances keep the estimate unbiased even if P is wrong; P only reduces the noise."""
    idx, A, n = units.index, units.action.map(ARMS.index).values, np.arange(len(units))
    exp_cost = P * bad_debt(pdm, idx)[:, None] + act_cost(pdm, idx)
    real = units.y_q.values * bad_debt(pdm, idx) + act_cost(pdm, idx)[n, A]
    return float(np.mean(exp_cost[n, pick] + (A == pick) / units.action.map(ARM_P).values * (real - exp_cost[n, A])))

# learner choice on the training months only: 2-fold split by dealer (each half fits on the other), each learner's
# policy scored with the other learner's outcome model so neither marks its own homework
half = U_tr.dealer_id.map(lambda d: int(d[1:]) % 2).values
cvA = {"T-learner (one model per action)": [], "S-learner (one model with action interactions)": []}
for f_ in (0, 1):
    fit_u, val_u = U_tr[half != f_], U_tr[half == f_]
    Pt, Ps = fit_t(fit_u)(XP.loc[val_u.index]), fit_s(fit_u)(XP.loc[val_u.index])
    cvA["T-learner (one model per action)"].append(dr_cost(val_u, choose(pdm, val_u.index, Pt), Ps))
    cvA["S-learner (one model with action interactions)"].append(dr_cost(val_u, choose(pdm, val_u.index, Ps), Pt))
cvA = {n: float(np.mean(v)) for n, v in cvA.items()}
for n, v in cvA.items(): print(f"action cv  {n:48s} cost per decision ₺{v / 1e3:,.0f}k")
learner = min(cvA, key=cvA.get)
pa_fn = (fit_t if learner.startswith("T") else fit_s)(U_tr)
print("action learner:", learner)

# the test months (never used to fit or tune)
seg_like = {"none": 0, "call": 1, "freeze": 2, "plan": 3}
te_i = U_te.index
P_te = pa_fn(XP.loc[te_i])
# fixed rule from the phase 2 segments, applied by each pilot dealer's lateness profile: 90+ now → plan, rising lateness → freeze, late → call
rule = np.where(XP.loc[te_i, "s90"].values > SHARE90, 3,
                np.where(XP.loc[te_i, "pay_late_chg"].values > 10, 2, np.where(XP.loc[te_i, "share_31_90"].values > 0.05, 1, 0)))
pols = {"No action": np.zeros(len(te_i), int), "Call everyone": np.ones(len(te_i), int), "Freeze everyone": np.full(len(te_i), 2),
        "Plan for everyone": np.full(len(te_i), 3), "Segment-style rule": rule, "Model": choose(pdm, te_i, P_te)}
polcost = {n: dr_cost(U_te, v, P_te) for n, v in pols.items()}
for n, v in polcost.items(): print(f"action test  {n:18s} cost per decision ₺{v / 1e3:,.0f}k")
best_base = min((n for n in pols if n != "Model"), key=polcost.get)
mix = {ARMS[j]: float((pols["Model"] == j).mean()) for j in range(4)}
print("model's action mix on test:", {k: round(v, 2) for k, v in mix.items()})
rs = np.random.RandomState(SEED); dl = U_te.dealer_id.unique(); diffs = []
pos_of = {d: np.where(U_te.dealer_id.values == d)[0] for d in dl}
for _ in range(500):                                                                   # bootstrap over dealers
    rows = np.concatenate([pos_of[d] for d in rs.choice(dl, len(dl))]); sub = U_te.iloc[rows]
    diffs.append(dr_cost(sub, pols[best_base][rows], P_te[rows]) - dr_cost(sub, pols["Model"][rows], P_te[rows]))
ci = (float(np.percentile(diffs, 5)), float(np.percentile(diffs, 95)))
print(f"model saves ₺{(polcost[best_base] - polcost['Model']) / 1e3:,.0f}k per decision vs {best_base} (90% interval ₺{ci[0] / 1e3:,.0f}k to ₺{ci[1] / 1e3:,.0f}k)")

# does predicted uplift sort the observed effect? test months, per action against no action, in thirds of predicted uplift
upl = []
for j, a in enumerate(ARMS[1:], 1):
    u = P_te[:, 0] - P_te[:, j]; grp = np.digitize(u, np.quantile(u, [1 / 3, 2 / 3]))
    for gi in range(3):
        m_ = grp == gi; ya = U_te.y_q.values[m_ & (U_te.action.values == a)]; y0 = U_te.y_q.values[m_ & (U_te.action.values == "none")]
        upl.append(dict(arm=a, third=gi, pred=float(u[m_].mean()), obs=float(y0.mean() - ya.mean()) if len(ya) and len(y0) else None, n=int(len(ya) + len(y0))))
print("uplift by third (predicted, observed):", [(d["arm"], d["third"], round(d["pred"], 3), None if d["obs"] is None else round(d["obs"], 3)) for d in upl])

# measured effect in the pilot by the dealer's state at the decision (all pilot months with an outcome)
xs = XP.loc[U.index]
state = np.where(xs.s90 > SHARE90, "Already 90+", np.where(xs.share_61_90 > SHARE90, "61–90 days overdue", "Earlier stage"))
eff_state = [dict(name=nm, rates=[float(U.y_q[(state == nm) & (U.action == a)].mean()) for a in ARMS], n=[int(((state == nm) & (U.action == a)).sum()) for a in ARMS])
             for nm in ["Earlier stage", "61–90 days overdue", "Already 90+"]]
for e in eff_state: print(f"pilot {e['name']:20s} 90+ in 3 months: " + "  ".join(f"{a} {r:.2f} (n={n})" for a, r, n in zip(ARMS, e["rates"], e["n"])))
ptruth = pd.read_csv(DATA / "pilot" / "truth_profiles.csv").set_index("dealer_id").profile
print("test picks by hidden profile:\n", pd.crosstab(U_te.dealer_id.map(ptruth).values, [ARMS[k] for k in pols["Model"]]))

# recommendations for the 140 dealers: every dealer-month with debt more than 30 days overdue (the pilot's rule)
elig = (dm.od_31_60 + dm.od_61_90 + dm.od_90p >= 1000) & (dm.t >= 3)
ei = dm.index[elig]
P_all = pa_fn(XM.loc[ei]); C_all = P_all * bad_debt(dm, ei)[:, None] + act_cost(dm, ei); pick_all = C_all.argmin(axis=1)
rec = [[None] * len(months) for _ in range(len(dealers))]
didx_ = {d: i for i, d in enumerate(dealers.dealer_id)}
for k, ix in enumerate(ei):
    rec[didx_[dm.dealer_id[ix]]][int(dm.t[ix])] = [int(pick_all[k])] + [round(float(x), 3) for x in P_all[k]] + [round(float(C_all[k, 0] - C_all[k, pick_all[k]]), -3)]
lastm_ = (dm.t[ei] == dm.t.max()).values
print("Oct 2026 recommendations, 140 dealers:", {ARMS[j]: int((pick_all[lastm_] == j).sum()) for j in range(4)},
      "by segment:\n", pd.crosstab(dm.dealer_id[ei][lastm_].map(seg.segment).values, [ARMS[k] for k in pick_all[lastm_]]))
ACT = dict(arms=ARMS, labels=[ARM_LABEL[a] for a in ARMS], p=[ARM_P[a] for a in ARMS], learner=learner, cv=cvA, feats=[LABEL[f] for f in AF],
           costs=dict(loss=LOSS_Q, call=CALL_COST, hold=HOLD_FREEZE, margin=MARGIN, plan=PLAN_RATE),
           nDealers=int(len(pdealers)), nTrain=len(U_tr), nTest=len(U_te), nAll=len(U), counts=[int((U.action == a).sum()) for a in ARMS],
           policies=[dict(name=n, cost=v) for n, v in polcost.items()], best=best_base, ci=ci, mix=mix, uplift=upl, byState=eff_state, rec=rec)

# action-model sensitivity: plan cost and loss rate halved / doubled, same fitted models, policy re-chosen
asens = []
_LQ, _PR = LOSS_Q, PLAN_RATE
for LOSS_Q in (_LQ / 2, _LQ, _LQ * 2):
    for PLAN_RATE in (_PR / 2, _PR, _PR * 2.5):
        pc = {n: dr_cost(U_te, v, P_te) for n, v in {"No action": pols["No action"], "Plan for everyone": pols["Plan for everyone"],
                                                     "Model": choose(pdm, te_i, P_te)}.items()}
        asens.append(dict(loss=LOSS_Q, plan=PLAN_RATE, **pc))
LOSS_Q, PLAN_RATE = _LQ, _PR
print("action sensitivity (loss, plan cost): model ÷ plan for everyone " + "  ".join(f"({x['loss']:.3g},{x['plan']:.3g}) {x['Model'] / x['Plan for everyone']:.2f}" for x in asens))
ACT.update(sens=asens)
EXT = json.loads((DATA / "external_check.json").read_text()) if (DATA / "external_check.json").exists() else None
ROB = json.loads((DATA / "robustness.json").read_text())["summary"] if (DATA / "robustness.json").exists() else None

if QUICK:                                     # robustness.py: one line of metrics per random draw, nothing written
    seg_sil = {x["k"]: x["score"] for x in sil}
    print("METRICS " + json.dumps(dict(
        test_pos=int(yt.sum()), auc_model=auc["model"], auc_rule=auc["rule"], cost_model=res["Model"]["cost"], cost_act=res["Rule: Act (2+ flags)"]["cost"],
        cost_any=res["Rule: any flag"]["cost"], cost_none=res["No action"]["cost"], caught=res["Model"]["tp"], caught_act=res["Rule: Act (2+ flags)"]["tp"],
        pd_model=per_dealer["Model, threshold per dealer"], pd_flat=per_dealer["Model, one threshold"], pd_act=per_dealer["Rule: Act (2+ flags)"],
        calibrated=bool(CALIBRATE), ari=float(ari), sil_best_k=int(max(seg_sil, key=seg_sil.get)), sil4=seg_sil[4],
        act_model=polcost["Model"], act_plan=polcost["Plan for everyone"], act_none=polcost["No action"], act_rule=polcost["Segment-style rule"])))
    sys.exit()

# ---------- 10. write outputs ----------
dm["risk_90p_3m"] = np.where(dm.split.isin(["train", "embargo", "test", "score"]), dm.p.round(4), np.nan)
dm["model_flag"] = np.where(dm.risk_90p_3m.notna(), (dm.p >= THR).astype(int), np.nan)
dm["y_90p_next_3m"] = np.where(dm.is90 == 0, dm.y, np.nan)
base_cols = [c for c in pd.read_csv(DATA / "dealer_month.csv", nrows=0).columns if c not in ("risk_90p_3m", "model_flag", "y_90p_next_3m")]
for c in ("y_90p_next_3m", "model_flag"): dm[c] = dm[c].astype("Int64")
dm.sort_values(["dealer_id", "t"])[base_cols + ["y_90p_next_3m", "risk_90p_3m", "model_flag"]].to_csv(DATA / "dealer_month.csv", index=False)
out = pd.concat([dm[["dealer_id", "month", "split"]], F.round(4), dm[["n_flags", "y_90p_next_3m", "risk_90p_3m", "model_flag"]]], axis=1)
out["y_90p_next_3m"] = out.y_90p_next_3m.where(dm.split != "already_90p")
out[dm.split != ""].to_csv(DATA / "model_features.csv", index=False)
seg.reset_index()[["dealer_id", "segment"] + SEGF].round(3).to_csv(DATA / "dealer_segments.csv", index=False)

# per dealer-month: score (null = no score), and the 3 features pushing the score up most
didx = {d: i for i, d in enumerate(dealers.dealer_id)}
nD, nM = len(dealers), len(months)
risk = [[None] * nM for _ in range(nD)]
why = [[None] * nM for _ in range(nD)]
for r in dm.itertuples():
    i = didx[r.dealer_id]
    if r.split == "already_90p": risk[i][r.t] = -1
    elif r.split: risk[i][r.t] = round(float(r.p), 4)
    if r.split and r.split != "already_90p" and contrib is not None:
        cc = contrib[r.Index]
        why[i][r.t] = [[int(j), round(float(X.at[r.Index, FEATS[j]]), 3)] for j in np.argsort(-cc)[:3] if cc[j] > 0.15]
test_rows = None   # filled after the error analysis below
# where it goes wrong: confident false alarms and the misses with the lowest scores
def row_info(r):
    return dict(i=didx[r.dealer_id], t=int(r.t), p=round(float(r.p), 3), n_flags=int(r.n_flags), seg=seg.segment[r.dealer_id], why=why[didx[r.dealer_id]][r.t])
T_ = dm.loc[te]
misses = T_[(T_.y == 1) & (T_.p < THR)].sort_values("p")
falses = T_[(T_.y == 0) & (T_.p >= THR)].sort_values("p", ascending=False)
# what the errors have in common: misses by how far ahead the 90+ month was; false alarms by whether some 90+ debt did appear
s90 = (dm.od_90p / dm.outstanding.clip(lower=1))
ahead = pd.concat([g.is90.shift(-k).rename(k) for k in range(1, HORIZON + 1)], axis=1)
miss_ahead = {k: int(sum(1 for r in misses.index if next(j for j in range(1, HORIZON + 1) if ahead.at[r, j] == 1) == k)) for k in range(1, HORIZON + 1)}
s90max = pd.concat([s90.groupby(dm.dealer_id).shift(-k) for k in range(1, HORIZON + 1)], axis=1).max(axis=1)
fp_near = int((s90max[falses.index] > 0).sum())
fp_lim = int((dm.limit_use[falses.index] > 0.9).sum())
print(f"misses by months ahead {miss_ahead}; false alarms with some 90+ debt that stayed under 2%: {fp_near}/{len(falses)}; with limit use over 90%: {fp_lim}")
first_k = lambda r: next((j for j in range(1, HORIZON + 1) if ahead.at[r, j] == 1), 0)
# per test row: dealer, month, score, outcome, phase 1 flags, some 90+ debt appeared (0/1), limit use over 90% (0/1), months until 90+
test_rows = [[didx[r.dealer_id], int(r.t), round(float(r.p), 4), int(r.y), int(r.n_flags), int(s90max[r.Index] > 0), int(r.limit_use > 0.9), first_k(r.Index)]
             for r in dm.loc[te].itertuples()]
by_seg = []
for nm in ORDER:
    s = T_[T_.dealer_id.map(seg.segment) == nm]
    by_seg.append(dict(name=nm, n=len(s), pos=int(s.y.sum()), fn=int(((s.y == 1) & (s.p < THR)).sum()), fp=int(((s.y == 0) & (s.p >= THR)).sum())))
bundle = dict(
    target=f"more than {SHARE90:.0%} of the balance over 90 days past due at any month-end in the next {HORIZON} months",
    chosen=best, cv=cv, features=[dict(f=f, label=LABEL[f]) for f in FEATS],
    split=dict(train=["2025-02", "2025-10"], embargo=["2025-11", "2026-01"], test=["2026-02", "2026-07"], score=["2026-08", "2026-10"],
               nTrain=len(tr), nTest=len(te), posTrain=int(dm.y[tr].sum()), posTest=int(yt.sum())),
    cost=dict(miss=C_MISS, false=C_FALSE, thr=THR, lossRate=LOSS_RATE, hold=HOLD_SHARE, margin=MARGIN),
    test=test_rows, results=res, auc=auc, ap=ap, calibration=cal, calibrationRaw=cal_raw, calibrated=bool(CALIBRATE),
    brier=dict(raw=float(brier_raw), cal=float(brier_cal)), perDealer=per_dealer, sens=sens, external=EXT, robust=ROB,
    dealerLevel={n: [sum(1 for x in v if x), sum(1 for x in v if x is not None)] for n, v in dlv.items()},
    drivers=drivers, risk=risk, why=why,
    misses=[row_info(r) for r in misses.head(8).itertuples()], falses=[row_info(r) for r in falses.head(8).itertuples()],
    nMiss=len(misses), nFalse=len(falses), bySeg=by_seg, missAhead=miss_ahead, fpNear=fp_near, fpLimit=fp_lim,
    act=ACT,
    seg=dict(k=K, features=SEGF, elbow=elbow, sil=sil, ari=ari, segs=SEGS, of=[seg.segment[d] for d in dealers.dealer_id],
             pts=[[round(float(seg.days_late[d]), 1), round(float(seg.late_trend[d]), 1)] for d in dealers.dealer_id],
             mine=[{f: round(float(seg.at[d, f]), 3) for f in SEGF} for d in dealers.dealer_id]),
)
(HERE / "model.js").write_text("window.MODEL=" + json.dumps(bundle, ensure_ascii=False, separators=(",", ":")) + ";", encoding="utf-8")
# phase 3: the fitted risk model as plain numbers, so the chat agent (agent/tools.js) can run it for what-if cases
if best.startswith("Logistic"):
    r5 = lambda v: [round(float(x), 6) for x in v]
    last = dm.index[dm.t == dm.t.max()]
    (HERE / "agent").mkdir(exist_ok=True)
    (HERE / "agent" / "risk_model.json").write_text(json.dumps(dict(
        month=months[-1], features=FEATS, mean=[float(v) for v in model[0].mean_], scale=[float(v) for v in model[0].scale_],
        coef=[float(v) for v in model[-1].coef_[0]], intercept=float(model[-1].intercept_[0]),
        platt=[float(platt.coef_[0][0]), float(platt.intercept_[0])] if CALIBRATE else None,
        x={dm.dealer_id[i]: r5(X.loc[i, FEATS]) for i in last}), separators=(",", ":")), encoding="utf-8")
print("wrote model.js, data/model_features.csv, data/dealer_segments.csv, dealer_month.csv (+3 columns)")

# ---------- 11. fill the one-page notes from this run, so their numbers cannot drift ----------
import re
M_ = lambda v: f"₺{v / 1e9:.2f}bn" if abs(v) >= 1e9 else f"₺{v / 1e6:.1f}M" if abs(v) >= 1e6 else f"₺{v / 1e3:,.0f}k"
P_ = lambda v, dp=0: f"{v * 100:.{dp}f}%"
r_, R0 = res, ROB or {}
ct = pd.crosstab(seg.segment, truth.profile)
top_band, raw_band = cal[-1], cal_raw[-1]
dl = bundle["dealerLevel"]
ext = EXT or {}
by = {e["name"]: e for e in eff_state}
plan_top = next(u for u in upl if u["arm"] == "plan" and u["third"] == 2)
SHARES = ("limit_use", "collateral_cover", "share_31_90", "share_61_90", "partial_share_6m", "orders_blocked_share", "sales_chg3")
def drv(d):   # median for dealer-months that stayed fine → that went 90+
    return f"{d['stayed'] * 100:.0f}% → {d['went'] * 100:.0f}%" if d["f"] in SHARES else f"{round(d['stayed']) or 0:+d} → {round(d['went']) or 0:+d} days".replace("+0 ", "0 ")
N = dict(
    n_train=f"{len(tr):,}", pos_train=int(dm.y[tr].sum()), n_test=f"{len(te):,}", pos_test=int(yt.sum()),
    cv_lr=f"{max(v for n, v in cv.items() if n.startswith('Logistic')):.2f}", cv_gb=f"{cv['Gradient boosting']:.2f}", chosen=best,
    miss=M_(C_MISS), fa=M_(C_FALSE), thr=P_(THR),
    calib=(f"Scores are Platt-rescaled, chosen on the training months only because it cut their error (Brier {brier_raw:.4f} to {brier_cal:.4f})."
           if CALIBRATE else "Scores are not rescaled: rescaling did not help on the training months."),
    **{f"{k}_{f}": v for k, key in [("none", "No action"), ("act", "Rule: Act (2+ flags)"), ("any", "Rule: any flag"), ("model", "Model")]
       for f, v in [("tp", r_[key]["tp"]), ("fp", r_[key]["fp"]), ("cost", M_(r_[key]["cost"]))]},
    auc_model=f"{auc['model']:.2f}", auc_rule=f"{auc['rule']:.2f}",
    warn_model=f"{dl['model'][0]} of {dl['model'][1]}", warn_act=f"{dl['act'][0]} of {dl['act'][1]}", warn_any=f"{dl['any'][0]} of {dl['any'][1]}",
    ratio_act=P_(r_["Model"]["cost"] / r_["Rule: Act (2+ flags)"]["cost"]),
    drivers="; ".join(f"{d['label'].lower()} ({drv(d)})" for d in drivers[:5]),
    n_miss=len(misses), miss3=miss_ahead.get(3, 0), n_false=len(falses), fp_near=fp_near, fp_lim=fp_lim,
    top_pred=P_(top_band["pred"]), top_obs=P_(top_band["obs"]), raw_pred=P_(raw_band["pred"]), raw_obs=P_(raw_band["obs"]),
    pd_model=M_(per_dealer["Model, threshold per dealer"]), pd_flat=M_(per_dealer["Model, one threshold"]), pd_act=M_(per_dealer["Rule: Act (2+ flags)"]),
    sens_lo=f"{min(x['model'] / x['rule'] for x in sens):.2f}", sens_hi=f"{max(x['model'] / x['rule'] for x in sens):.2f}",
    sil4=f"{dict((x['k'], x['score']) for x in sil)[4]:.2f}", silbest_k=max(sil, key=lambda x: x["score"])["k"], silbest=f"{max(x['score'] for x in sil):.2f}",
    ari=f"{ari:.2f}", dist_chronic=f"{ct.loc['Chronic arrears', 'distressed']} of {ct['distressed'].sum()}", det_slip=f"{ct.loc['Slipping', 'deteriorating']} of {ct['deteriorating'].sum()}",
    seg_rows="\n".join(f"  <tr><td>{x['name']}</td><td class=\"r\">{x['n']}</td><td class=\"r\">{M_(x['balance'])}</td><td>{round(x['centre']['days_late'])} day{'' if round(x['centre']['days_late']) == 1 else 's'} late, {x['centre']['late_trend']:+.0f} over the year, {x['centre']['share_90p'] * 100:.0f}% 90+</td><td>{x['action']}</td></tr>" for x in SEGS),
    rb_n=R0.get("n", 0), rb_beats=R0.get("beats_best_simple", "–"),
    rb_act=f"{R0['ratio_vs_act']['median'] * 100:.0f}% ({R0['ratio_vs_act']['lo'] * 100:.0f}–{R0['ratio_vs_act']['hi'] * 100:.0f}%)" if R0 else "–",
    rb_auc=f"{R0['auc_model']['median']:.2f}" if R0 else "–", rb_auc_rule=f"{R0['auc_rule']['median']:.2f}" if R0 else "–",
    rb_pd=f"{R0['per_dealer_vs_flat']['median']:.2f} ({R0['per_dealer_vs_flat']['lo']:.2f}–{R0['per_dealer_vs_flat']['hi']:.2f})" if R0 else "–",
    rb_k4=R0.get("sil_k4_best", "–"), rb_cal=R0.get("calibrated", "–"),
    rb_ap=f"{R0['act_vs_plan']['median']:.2f} ({R0['act_vs_plan']['lo']:.2f}–{R0['act_vs_plan']['hi']:.2f})" if R0 else "–", rb_ap_beats=R0.get("act_beats_plan", "–"),
    rb_an=f"{R0['act_vs_none']['median']:.2f}" if R0 else "–", rb_ar=f"{R0['act_vs_rule']['median']:.2f}" if R0 else "–",
    a_n=f"{len(U):,}", a_train=f"{len(U_tr):,}", a_test=f"{len(U_te):,}", a_dealers=len(pdealers),
    a_cvt=M_(cvA["T-learner (one model per action)"]), a_cvs=M_(cvA["S-learner (one model with action interactions)"]),
    **{f"a_{k}": M_(polcost[n]) for k, n in [("none", "No action"), ("call", "Call everyone"), ("freeze", "Freeze everyone"), ("plan", "Plan for everyone"), ("rule", "Segment-style rule"), ("model", "Model")]},
    a_mix=P_(mix["plan"]), a_save=M_(polcost[best_base] - polcost["Model"]), a_lo=M_(ci[0]), a_hi=M_(ci[1]),
    a_vs_none=P_(1 - polcost["Model"] / polcost["No action"]), a_vs_rule=P_(1 - polcost["Model"] / polcost["Segment-style rule"]),
    s90_none=P_(by["Already 90+"]["rates"][0]), s90_call=P_(by["Already 90+"]["rates"][1]), s90_freeze=P_(by["Already 90+"]["rates"][2]), s90_plan=P_(by["Already 90+"]["rates"][3]),
    s61_none=P_(by["61–90 days overdue"]["rates"][0]), s61_plan=P_(by["61–90 days overdue"]["rates"][3]),
    up_obs=f"{-plan_top['obs'] * 100:+.0f} pp", up_pred=f"{-plan_top['pred'] * 100:+.0f} pp",
    as_lo=f"{min(x['Model'] / x['Plan for everyone'] for x in asens):.2f}", as_hi=f"{max(x['Model'] / x['Plan for everyone'] for x in asens):.2f}",
    x_n=ext.get("n", "–"), x_def=ext.get("defaults", "–"),
    x_wo=P_(ext["effect"]["rate_without"], 1) if ext else "–", x_w=P_(ext["effect"]["rate_with"], 1) if ext else "–",
    x_ate=f"{ext['effect']['ate'] * 100:+.1f} pp" if ext else "–", x_lo=f"{ext['effect']['lo'] * 100:+.1f}" if ext else "–", x_hi=f"{ext['effect']['hi'] * 100:+.1f} pp" if ext else "–",
    x_top=P_(ext["policies"]["Model's top half"], 1) if ext else "–", x_rand=P_(ext["policies"]["Random half"], 1) if ext else "–", x_all=P_(ext["policies"]["Everyone"], 1) if ext else "–",
)
for tmpl in (HERE / "note").glob("*.tmpl.html"):
    txt = tmpl.read_text(encoding="utf-8")
    missing = set(re.findall(r"\{\{(\w+)\}\}", txt)) - set(N)
    if missing: raise KeyError(f"{tmpl.name}: no value for {sorted(missing)}")
    (HERE / "note" / tmpl.name.replace(".tmpl", "")).write_text(re.sub(r"\{\{(\w+)\}\}", lambda m: str(N[m.group(1)]), txt), encoding="utf-8")
    print("filled", tmpl.name)

