"""Grouped interventional SHAP and capacity-limited visit assignment."""

from math import comb
import numpy as np
import pandas as pd
from scipy.optimize import linear_sum_assignment
from dataset import FEATURES

# Keep the three dependent pieces of inspection history together.
GROUPS = {
    "Inspection history": ["prior_visits", "prior_fail_rate", "last_result", "fail_last3", "fail_last5", "streak",
                           "cond_rate", "complaint_rate", "smoothed_rate"],
    "Agency risk class": ["risk"],
    "Time since last visit or failure": ["days_since", "days_since_fail"],
    "Calendar month": ["month"],
}


def explain(model, row, reference):
    # v(S) = mean score when groups in S are fixed to this restaurant, with
    # all other groups taken together from each training reference row.
    n = len(GROUPS)
    masks = np.arange(2**n)
    mixed = reference[FEATURES].iloc[np.tile(np.arange(len(reference)), len(masks))].copy()
    for j, cols in enumerate(GROUPS.values()):
        fixed = np.repeat((masks & (1 << j)) != 0, len(reference))
        for col in cols:
            mixed.loc[fixed, col] = row[col]
    v = model.predict_proba(mixed)[:, 1].reshape(len(masks), -1).mean(axis=1)
    impact, removal = {}, {}
    for j, label in enumerate(GROUPS):
        bit = 1 << j
        impact[label] = float(
            sum(
                (v[s + bit] - v[s]) / (n * comb(n - 1, s.bit_count()))
                for s in range(2**n)
                if not s & bit
            )
        )
        removal[label] = float(abs(v[-1] - v[-1 - bit]))
    return dict(base=float(v[0]), prob=float(v[-1]), impact=impact, removal=removal)


def check_explanations(model, sample, reference):
    direct = model.predict_proba(sample[FEATURES])[:, 1]
    records = []
    for p, (_, row) in zip(direct, sample.iterrows()):
        result = explain(model, row, reference)
        top = max(result["impact"], key=lambda name: abs(result["impact"][name]))
        records.append(
            {
                "error": abs(p - result["base"] - sum(result["impact"].values())),
                "top_group_change": result["removal"][top],
                "mean_group_change": np.mean(list(result["removal"].values())),
                **{k: abs(v) for k, v in result["impact"].items()},
            }
        )
    return pd.DataFrame(records)


# Illustrative staging points. No staff roster or actual route is inferred.
BASES = np.array([[41.88, -87.63], [41.97, -87.67], [41.76, -87.63], [41.88, -87.75]])


def schedule(pool, inspectors=3, days=4, visits=4, penalty=0.003):
    """Match locations to slots. pool contains prior coordinates and scores only."""
    if not (1 <= inspectors <= 8 and 1 <= days <= 14 and 1 <= visits <= 8 and 0 <= penalty <= 0.02):
        raise ValueError("Capacity or travel weight outside the allowed range.")
    if pool.empty or not pool.license_.is_unique:
        raise ValueError("Use one row per restaurant for one planning month.")
    slots = [
        (day, staff, visit)
        for day in range(1, days + 1)
        for visit in range(1, visits + 1)
        for staff in range(1, inspectors + 1)
    ]
    slots = slots[: len(pool)]
    day, staff, visit = np.array(slots).T
    bases = BASES[(staff - 1) % len(BASES)]
    # Small-area approximation. Distance measures a return trip to the assigned base.
    km = 2 * np.hypot(
        (bases[:, 0, None] - pool.latitude.to_numpy()) * 111,
        (bases[:, 1, None] - pool.longitude.to_numpy()) * 83,
    )
    urgency = 1 - 0.2 * (day - 1) / max(1, days - 1)
    utility = urgency[:, None] * pool.score.to_numpy() - penalty * km
    indices, chosen = linear_sum_assignment(utility, maximize=True)
    return pd.DataFrame(
        dict(
            day=day[indices],
            inspector=staff[indices],
            visit=visit[indices],
            position=chosen,
            km=km[indices, chosen],
        )
    )


def replay(month, inspectors=3, days=4, visits=4, penalty=0.003):
    # Date, inspection ID and outcome are absent from the actual solver.
    month = month.sort_values("license_").reset_index(drop=True)
    pool = month[["license_", "latitude", "longitude", "score"]]
    plan = schedule(pool, inspectors, days, visits, penalty)
    n = len(plan)
    chosen = month.iloc[plan.position].reset_index(drop=True)
    plan = pd.concat([plan, chosen[["restaurant", "license_", "score", "zip", "failed"]]], axis=1)
    picks = {
        "original": month.sort_values(["date", "inspection_id"]),
        "rule": month.sort_values(["prior_fail_rate", "license_"], ascending=[False, True]),
        "risk_only": month.sort_values("score", ascending=False, kind="stable"),
    }
    b = BASES[(plan.inspector.to_numpy() - 1) % len(BASES)]
    comparison = {"slots": n, "planned": int(plan.failed.sum()), "planned_km": float(plan.km.sum())}
    for name, ordered in picks.items():
        rows = ordered.head(n)
        # Fair travel: every strategy gets the same best restaurant-to-slot matching.
        d = 2 * np.hypot((b[:, 0, None] - rows.latitude.to_numpy()) * 111,
                         (b[:, 1, None] - rows.longitude.to_numpy()) * 83)
        i, j = linear_sum_assignment(d)
        comparison[name] = int(rows.failed.sum())
        comparison[name + "_km"] = float(d[i, j].sum())
    return plan, comparison


def benchmark(bundle):
    replay_data = bundle["test"].copy()
    model = bundle["models"][bundle["scores"].index[0]]
    replay_data["score"] = model.predict_proba(replay_data[FEATURES])[:, 1]
    history = pd.DataFrame([dict(month=m, **replay(g)[1]) for m, g in replay_data.groupby("month")])
    exp = check_explanations(model, replay_data.sample(60, random_state=354), bundle["background"])
    return history, exp


if __name__ == "__main__":
    import joblib
    from dataset import OUT

    history, exp = benchmark(joblib.load(OUT / "models.joblib"))
    print(history.to_string(index=False))
    print(history.sum(), exp.mean(), exp.error.max())
    history.to_csv(OUT / "planner.csv", index=False)
    exp.to_csv(OUT / "explanations.csv", index=False)


def reliability(bundle, rows):
    """Warnings that a score deserves less trust. They are not error probabilities."""
    p = np.column_stack([m.predict_proba(rows[FEATURES])[:, 1] for m in bundle["models"].values()])
    spread = p.max(axis=1) - p.min(axis=1)
    low, high = bundle["bounds"]
    nums = rows[list(low.index)]
    return pd.DataFrame({
        "Models disagree": spread > bundle["spread_cut"],
        "Very short history": rows.prior_visits.to_numpy() <= 1,
        "Unusual history": ((nums < low) | (nums > high)).any(axis=1).to_numpy(),
    }, index=rows.index)
