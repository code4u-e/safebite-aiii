"""Build an as-of table from Chicago inspection records."""

from itertools import accumulate
from pathlib import Path
import pandas as pd
import numpy as np

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "data" / "chicago.csv.gz"
OUT = ROOT / "outputs"
URL = "https://data.cityofchicago.org/resource/4ijn-s7e5.csv"
QUERY = {
    "$select": "inspection_id,license_,dba_name,facility_type,risk,zip,inspection_date,inspection_type,results,latitude,longitude",
    "$where": "inspection_date >= '2018-07-01'",
    "$limit": 250000,
}
CATS = ["risk", "last_result"]  # ZIP dropped: ablation in outputs/zip_ablation.csv
EXTRA = ["fail_last3", "fail_last5", "streak", "cond_rate", "complaint_rate", "smoothed_rate", "days_since_fail"]
NUMS = ["prior_visits", "prior_fail_rate", "days_since", "month"] + EXTRA
FEATURES = CATS + NUMS
LABELS = [
    "Agency risk class",
    "ZIP code",
    "Previous result",
    "Prior visits",
    "Historical fail rate",
    "Days since visit",
    "Calendar month",
]


def fetch_copy():
    """Optional refresh. Keep the supplied snapshot until the new file has been reviewed."""
    import gzip
    from urllib.parse import urlencode
    from urllib.request import urlopen

    target = SOURCE.with_name("refresh.csv.gz")
    with urlopen(URL + "?" + urlencode(QUERY), timeout=150) as response:
        raw = response.read()
    if b"inspection_id" not in raw[:200]:
        raise ValueError("Unexpected portal response. Keep using the packaged snapshot.")
    target.write_bytes(gzip.compress(raw, mtime=0))
    rows = len(pd.read_csv(target))
    if not 1000 <= rows < QUERY["$limit"]:
        raise ValueError("Check download and pagination before use.")
    print(f"Downloaded {rows:,} rows to {target}")


CODES = {"Pass": "P", "Pass w/ Conditions": "C", "Fail": "F"}


def history(sequence):
    """Features that follow from past results alone, oldest first, e.g. "PCF"."""
    n, fails = len(sequence), sequence.count("F")
    return dict(
        prior_visits=n, prior_fail_rate=fails / n, smoothed_rate=(fails + 1) / (n + 4),
        last_result={v: k for k, v in CODES.items()}[sequence[-1]],
        fail_last3=sequence[-3:].count("F") / len(sequence[-3:]),
        fail_last5=sequence[-5:].count("F") / len(sequence[-5:]),
        streak=n - len(sequence.rstrip("F")), cond_rate=sequence.count("C") / n,
    )


def prepare(raw, plan=None, end="2025-12-31"):
    """plan: a future date. Returns each restaurant's state using only earlier records."""
    d = raw.copy()
    d["date"] = pd.to_datetime(d.inspection_date, errors="coerce")
    for key in ["license_", "inspection_id", "latitude", "longitude", "zip"]:
        d[key] = pd.to_numeric(d[key], errors="coerce")
    d["facility_type"] = d.facility_type.str.strip().str.upper()
    d["inspection_type"] = d.inspection_type.str.strip().str.lower()
    d["results"] = d.results.str.strip()
    audit = {"source_rows": len(d), "duplicate_ids": int(d.inspection_id.duplicated().sum())}
    valid = (
        d.license_.gt(0)
        & d.license_.mod(1).eq(0)
        & d.inspection_id.gt(0)
        & d.date.between("2018-07-01", end if plan is None else "2100-01-01")
        & d.facility_type.eq("RESTAURANT")
        & d.results.isin(["Pass", "Pass w/ Conditions", "Fail"])
    )
    d = d.loc[valid].drop_duplicates("inspection_id", keep=False).copy()
    d["license_"] = d.license_.astype(int)
    d = d.sort_values(["license_", "date", "inspection_id"])
    audit["completed_restaurant_rows"] = len(d)
    # Multiple outcomes for one license on one day are ambiguous. Discard the day.
    d = d.drop_duplicates(["license_", "date"], keep=False).copy()
    audit["unambiguous_rows"] = len(d)
    d["failed"] = d.results.eq("Fail").astype(int)
    d["cutoff"] = d.date.dt.to_period("M").dt.start_time
    d["month"] = d.date.dt.month
    d["prior_visits"] = d.groupby("license_").cumcount() + 1
    d["prior_fail_rate"] = d.groupby("license_").failed.cumsum() / d.prior_visits
    by = d.license_
    for k in (3, 5):
        d[f"fail_last{k}"] = d.groupby("license_").failed.transform(lambda s: s.rolling(k, min_periods=1).mean())
    d["streak"] = d.failed.groupby([by, d.failed.eq(0).groupby(by).cumsum()]).cumsum()
    d["cond_rate"] = d.results.eq("Pass w/ Conditions").astype(int).groupby(by).cumsum() / d.prior_visits
    d["complaint_rate"] = d.inspection_type.str.contains("complaint").astype(int).groupby(by).cumsum() / d.prior_visits
    d["smoothed_rate"] = (d.failed.groupby(by).cumsum() + 1) / (d.prior_visits + 4)
    d["last_fail_date"] = d.date.where(d.failed.eq(1)).groupby(by).ffill()
    d["sequence"] = d.results.map(CODES).groupby(by).transform(lambda s: list(accumulate(s)))
    # All input fields except the planning month come from older, completed visits.
    hist = d[
        [
            "license_",
            "date",
            "risk",
            "zip",
            "results",
            "prior_visits",
            "prior_fail_rate",
            "latitude",
            "longitude",
            "dba_name",
            "last_fail_date",
            "sequence",
        ] + EXTRA[:-1]
    ].rename(columns={"date": "previous_date", "results": "last_result", "dba_name": "restaurant"})
    targets = d.loc[
        d.inspection_type.eq("canvass"),
        ["inspection_id", "license_", "cutoff", "month", "date", "failed"],
    ]
    targets = targets.drop_duplicates(["license_", "cutoff"])
    audit["first_routine_per_license_month"] = len(targets)
    if plan is not None:
        day = pd.Timestamp(plan)
        targets = pd.DataFrame(dict(inspection_id=0, license_=d.license_.unique(), cutoff=day, month=day.month, date=day, failed=0))
        targets = targets.astype({"cutoff": d.date.dtype, "date": d.date.dtype})
    x = pd.merge_asof(
        targets.sort_values("cutoff"),
        hist.sort_values("previous_date"),
        by="license_",
        left_on="cutoff",
        right_on="previous_date",
        direction="backward",
        allow_exact_matches=False,
    )
    x = x.dropna(subset=["previous_date"]).copy()
    audit["with_history"] = len(x)
    # Restrict to geocoded Chicago-area records for the assignment simulation.
    x = x.loc[x.latitude.between(41.63, 42.03) & x.longitude.between(-87.95, -87.50)].copy()
    x["days_since"] = (x.cutoff - x.previous_date).dt.days
    x["prior_visits"] = x.prior_visits.astype(int)
    x["days_since_fail"] = (x.cutoff - x.last_fail_date).dt.days.fillna(3000)
    x["zip"] = (
        x.zip.where(x.zip.between(60601, 60899))
        .astype("Int64")
        .astype("string")
        .fillna("Unknown")
        .astype(str)
    )
    x["risk"] = x.risk.where(
        x.risk.isin(["Risk 1 (High)", "Risk 2 (Medium)", "Risk 3 (Low)"]), "Unknown"
    )
    x["restaurant"] = x.restaurant.fillna("Unnamed restaurant")
    x = x.sort_values(["date", "inspection_id"]).reset_index(drop=True)
    assert (x.previous_date < x.cutoff).all()
    audit["usable"] = len(x)
    return x, audit


def partitions(x):
    return (
        x[x.cutoff < "2024-01-01"].copy(),
        x[x.cutoff.dt.year == 2024].copy(),
        x[x.cutoff.dt.year == 2025].copy(),
    )


if __name__ == "__main__":
    import sys

    if "--refresh" in sys.argv:
        fetch_copy()
    else:
        frame, audit = prepare(pd.read_csv(SOURCE))
        print(audit)
        print(frame.groupby(frame.cutoff.dt.year).failed.agg(["size", "mean"]))
