"""Local SafeBite dashboard. Start with python app.py."""

from pathlib import Path
import hashlib
import sys
import threading
import webbrowser
import joblib
import pandas as pd
from fastapi import FastAPI, Query, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, model_validator
import uvicorn
import numpy as np
from sklearn.base import clone
from sklearn.metrics import average_precision_score, roc_auc_score, roc_curve, precision_recall_curve
from fastapi.staticfiles import StaticFiles
from dataset import ROOT, OUT, SOURCE, FEATURES, prepare, history
from advanced import reliability, schedule
from fastapi.responses import HTMLResponse
from functools import lru_cache
from html import escape
from advanced import explain, replay

if not (OUT / "models.joblib").exists():
    raise SystemExit("Run train.py first, then launch app.py.")
# Load only the local project artifact. Never accept uploaded pickle/joblib files.
bundle = joblib.load(OUT / "models.joblib")
if bundle["sha256"] != hashlib.sha256(SOURCE.read_bytes()).hexdigest():
    raise SystemExit("Data changed. Run train.py before starting the dashboard.")
scores, models, test = bundle["scores"], bundle["models"], bundle["test"]
names = list(scores.index)
app = FastAPI(title="SafeBite")
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
risks = ["Risk 1 (High)", "Risk 2 (Medium)", "Risk 3 (Low)", "Unknown"]
results = ["Pass", "Pass w/ Conditions", "Fail"]


@app.get("/")
@app.get("/app")
@app.get("/future")
@app.get("/insights")
def home():
    return FileResponse(ROOT / "static" / "ui.html")


@lru_cache(maxsize=1)
def records():
    newer = SOURCE.with_name("refresh.csv.gz")
    data = pd.read_csv(SOURCE)
    if newer.exists():
        later = pd.read_csv(newer)
        data = pd.concat([data, later[later.inspection_date >= "2026"]], ignore_index=True)
    return data


@app.get("/api/future")
def future(date: str, licenses: str = "", inspectors: int = Query(3, ge=1, le=8),
           days: int = Query(4, ge=1, le=14), visits: int = Query(4, ge=1, le=8)):
    raw = records()
    end = pd.to_datetime(raw.inspection_date).max().normalize()
    day = pd.to_datetime(date, errors="coerce")
    if pd.isna(day) or not end < day <= end + pd.DateOffset(years=3):
        raise HTTPException(422, f"Choose a date after {end.date()} and within three years of it.")
    frame, _ = prepare(raw, plan=day)
    wanted = {int(v) for v in licenses.replace(",", " ").split() if v.isdigit()}
    if wanted:
        frame = frame[frame.license_.isin(wanted)]
    else:
        frame = frame[(end - frame.previous_date).dt.days <= 730]
    if frame.empty:
        raise HTTPException(422, "No restaurant in your list has recorded history.")
    frame = frame.assign(score=bundle["production"].predict_proba(frame[FEATURES])[:, 1]).reset_index(drop=True)
    plan = schedule(frame[["license_", "latitude", "longitude", "score"]], inspectors, days, visits)
    chosen = frame.iloc[plan.position][["restaurant", "license_", "score", "zip"]].reset_index(drop=True)
    rows = pd.concat([plan.drop(columns="position"), chosen], axis=1).sort_values(["day", "inspector", "visit"])
    months = round((day - end).days / 30.4)
    warnings = [f"Records end {end.date()}. This date is about {months} months later.",
                "These are estimates. There are no outcomes to check them against."]
    if months > 6:
        warnings.append("Long horizon: newer inspections could change these rankings a lot. Refresh the data first.")
    if not wanted:
        warnings.append("Candidates were inspected in the last two years of records. They may have closed or not be due.")
    return dict(rows=rows.to_dict("records"), warnings=warnings, candidates=len(frame))


def pick(license_, month, model, year=2025):
    x = cohort(month, model, year)
    x = x[x.license_ == license_]
    if x.empty:
        raise HTTPException(404, "Restaurant not found in this month.")
    return x


@app.get("/api/reliability")
def trust(license_: int, month: int, model: str, year: int = 2025):
    flags = reliability(bundle, pick(license_, month, model, year)).iloc[0]
    return [name for name, on in flags.items() if on]


@app.get("/report", response_class=HTMLResponse)
def report(license_: int, month: int, model: str, year: int = 2025):
    x = pick(license_, month, model, year)
    r = x.iloc[0]
    s = explain((forecast_models() if is_forecast(year, month) else models)[names[0] if model == "Combined" else model], r, bundle["background"])
    flags = [n for n, on in reliability(bundle, x).iloc[0].items() if on] or ["None raised"]
    past = records()
    past = past[(past.license_ == license_) & (past.inspection_date < f"{year}-{month:02d}-01")]
    past = past.sort_values("inspection_date", ascending=False).head(10)
    impact = "".join(f"<tr><td>{k}</td><td>{v*100:+.2f} points</td></tr>" for k, v in s["impact"].items())
    history = "".join(f"<tr><td>{str(h.inspection_date)[:10]}</td><td>{escape(str(h.inspection_type))}</td><td>{escape(str(h.results))}</td></tr>" for h in past.itertuples())
    return f"""<!doctype html><meta charset=utf-8><title>SafeBite report</title>
<style>body{{font:15px system-ui;max-width:760px;margin:32px auto;padding:0 20px;color:#12303f}}h1{{border-bottom:4px solid #247ba0}}td{{padding:6px 18px 6px 0;border-bottom:1px solid #ddd}}@media print{{button{{display:none}}}}</style>
<button onclick="print()">Print or save as PDF</button><h1>{escape(str(r.restaurant))}</h1>
<p>License {license_} · planning month {month}/{year} · {escape(model)}</p><h2>Estimated failure risk: {s["prob"]*100:.1f}%</h2>
<h3>What moved the score</h3><table>{impact}</table><h3>Reliability warnings</h3><p>{", ".join(flags)}</p>
<h3>Earlier records</h3><table>{history}</table><p>Student research prototype. An estimate, not a safety finding.</p>"""


@app.get("/config")
def config():
    return dict(
        metrics=scores.reset_index().to_dict("records"),
        risks=risks,
        results=results,
        last_results=(timeline()[2] + pd.Timedelta(days=1)).replace(day=1).__sub__(pd.Timedelta(days=1)).strftime("%Y-%m"),
        baseline=float(test.failed.mean()),
        count=len(test),
    )


CHOICES = names + ["Combined"]


@lru_cache(maxsize=1)
def timeline():
    """All complete months (with outcomes) and the state the day after the last record."""
    raw = records()
    end = pd.to_datetime(raw.inspection_date).max().normalize()
    stop = (end + pd.Timedelta(days=1)).replace(day=1) - pd.Timedelta(days=1)
    past, _ = prepare(raw, end=str(stop.date()))
    now, _ = prepare(raw, plan=end + pd.Timedelta(days=1))
    now = now[(end - now.previous_date).dt.days <= 730].reset_index(drop=True)
    return past, now, end


@lru_cache(maxsize=1)
def forecast_models():
    """The six tuned models refit on every complete month, for years without outcomes."""
    past, _, end = timeline()
    saved = OUT / "forecast.joblib"
    if saved.exists():
        kept = joblib.load(saved)
        if kept["end"] == str(end.date()):
            return kept["models"]
    fitted = {n: clone(models[n]).fit(past[FEATURES], past.failed) for n in names}
    joblib.dump(dict(end=str(end.date()), models=fitted), saved)
    return fitted


def is_forecast(year, month):
    """True when that month has no complete results yet."""
    if not (2025 <= year <= 2099):
        raise HTTPException(422, "Choose a date from January 2025 onwards.")
    end = timeline()[2]
    return pd.Timestamp(year, month, 1) > (end + pd.Timedelta(days=1)).replace(day=1) - pd.Timedelta(days=1)


def score(model, frame, forecast):
    used = forecast_models() if forecast else models
    chosen = names if model == "Combined" else [model]
    return np.mean([used[n].predict_proba(frame[FEATURES])[:, 1] for n in chosen], axis=0)


def state(year, month):
    past, now, end = timeline()
    if not is_forecast(year, month):
        return past[(past.cutoff.dt.year == year) & (past.month == month)].copy()
    day = pd.Timestamp(year, month, 1)
    x = now.copy()
    gap = (day - end).days - 1
    # Capped at the largest gap the models accept; far-off years therefore look alike.
    x["days_since"] = (x.days_since + gap).clip(1, 3000)
    x["days_since_fail"] = x.days_since_fail.where(x.days_since_fail >= 3000, (x.days_since_fail + gap).clip(1, 3000))
    x["month"], x["date"] = month, day
    return x


def cohort(month, model, year=2025):
    if model not in CHOICES or month not in range(1, 13):
        raise HTTPException(422, "Select a listed model and month.")
    x = state(year, month)
    x["score"] = score(model, x, is_forecast(year, month))
    return x


def limit(model):
    return float(scores.threshold.mean() if model == "Combined" else scores.threshold[model])


@app.get("/api/plan")
def any_plan(year: int, month: int = Query(0, ge=0, le=12), model: str = "Combined",
             inspectors: int = Query(3, ge=1, le=8), days: int = Query(4, ge=1, le=14),
             visits: int = Query(4, ge=1, le=8), penalty: float = Query(0.003, ge=0, le=0.02)):
    forecast = is_forecast(year, month or 1)
    wanted = [month] if month else [m for m in range(1, 13) if is_forecast(year, m) == forecast]
    used, monthly, rows = set(), [], []
    for m in wanted:
        try:
            pool = cohort(m, model, year)
        except HTTPException:
            if month:
                raise
            continue
        if forecast:
            # No outcomes yet: count the model's expected failures, and visit each place once a year.
            pool = pool[~pool.license_.isin(used)].assign(failed=lambda x: x.score)
        plan, c = replay(pool, inspectors, days, visits, penalty)
        used.update(plan.license_)
        if forecast:
            # replay truncates sums to whole numbers, so recompute expected values exactly.
            c["planned"] = float(plan.score.sum())
            c["risk_only"] = float(pool.score.nlargest(len(plan)).sum())
            c["rule"] = float(pool.sort_values(["prior_fail_rate", "license_"], ascending=[False, True]).score.head(len(plan)).sum())
            del c["original"], c["original_km"]
        monthly.append(dict(month=m, **c))
        part = plan.assign(month=m)[["month", "day", "inspector", "visit", "restaurant", "license_", "zip", "score", "km"]]
        if not forecast:
            # Recorded outcome, attached only after the schedule has been chosen.
            actual = pool.set_index("license_")
            part = part.assign(inspection_id=actual.inspection_id.reindex(part.license_).to_numpy(),
                               failed=actual.failed.reindex(part.license_).to_numpy(),
                               date=actual.date.dt.strftime("%Y-%m-%d").reindex(part.license_).to_numpy())
        rows += part.to_dict("records")
    if not monthly:
        raise HTTPException(422, "No complete records for that period.")
    total = pd.DataFrame(monthly).drop(columns="month").sum().to_dict()
    km = pd.DataFrame(rows).groupby("inspector").km.sum()
    rows.sort(key=lambda r: (r["month"], r["day"], r["inspector"], r["visit"]))
    return dict(forecast=forecast, summary=total, monthly=monthly, rows=rows,
                workload={f"Inspector {k}": float(v) for k, v in km.items()})


@app.get("/api/analytics")
@lru_cache(maxsize=32)
def analytics(model: str, start: str = "2026-01", end: str = "2026-11"):
    if model not in CHOICES:
        raise HTTPException(422, "Choose a listed model.")
    past, _, _ = timeline()
    month_of = past.cutoff.dt.strftime("%Y-%m")
    x = past[(month_of >= max(start, "2025-01")) & (month_of <= end)]
    if x.failed.nunique() < 2:
        raise HTTPException(422, "Choose months from 2025 onwards that already have results.")
    y, p, t = x.failed.to_numpy(), score(model, x, False), limit(model)
    f = p >= t
    fpr, tpr, _ = roc_curve(y, p)
    precision, recall, _ = precision_recall_curve(y, p)
    thin = lambda a, b: [[float(a[i]), float(b[i])] for i in np.linspace(0, len(a) - 1, 80).astype(int)]
    return dict(
        matrix=[[int(((y == a) & (f == b)).sum()) for b in (False, True)] for a in (0, 1)],
        roc=thin(fpr, tpr), pr=thin(recall[::-1], precision[::-1]), threshold=t,
        AUC=float(roc_auc_score(y, p)), AP=float(average_precision_score(y, p)))


@app.get("/queue")
def queue(month: int, model: str, year: int = 2025):
    x = cohort(month, model, year).sort_values("score", ascending=False)
    rows = x[["restaurant", "license_", "score", "zip", "latitude", "longitude", "sequence"] + FEATURES].to_dict("records")
    return dict(rows=rows, threshold=limit(model))


class Scenario(BaseModel):
    model: str
    month: int = Field(ge=1, le=12)
    year: int = Field(2025, ge=2025, le=2099)
    license_: int
    risk: str
    sequence: str = Field(pattern="^[PCF]{1,100}$")
    days_since: int = Field(ge=1, le=3000)
    days_since_fail: int = Field(ge=1, le=3000)

    @model_validator(mode="after")
    def validate_inputs(self):
        if self.model not in names or self.risk not in risks:
            raise ValueError("Choose valid categories.")
        if self.sequence.endswith("F"):
            self.days_since_fail = self.days_since
        elif "F" not in self.sequence:
            self.days_since_fail = 3000
        elif self.days_since_fail <= self.days_since:
            raise ValueError("The last failure was before the last visit, so its days must be larger.")
        return self


def scenario_row(s):
    r = pick(s.license_, s.month, s.model, s.year).iloc[0]
    visits = len(s.sequence)
    complaints = round(r.complaint_rate * r.prior_visits)
    return {**r[FEATURES].to_dict(), **history(s.sequence), "risk": s.risk,
            "days_since": s.days_since, "days_since_fail": s.days_since_fail,
            "complaint_rate": min(complaints, visits) / visits}


@app.post("/predict")
def predict(s: Scenario):
    used = forecast_models() if is_forecast(s.year, s.month) else models
    return explain(used[s.model], scenario_row(s), bundle["background"])


@app.post("/api/all")
def every_model(s: Scenario):
    """All models plus their soft-voting average. Shapley values average exactly."""
    row = scenario_row(s)
    used = forecast_models() if is_forecast(s.year, s.month) else models
    out = {n: explain(used[n], row, bundle["background"]) for n in names}
    mean = lambda get: float(np.mean([get(v) for v in out.values()]))
    combined = dict(prob=mean(lambda v: v["prob"]), base=mean(lambda v: v["base"]),
                    impact={k: mean(lambda v: v["impact"][k]) for k in out[names[0]]["impact"]})
    return dict(models=out, combined=combined)


@app.get("/api/ensemble")
@lru_cache(maxsize=1)
def ensemble():
    p = np.mean([models[n].predict_proba(test[FEATURES])[:, 1] for n in names], axis=0)
    return dict(AP=average_precision_score(test.failed, p), ROC_AUC=roc_auc_score(test.failed, p))


@app.get("/api/global")
@lru_cache(maxsize=16)
def overall(model: str):
    if model not in names:
        raise HTTPException(422, "Unknown model.")
    sample = test.sample(60, random_state=354)
    impacts = pd.DataFrame([explain(models[model], r, bundle["background"])["impact"] for _, r in sample.iterrows()])
    return impacts.abs().mean().to_dict()


@app.get("/api/year")
def year(model: str, inspectors: int = Query(3, ge=1, le=8), days: int = Query(4, ge=1, le=14),
         visits: int = Query(4, ge=1, le=8), penalty: float = Query(0.003, ge=0, le=0.02)):
    months = [replay(cohort(m, model), inspectors, days, visits, penalty)[1] for m in range(1, 13)]
    return pd.DataFrame(months).sum().to_dict()


@app.get("/api/data")
@lru_cache(maxsize=1)
def data_story():
    """Routine-inspection outcomes, for the animated data page."""
    past = timeline()[0]
    share = lambda by: {str(k): round(float(v), 4) for k, v in past.groupby(by).failed.mean().items()}
    return dict(total=len(past), failures=int(past.failed.sum()), restaurants=int(past.license_.nunique()),
                year=share(past.cutoff.dt.year), month=share(past.month), risk=share("risk"),
                previous=share("last_result"))


@app.get("/api/insights")
def insights():
    return {n: pd.read_csv(OUT / f"{n}.csv").to_dict("records") for n in ["year_comparison", "uncertainty", "fairness"]}


@app.get("/plan")
def plan(
    month: int,
    model: str,
    inspectors: int = Query(3, ge=1, le=8),
    days: int = Query(4, ge=1, le=14),
    visits: int = Query(4, ge=1, le=8),
    penalty: float = Query(0.003, ge=0, le=0.02),
):
    frame, comparison = replay(cohort(month, model), inspectors, days, visits, penalty)
    return dict(rows=frame.drop(columns="position").to_dict("records"), summary=comparison)


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
    link = f"http://127.0.0.1:{port}"
    print("Preparing restaurant histories. This takes a few seconds...", flush=True)
    forecast_models()
    print("SafeBite dashboard:", link, flush=True)
    threading.Timer(1.5, webbrowser.open, args=[link]).start()
    uvicorn.run(app, host="127.0.0.1", port=port)
