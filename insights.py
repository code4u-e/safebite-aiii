"""Ranges for the 2025 results and error rates by area. Run after train.py."""
import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score as ap, roc_auc_score as auc
from advanced import replay
from dataset import OUT, FEATURES


def run(bundle):
    test = bundle["test"]
    name = bundle["scores"].index[0]
    y, rule = test.failed.to_numpy(), test.prior_fail_rate.to_numpy()
    p = bundle["models"][name].predict_proba(test[FEATURES])[:, 1]
    rng = np.random.default_rng(354)
    # Resample whole restaurants, because one restaurant's visits are related.
    groups = list(test.groupby("license_").indices.values())
    draws = []
    for _ in range(500):
        i = np.concatenate([groups[g] for g in rng.integers(len(groups), size=len(groups))])
        draws.append([auc(y[i], p[i]), ap(y[i], p[i]), ap(y[i], p[i]) - ap(y[i], rule[i])])
    values = [auc(y, p), ap(y, p), ap(y, p) - ap(y, rule)]
    rows = [(n, v, *np.quantile(np.array(draws)[:, k], [0.025, 0.975]))
            for k, (n, v) in enumerate(zip(["ROC AUC", "Average precision", "AP gain over simple rule"], values))]
    months = pd.DataFrame([replay(g)[1] for _, g in test.assign(score=p).groupby("month")])
    for other, label in [("original", "original order"), ("rule", "simple rule"), ("risk_only", "ML ranking")]:
        diff = (months.planned - months[other]).to_numpy()
        boot = diff[rng.integers(12, size=(5000, 12))].sum(axis=1)
        rows.append((f"Extra failures, planner vs {label}", diff.sum(), *np.quantile(boot, [0.025, 0.975])))
    pd.DataFrame(rows, columns=["measure", "value", "low", "high"]).to_csv(OUT / "uncertainty.csv", index=False)
    flag = p >= bundle["scores"].threshold.iloc[0]
    areas = []
    for z, i in test.groupby("zip").indices.items():
        if len(i) >= 150:
            t, f = y[i] == 1, flag[i]
            areas.append(dict(ZIP=z, inspections=len(i), failure_share=t.mean(), flagged_share=f.mean(),
                              recall=f[t].mean(), false_positive_rate=f[~t].mean()))
    pd.DataFrame(areas).sort_values("false_positive_rate", ascending=False).to_csv(OUT / "fairness.csv", index=False)


if __name__ == "__main__":
    run(joblib.load(OUT / "models.joblib"))
