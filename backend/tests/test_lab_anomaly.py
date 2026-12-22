# -*- coding: utf-8 -*-
"""Offline tests for the population contraction service.

    python -m unittest tests.test_lab_anomaly -v
"""
import os
import sys
import unittest

import pandas as pd

_BACKEND_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _BACKEND_ROOT not in sys.path:
    sys.path.insert(0, _BACKEND_ROOT)

from app.services.lab import anomaly, common


def make_panel() -> pd.DataFrame:
    """Beijing peaks in 2014 then declines 10 years; Heilongjiang peaks in
    2010 then declines; Guangdong/Tibet keep growing."""
    rows = []
    paths = {
        "110000": ("北京", lambda j: 2000 + 30 * j if j <= 14
                   else 2420 - 20 * (j - 14)),
        "230000": ("黑龙江", lambda j: 3800 + 5 * j if j <= 10
                   else 3850 - 8 * (j - 10)),
        "440000": ("广东", lambda j: 10000 + 100 * j),
        "540000": ("西藏", lambda j: round(300 * (1.01 ** j), 2)),
    }
    for code, (name, f) in paths.items():
        for j, y in enumerate(range(2000, 2025)):
            rows.append({"province_code": code, "province_name": name,
                         "year": y, "pop_total": round(f(j), 2)})
    return pd.DataFrame(rows)


class AnomalyTestCase(unittest.TestCase):
    def setUp(self):
        self.panel = make_panel()
        self._orig = common.get_panel
        common.get_panel = lambda force=False: self.panel

    def tearDown(self):
        common.get_panel = self._orig

    def test_status_thresholds(self):
        self.assertEqual(anomaly._status_of(None), None)
        self.assertEqual(anomaly._status_of(-0.1), "shrinking")
        self.assertEqual(anomaly._status_of(0.03), "plateau")
        self.assertEqual(anomaly._status_of(-0.04), "plateau")
        self.assertEqual(anomaly._status_of(0.2), "growing")

    def test_beijing_peak_and_streak(self):
        d = anomaly.province_detail("110000", panel=self.panel)
        self.assertEqual(d["province_name"], "北京")
        self.assertEqual(d["peak_year"], 2014)
        self.assertEqual(d["peak_value"], 2420.0)
        self.assertEqual(d["first_decline_year"], 2015)
        self.assertEqual(d["decline_streak"], 10)
        self.assertEqual(d["streak_start"], 2015)
        self.assertEqual(d["latest_year"], 2024)
        self.assertEqual(d["status"], "shrinking")
        self.assertAlmostEqual(d["drawdown_pct"], -8.26, places=1)
        self.assertAlmostEqual(d["change_5y_pct"], -4.31, places=1)
        self.assertIn(2020, d["decline_years"])
        self.assertNotIn(2014, d["decline_years"])

    def test_growing_province(self):
        d = anomaly.province_detail("440000", panel=self.panel)
        self.assertEqual(d["status"], "growing")
        self.assertEqual(d["decline_streak"], 0)
        self.assertIsNone(d["first_decline_year"])
        self.assertIsNone(d["streak_start"])
        self.assertAlmostEqual(d["drawdown_pct"], 0.0, places=6)

    def test_ranking_order_and_counts(self):
        r = anomaly.contraction_ranking(panel=self.panel)
        self.assertEqual(r["n_total"], 4)
        self.assertEqual(r["n_shrinking"], 2)
        self.assertEqual(r["shrinking_codes"], ["110000", "230000"])
        self.assertEqual(r["provinces"][0]["province_code"], "110000")
        self.assertEqual(r["provinces"][0]["rank"], 1)
        self.assertEqual(r["provinces"][-1]["status"], "growing")

    def test_ranking_at_past_year(self):
        # 2009: every province was still growing
        r = anomaly.contraction_ranking(2009, panel=self.panel)
        self.assertEqual(r["n_shrinking"], 0)
        bj = next(p for p in r["provinces"] if p["province_code"] == "110000")
        self.assertEqual(bj["year"], 2009)
        self.assertEqual(bj["first_decline_year"], None)
        # 2016 view: Beijing streak is exactly 2 (2015, 2016)
        r2 = anomaly.contraction_ranking(2016, panel=self.panel)
        bj2 = next(p for p in r2["provinces"] if p["province_code"] == "110000")
        self.assertEqual(bj2["decline_streak"], 2)

    def test_national_aggregate(self):
        n = anomaly.national_aggregate(panel=self.panel)
        self.assertEqual(len(n["series"]), 25)
        self.assertIn("31", n["scope"])
        total_2024 = next(r for r in n["series"] if r["year"] == 2024)
        self.assertAlmostEqual(total_2024["value"], 18738.92, places=0)

    def test_missing_province(self):
        self.assertIsNone(anomaly.province_detail("999999", panel=self.panel))

    def test_meta(self):
        m = anomaly.meta()
        self.assertEqual([s["key"] for s in m["statuses"]],
                         ["shrinking", "plateau", "growing"])
        self.assertIn("省级", m["caliber_note"])
        self.assertIn("不", m["caliber_note"])   # no county claims


if __name__ == "__main__":
    unittest.main()
