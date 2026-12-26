"""Score the frozen models on 2026 inspections. Run once, and do not tune afterwards.

1) python dataset.py --refresh    2) python holdout_2026.py
"""
import joblib
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score
from advanced import replay
from dataset import OUT, SOURCE, FEATURES, prepare

old = pd.read_csv(SOURCE)
new = pd.read_csv(SOURCE.with_name("refresh.csv.gz"))
new = new[new.inspection_date >= "2026-01-01"]
if new.empty:
    raise SystemExit("No 2026 rows found. Run dataset.py --refresh first.")
# Keep complete months only.
last = pd.to_datetime(new.inspection_date).max()
stop = (last + pd.Timedelta(days=1)).replace(day=1) - pd.Timedelta(days=1)
frame, _ = prepare(pd.concat([old, new]), end=str(stop.date()))
test = frame[frame.cutoff.dt.year == 2026].copy()
if len(test) < 200:
    raise SystemExit(f"Only {len(test)} usable 2026 inspections: too few to judge.")
bundle = joblib.load(OUT / "models.joblib")
name = bundle["scores"].index[0]
test["score"] = bundle["models"][name].predict_proba(test[FEATURES])[:, 1]
months = pd.DataFrame([replay(g)[1] for _, g in test.groupby("month")]).sum()
result = dict(model=name, through=str(stop.date()), inspections=len(test), failure_share=test.failed.mean(),
              ROC_AUC=roc_auc_score(test.failed, test.score), AP=average_precision_score(test.failed, test.score),
              rule_AP=average_precision_score(test.failed, test.prior_fail_rate),
              **months[["slots", "original", "rule", "risk_only", "planned"]].to_dict())
pd.DataFrame([result]).to_csv(OUT / "holdout_2026.csv", index=False)
print(pd.Series(result).to_string())

# Side by side with the 2025 test, computed from the saved results.
plan25 = pd.read_csv(OUT / "planner.csv").sum()
base = bundle["test"]
m25 = bundle["scores"].loc[name]
rows = [("Inspections", len(base), len(test)),
        ("Failure share", base.failed.mean(), test.failed.mean()),
        ("ROC AUC", m25.ROC_AUC, result["ROC_AUC"]),
        ("Average precision", m25.AP, result["AP"]),
        ("Simple rule average precision", average_precision_score(base.failed, base.prior_fail_rate), result["rule_AP"])]
for label, key in [("Simulated visits", "slots"), ("Failures: original order", "original"), ("Failures: simple rule", "rule"),
                   ("Failures: ML ranking", "risk_only"), ("Failures: planner", "planned"),
                   ("Travel km: ML ranking", "risk_only_km"), ("Travel km: planner", "planned_km")]:
    rows.append((label, plan25[key], months[key]))
pd.DataFrame(rows, columns=["measure", "test_2025", "check_2026"]).round(3).to_csv(OUT / "year_comparison.csv", index=False)
