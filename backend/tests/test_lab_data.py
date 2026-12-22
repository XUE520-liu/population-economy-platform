# -*- coding: utf-8 -*-
"""Offline tests for City Future Lab data services (app.services.lab.common).

All tests run against a synthetic in-memory province-year panel; no DuckDB
file or network access is needed::

    python -m unittest tests.test_lab_data -v
"""
import os
import sys
import unittest

import numpy as np
import pandas as pd

_BACKEND_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _BACKEND_ROOT not in sys.path:
    sys.path.insert(0, _BACKEND_ROOT)

from app.services.lab import common


INDS = ["gdp", "gdp_per_capita", "pop_total", "pop_urban_stock",
        "birth_rate", "death_rate"]
PROVINCES = [("110000", "北京"), ("440000", "广东"),
             ("230000", "黑龙江"), ("540000", "西藏")]


def make_panel() -> pd.DataFrame:
    """4 provinces x 25 years with smooth deterministic paths.

    birth_rate intentionally ends in 2023 (one year behind the rest) so the
    per-indicator latest-year logic in ``profile`` is exercised.
    """
    years = list(range(2000, 2025))
    rows = []
    for i, (code, name) in enumerate(PROVINCES):
        scale = [5000, 12000, 4000, 300][i]          # 万人
        rich = [1.0, 0.8, 0.4, 0.3][i]               # 万元/人
        for j, y in enumerate(years):
            pop = scale * (1.005 + 0.001 * i) ** j
            urban = pop * (0.4 + 0.012 * j)
            gdp = pop * rich * (1.08 - 0.002 * i) ** j
            row = {
                "province_code": code, "province_name": name, "year": y,
                "gdp": round(gdp, 2),
                "gdp_per_capita": round(gdp / pop * 1e4, 1),
                "pop_total": round(pop, 2),
                "pop_urban_stock": round(urban, 2),
                "urban_rate": round(urban / pop * 100.0, 4),
                "birth_rate": None if y > 2023 else round(14.0 - 0.2 * j + i, 2),
                "death_rate": round(6.0 + 0.05 * j + 0.5 * i, 2),
            }
            rows.append(row)
    return pd.DataFrame(rows)


class LabDataTestCase(unittest.TestCase):
    def setUp(self):
        self.panel = make_panel()
        self._orig_get_panel = common.get_panel
        common.get_panel = lambda force=False: self.panel

    def tearDown(self):
        common.get_panel = self._orig_get_panel

    # ------------------------------------------------------------------ #
    def test_available_indicators_lists_all_present(self):
        out = common.available_indicators(self.panel)
        keys = [o["key"] for o in out]
        self.assertEqual(keys, common.LAB_INDICATORS)
        pop = next(o for o in out if o["key"] == "pop_total")
        self.assertEqual(pop["start_year"], 2000)
        self.assertEqual(pop["end_year"], 2024)
        self.assertEqual(pop["n_provinces"], 4)
        birth = next(o for o in out if o["key"] == "birth_rate")
        self.assertEqual(birth["end_year"], 2023)

    def test_list_provinces(self):
        rows = common.list_provinces(self.panel)
        codes = [r["code"] for r in rows]
        self.assertEqual(sorted(codes), sorted(c for c, _ in PROVINCES))
        gd = next(r for r in rows if r["code"] == "440000")
        self.assertEqual(gd["name"], "广东")
        self.assertIn("gdp", gd["indicators"])

    def test_province_series_filters_and_nulls(self):
        s = common.province_series(
            "440000", indicators=["gdp", "birth_rate"],
            start=2022, end=2024, panel=self.panel)
        self.assertEqual([r["year"] for r in s], [2022, 2023, 2024])
        self.assertIsNone(s[-1]["birth_rate"])           # 2024 missing
        self.assertIsNotNone(s[0]["birth_rate"])
        self.assertEqual(s[0]["gdp"], self.panel.query(
            "province_code=='440000' and year==2022").iloc[0]["gdp"])

    def test_province_series_unknown_indicator_ignored(self):
        s = common.province_series(
            "440000", indicators=["gdp", "not_an_indicator"],
            panel=self.panel)
        self.assertTrue(all("not_an_indicator" not in r for r in s))

    def test_snapshot_yoy(self):
        snap = common.snapshot(2024, panel=self.panel)
        self.assertEqual(snap["year"], 2024)
        gd = next(p for p in snap["provinces"]
                  if p["province_code"] == "440000")
        gdp_item = next(i for i in gd["values"] if i["indicator"] == "gdp")
        g24 = self.panel.query("province_code=='440000' and year==2024")[
            "gdp"].iloc[0]
        g23 = self.panel.query("province_code=='440000' and year==2023")[
            "gdp"].iloc[0]
        self.assertAlmostEqual(gdp_item["value"], round(float(g24), 4))
        self.assertAlmostEqual(
            gdp_item["yoy_pct"],
            round((float(g24) - float(g23)) / abs(float(g23)) * 100, 2))
        # birth_rate has no 2024 data -> absent from that year's snapshot
        self.assertFalse(
            any(i["indicator"] == "birth_rate" for i in gd["values"]))

    def test_snapshot_empty_year(self):
        snap = common.snapshot(1999, panel=self.panel)
        self.assertEqual(snap["provinces"], [])

    def test_profile_per_indicator_latest_years(self):
        p = common.profile("440000", panel=self.panel)
        self.assertEqual(p["province_name"], "广东")
        self.assertEqual(p["latest_years"]["gdp"], 2024)
        self.assertEqual(p["latest_years"]["birth_rate"], 2023)
        self.assertAlmostEqual(
            p["latest_values"]["urban_rate"],
            round(p["latest_values"]["pop_urban_stock"]
                  / p["latest_values"]["pop_total"] * 100, 4), places=2)

    def test_profile_rank_and_radar(self):
        p = common.profile("440000", panel=self.panel)
        gd_gdp = self.panel[self.panel["year"] == p["latest_years"]["gdp"]]
        best = gd_gdp.sort_values("gdp").iloc[-1]["province_code"]
        self.assertEqual(best, "440000")                  # fixture: 广东 GDP 最大
        self.assertEqual(p["rank"]["gdp"]["rank"], 1)
        radar_keys = {r["indicator"] for r in p["radar"]}
        self.assertIn("gdp", radar_keys)
        for r in p["radar"]:
            self.assertGreaterEqual(r["score"], 0.0)
            self.assertLessEqual(r["score"], 100.0)
        # death_rate lower is better; fixture 北京 (i=0) lowest, 广东 second
        self.assertEqual(p["rank"]["death_rate"]["rank"], 2)

    def test_profile_rank_bounds_all_provinces(self):
        for code, _ in PROVINCES:
            p = common.profile(code, panel=self.panel)
            for key, r in p["rank"].items():
                self.assertGreaterEqual(r["rank"], 1)
                self.assertLessEqual(r["rank"], r["of"])

    def test_profile_rank_not_inflated_by_rounding(self):
        """A long-decimal value must not outrank itself after rounding.

        Regression: latest_values were rounded to 4 decimals while the
        rank cross-section kept full precision, so a province whose raw
        value was 33.3333333333 counted its own (rounded to 33.3333) row
        as "greater than itself" and got rank > of.
        """
        panel = make_panel()
        mask = (panel["province_code"] == "540000") & (panel["year"] == 2024)
        self.assertTrue(mask.any())
        panel.loc[mask, "urban_rate"] = 33.3333333333
        p = common.profile("540000", panel=panel)
        r = p["rank"]["urban_rate"]
        self.assertEqual(r["of"], 4)
        self.assertEqual(r["rank"], 4)          # lowest -> last place, not of+1

    def test_profile_unknown_province_returns_none(self):
        self.assertIsNone(common.profile("999999", panel=self.panel))

    def test_profile_history_covers_all_years(self):
        p = common.profile("110000", panel=self.panel)
        years = [h["year"] for h in p["history"]]
        self.assertEqual(years, list(range(2000, 2025)))


if __name__ == "__main__":
    unittest.main()
