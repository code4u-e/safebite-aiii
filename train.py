"""Compare on validation first. Store complete fitted pipelines for offline use."""

import hashlib
import json
import time
from sklearn.base import clone
import joblib
import numpy as np
import pandas as pd
from catboost import CatBoostClassifier
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier, GradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
    precision_recall_curve,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.neural_network import MLPClassifier
from sklearn.tree import DecisionTreeClassifier
from dataset import CATS, NUMS, FEATURES, SOURCE, OUT, partitions, prepare

SEED = 354


def models():
    return {
        "Logistic regression": LogisticRegression(max_iter=1000, random_state=SEED),
        "Decision tree": DecisionTreeClassifier(
            max_depth=6, min_samples_leaf=60, random_state=SEED
        ),
        "Random forest": RandomForestClassifier(
            n_estimators=120, min_samples_leaf=15, n_jobs=2, random_state=SEED
        ),
        "Gradient boosting": GradientBoostingClassifier(
            n_estimators=90, max_depth=2, learning_rate=0.06, random_state=SEED
        ),
        "Neural network": MLPClassifier(
            hidden_layer_sizes=(16,), alpha=1.0, max_iter=600, random_state=SEED
        ),
        "CatBoost": CatBoostClassifier(
            iterations=130,
            depth=5,
            learning_rate=0.06,
            thread_count=2,
            random_seed=SEED,
            allow_writing_files=False,
            verbose=False,
        ),
    }


# Candidates tried on 2024 validation data only. {} is the initial configuration.
GRIDS = {
    "Logistic regression": [{}, {"C": 0.03}, {"C": 0.3}],
    "Decision tree": [{}, {"max_depth": 4}, {"max_depth": 5, "min_samples_leaf": 200}],
    "Random forest": [{}, {"min_samples_leaf": 40}, {"min_samples_leaf": 80, "max_depth": 8}],
    "Gradient boosting": [{}, {"n_estimators": 150}, {"max_depth": 3, "learning_rate": 0.03}],
    "Neural network": [{}, {"hidden_layer_sizes": (8,)}, {"hidden_layer_sizes": (32, 16), "alpha": 2.0}],
    "CatBoost": [{}, {"depth": 3}, {"iterations": 250, "learning_rate": 0.02}],
}


def fit(train, val):
    fitted, rows, log = {}, [], []
    for name in GRIDS:
        print("Tuning", name, flush=True)
        best = -1
        for params in GRIDS[name]:
            model = models()[name].set_params(**params)
            pre = ColumnTransformer(
                [
                    ("category", OneHotEncoder(handle_unknown="ignore", sparse_output=False), CATS),
                    ("scale", StandardScaler(), NUMS),
                ]
            )
            pipe = Pipeline([("prepare", pre), ("model", model)])
            start = time.perf_counter()
            pipe.fit(train[FEATURES], train.failed)
            seconds = time.perf_counter() - start
            p = pipe.predict_proba(val[FEATURES])[:, 1]
            score = average_precision_score(val.failed, p)
            log.append(dict(model=name, params=str(params or "initial"), validation_AP=score, seconds=round(seconds, 2)))
            if score > best:
                best, fitted[name], best_p = score, pipe, p
        pr, rc, cuts = precision_recall_curve(val.failed, best_p)
        f = 2 * pr[:-1] * rc[:-1] / np.maximum(pr[:-1] + rc[:-1], 1e-12)
        rows.append(dict(model=name, validation_AP=best, threshold=float(cuts[np.argmax(f)])))
    OUT.mkdir(exist_ok=True)
    pd.DataFrame(log).to_csv(OUT / "tuning.csv", index=False)
    return fitted, pd.DataFrame(rows).set_index("model").sort_values("validation_AP", ascending=False)


def evaluate(fitted, selection, test):
    scores = selection.copy()
    pred = pd.DataFrame(index=test.index)
    for name in scores.index:
        p = fitted[name].predict_proba(test[FEATURES])[:, 1]
        pred[name] = p
        flag = p >= scores.at[name, "threshold"]
        scores.loc[name, ["AP", "ROC_AUC", "Brier", "precision", "recall", "F1"]] = [
            average_precision_score(test.failed, p),
            roc_auc_score(test.failed, p),
            brier_score_loss(test.failed, p),
            precision_score(test.failed, flag, zero_division=0),
            recall_score(test.failed, flag),
            f1_score(test.failed, flag),
        ]
    return scores, pred


def save(fitted, scores, train, test, audit, everything, val):
    OUT.mkdir(exist_ok=True)
    bundle = dict(
        models=fitted,
        scores=scores,
        background=train.sample(48, random_state=SEED)[FEATURES],
        test=test.reset_index(drop=True),
        sha256=hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
    )
    vp = np.column_stack([m.predict_proba(val[FEATURES])[:, 1] for m in fitted.values()])
    bundle["spread_cut"] = float(np.quantile(vp.max(axis=1) - vp.min(axis=1), 0.9))
    bundle["bounds"] = (train[NUMS].quantile(0.01), train[NUMS].quantile(0.99))
    bundle["production"] = clone(fitted[scores.index[0]]).fit(everything[FEATURES], everything.failed)
    bundle["data_end"] = str(everything.date.max().date())
    joblib.dump(bundle, OUT / "models.joblib", compress=3)
    scores.to_csv(OUT / "comparison.csv")
    (OUT / "audit.json").write_text(json.dumps(audit, indent=2), encoding="utf-8")
    return bundle


def run():
    x, audit = prepare(pd.read_csv(SOURCE))
    train, val, test = partitions(x)
    if min(len(train), len(val), len(test)) < 1000:
        raise ValueError("Check the source and the time split.")
    fitted, selection = fit(train, val)
    print("Selected on validation AP:", selection.index[0])
    scores, _ = evaluate(fitted, selection, test)
    print(scores.round(4).to_string())
    return save(fitted, scores, train, test, audit, x, val)


if __name__ == "__main__":
    run()
