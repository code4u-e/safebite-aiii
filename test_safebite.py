"""Run from the project root with python -m unittest -v."""

import unittest
import pandas as pd
import numpy as np
from pydantic import ValidationError
from dataset import SOURCE, FEATURES, prepare, partitions, history
from advanced import explain, schedule, replay
from app import Scenario, bundle, cohort, names, scores


class SafeBiteChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = pd.read_csv(SOURCE)
        cls.frame, cls.audit = prepare(cls.raw)

    def test_chronology(self):
        train, val, test = partitions(self.frame)
        self.assertGreater(len(train), 1000)
        self.assertLess(train.date.max(), val.cutoff.min())
        self.assertLess(val.date.max(), test.cutoff.min())
        self.assertTrue((self.frame.previous_date < self.frame.cutoff).all())
        self.assertFalse(self.frame.duplicated(["license_", "cutoff"]).any())
        self.assertFalse(self.frame[FEATURES].isna().any().any())

    def test_same_visit_cannot_change_predictors(self):
        row = self.frame.iloc[-1]
        raw = self.raw.copy()
        same = raw.inspection_id == row.inspection_id
        raw.loc[same, "results"] = "Pass" if row.failed else "Fail"
        raw.loc[same, "risk"] = "Unknown"
        new, _ = prepare(raw)
        r = new.loc[new.inspection_id == row.inspection_id].iloc[0]
        self.assertNotEqual(row.failed, r.failed)
        self.assertEqual(row[FEATURES].tolist(), r[FEATURES].tolist())

    def test_models_and_explanations(self):
        self.assertEqual(len(names), 6)
        for name in names:
            x = cohort(1, name)
            self.assertTrue(x.score.between(0, 1).all())
            row = x.iloc[0]
            s = explain(bundle["models"][name], row, bundle["background"])
            self.assertAlmostEqual(s["base"] + sum(s["impact"].values()), row.score, places=7)

    def test_assignment_constraints(self):
        x = cohort(1, names[0])
        plan, _ = replay(x)
        self.assertEqual(len(plan), 48)
        self.assertTrue(plan.license_.is_unique)
        self.assertLessEqual(plan.groupby(["day", "inspector"]).size().max(), 4)
        self.assertEqual(len(schedule(x.head(5))), 5)
        with self.assertRaises(ValueError):
            schedule(x, inspectors=0)

    def test_no_outcome_in_planner(self):
        x = cohort(1, names[0])
        a, _ = replay(x)
        x["failed"] = 1 - x.failed
        b, _ = replay(x)
        self.assertEqual(a.license_.tolist(), b.license_.tolist())

    def test_fair_travel_and_no_zip(self):
        self.assertNotIn("zip", FEATURES)
        _, c = replay(cohort(1, names[0]), penalty=0.02)
        for other in ["original", "rule", "risk_only"]:
            self.assertIn(other + "_km", c)
        _, c = replay(cohort(1, names[0]), penalty=0)
        self.assertAlmostEqual(c["risk_only"], c["planned"], delta=1)

    def test_future_uses_only_past(self):
        future, _ = prepare(self.raw, plan="2026-03-02")
        self.assertTrue((future.previous_date < pd.Timestamp("2026-03-02")).all())
        self.assertFalse(future[FEATURES].isna().any().any())

    def test_pages_and_reliability(self):
        from fastapi.testclient import TestClient
        from app import app
        c = TestClient(app)
        for url in ["/", "/app", "/future"]:
            self.assertEqual(c.get(url).status_code, 200)
        self.assertEqual(c.get("/api/future?date=2020-01-01").status_code, 422)
        self.assertEqual(len(c.get("/api/future?date=2027-06-01").json()["rows"]), 48)
        lic = int(cohort(1, names[0]).license_.iloc[0])
        q = {"license_": lic, "month": 1, "model": names[0]}
        self.assertEqual(c.get("/report", params=q).status_code, 200)
        self.assertEqual(c.get("/api/reliability", params=q).status_code, 200)

    def test_history_matches_pipeline(self):
        for _, r in self.frame.sample(200, random_state=1).iterrows():
            for key, value in history(r.sequence).items():
                if key == "last_result":
                    self.assertEqual(r[key], value)
                else:
                    self.assertAlmostEqual(r[key], value)

    def test_combined_and_year(self):
        from fastapi.testclient import TestClient
        from app import app, test
        c = TestClient(app)
        r = test[test.month == 1].iloc[0]
        body = dict(model=names[0], month=1, license_=int(r.license_), risk=r.risk, sequence=r.sequence,
                    days_since=int(r.days_since), days_since_fail=int(r.days_since_fail))
        d = c.post("/api/all", json=body).json()
        probs = [v["prob"] for v in d["models"].values()]
        self.assertAlmostEqual(d["combined"]["prob"], sum(probs) / len(probs))
        self.assertAlmostEqual(d["combined"]["base"] + sum(d["combined"]["impact"].values()), d["combined"]["prob"])
        self.assertEqual(c.get("/api/year", params={"model": names[0]}).json()["slots"], 576)

    def test_any_year_plan(self):
        from fastapi.testclient import TestClient
        from app import app
        c = TestClient(app)
        d = c.get("/api/plan", params={"year": 2027, "month": 0}).json()
        self.assertEqual(d["summary"]["slots"], 576)
        self.assertEqual(len({r["license_"] for r in d["rows"]}), 576)
        self.assertNotIn("original", d["summary"])
        self.assertEqual(c.get("/api/plan", params={"year": 2026, "month": 0}).json()["summary"]["slots"], 528)
        m = c.get("/api/analytics", params={"model": "Combined", "year": 2026}).json()["matrix"]
        self.assertEqual(sum(map(sum, m)), 4086)

    def test_far_future_and_recorded_results(self):
        from fastapi.testclient import TestClient
        from app import app
        c = TestClient(app)
        for year, month in [(2026, 12), (2031, 5), (2050, 1)]:
            d = c.get("/api/plan", params={"year": year, "month": month}).json()
            self.assertTrue(d["forecast"])
            self.assertNotIn("failed", d["rows"][0])
        d = c.get("/api/plan", params={"year": 2026, "month": 3}).json()
        self.assertEqual(sum(r["failed"] for r in d["rows"]), d["summary"]["planned"])
        self.assertEqual(c.get("/api/plan", params={"year": 2024, "month": 1}).status_code, 422)
        self.assertGreater(c.get("/api/data").json()["total"], 30000)

    def test_invalid_history(self):
        with self.assertRaises(ValidationError):
            Scenario(model=names[0], month=2, license_=1, risk="Risk 1 (High)",
                     sequence="FP", days_since=200, days_since_fail=20)


if __name__ == "__main__":
    unittest.main(verbosity=2)
