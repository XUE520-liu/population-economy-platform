# -*- coding: utf-8 -*-
"""Offline tests for the population/economy weather-signal service.

    python -m unittest tests.test_lab_signal -v
"""
import os
import sys
import unittest

import pandas as pd

_BACKEND_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _BACKEND_ROOT not in sys.path:
    sys.path.insert(0, _BACKEND_ROOT)

from app.services.lab import common, signal

COLS = ["pop_total", "gdp", "gdp_per_capita", "pop_urban_stock",
        "urban_rate", "birth_rate", "death_rate"]


def make_panel() -> pd.DataFrame:
    """Beijing: population shrinks after 2014 but economy still sunny.
    Heilongjiang: broad-based rainy. Guangdong: all sunny."""
    rows = []
    for j, y in enumerate(range(2000, 2026)):
        # ---- Beijing ----
        pop_bj = 2000 * (1.02 ** min(j, 14)) * (0.99 ** max(0, j - 14))
        gdp_bj = 3000 * (1.08 ** j)
        urban_bj = min(40.0 + 1.2 * j, 92.0)
        rows.append({"province_code": "110000", "province_name": "北京",
                     "year": y, "pop_total": round(pop_bj, 2),
                     "gdp": round(gdp_bj, 2),
                     "gdp_per_capita": round(gdp_bj * 4000 / pop_bj, 2),
                     "pop_urban_stock": round(pop_bj * urban_bj / 100.0, 2),
                     "urban_rate": round(urban_bj, 2),
                     "birth_rate": round(11.0 - 0.5 * j, 2),
                     "death_rate": round(5.0 + 0.3 * j, 2)})
        # ---- Heilongjiang (rainy demographic + cooling economy) ----
        pop_hl = 3800 * (0.99 ** j)
        gdp_hl = 2000 * (1.01 ** j)
        urban_hl = min(50.0 + 0.2 * j, 70.0)
        rows.append({"province_code": "230000", "province_name": "黑龙江",
                     "year": y, "pop_total": round(pop_hl, 2),
                     "gdp": round(gdp_hl, 2),
                     "gdp_per_capita": round(gdp_hl * 4000 / pop_hl, 2),
                     "pop_urban_stock": round(pop_hl * urban_hl / 100.0, 2),
                     "urban_rate": round(urban_hl, 2),
                     "birth_rate": round(10.0 - 2.0 * j, 2),
                     "death_rate": round(5.5 + 1.5 * j, 2)})
        # ---- Guangdong (all six sunny) ----
        pop_gd = 10000 * (1.01 ** j)
        gdp_gd = 10000 * (1.08 ** j)
        urban_gd = min(45.0 + 1.0 * j, 95.0)
        rows.append({"province_code": "440000", "province_name": "广东",
                     "year": y, "pop_total": round(pop_gd, 2),
                     "gdp": round(gdp_gd, 2),
                     "gdp_per_capita": round(gdp_gd * 4000 / pop_gd, 2),
                     "pop_urban_stock": round(pop_gd * urban_gd / 100.0, 2),
                     "urban_rate": round(urban_gd, 2),
                     "birth_rate": round(12.0 + 0.2 * j, 2),
                     "death_rate": round(5.0 - 0.2 * j, 2)})
    return pd.DataFrame(rows)


class SignalRuleTestCase(unittest.TestCase):
    def test_none_change(self):
        self.assertIsNone(signal._classify(None, "pop_total"))

    def test_pop_bands(self):
        self.assertEqual(signal._classify(0.06, "pop_total"), "sunny")
        self.assertEqual(signal._classify(0.05, "pop_total"), "sunny")
        self.assertEqual(signal._classify(0.0, "pop_total"), "cloudy")
        self.assertEqual(signal._classify(-0.05, "pop_total"), "cloudy")
        self.assertEqual(signal._classify(-0.06, "pop_total"), "rainy")

    def test_gdp_bands(self):
        self.assertEqual(signal._classify(5.0, "gdp"), "sunny")
        self.assertEqual(signal._classify(2.3, "gdp"), "cloudy")
        self.assertEqual(signal._classify(-1.0, "gdp"), "rainy")

    def test_death_rate_is_reverse(self):
        # falling/flat death rate is sunny
        self.assertEqual(signal._classify(-0.5, "death_rate"), "sunny")
        self.assertEqual(signal._classify(0.0, "death_rate"), "sunny")
        # moderate rise is cloudy, steep rise is rainy
        self.assertEqual(signal._classify(0.4, "death_rate"), "cloudy")
        self.assertEqual(signal._classify(1.0, "death_rate"), "cloudy")
        self.assertEqual(signal._classify(1.2, "death_rate"), "rainy")

    def test_birth_rate(self):
        self.assertEqual(signal._classify(0.3, "birth_rate"), "sunny")
        self.assertEqual(signal._classify(-0.4, "birth_rate"), "cloudy")
        self.assertEqual(signal._classify(-1.0, "birth_rate"), "cloudy")
        self.assertEqual(signal._classify(-1.4, "birth_rate"), "rainy")

    def test_overall_score(self):
        self.assertEqual(signal._overall(
            {k: "sunny" for k in signal.INDICATORS})["signal"], "sunny")
        self.assertEqual(signal._overall(
            {k: "rainy" for k in signal.INDICATORS})["signal"], "rainy")
        mixed = {k: "cloudy" for k in signal.INDICATORS}
        self.assertEqual(signal._overall(mixed)["signal"], "cloudy")
        self.assertEqual(signal._overall(mixed)["score"], 0)


class SignalPanelTestCase(unittest.TestCase):
    def setUp(self):
        self.panel = make_panel()
        self._orig = common.get_panel
        common.get_panel = lambda force=False: self.panel

    def tearDown(self):
        common.get_panel = self._orig

    def test_beijing_latest(self):
        d = signal.province_weather("110000", panel=self.panel)
        self.assertEqual(d["province_name"], "北京")
        self.assertEqual(d["year"], 2025)
        self.assertEqual(d["items"]["pop_total"]["signal"], "rainy")
        self.assertEqual(d["items"]["gdp"]["signal"], "sunny")
        self.assertEqual(d["items"]["gdp_per_capita"]["signal"], "sunny")
        self.assertEqual(d["items"]["urban_rate"]["signal"], "sunny")
        self.assertEqual(d["items"]["birth_rate"]["signal"], "cloudy")
        self.assertEqual(d["items"]["death_rate"]["signal"], "cloudy")
        self.assertGreaterEqual(d["overall"]["score"], 2)
        self.assertEqual(d["overall"]["signal"], "sunny")
        # change values present and bounded for every indicator
        for key in signal.INDICATORS:
            self.assertIsNotNone(d["items"][key]["change"], key)

    def test_heilongjiang_rainy_overall(self):
        d = signal.province_weather("230000", panel=self.panel)
        self.assertEqual(d["items"]["pop_total"]["signal"], "rainy")
        self.assertEqual(d["items"]["birth_rate"]["signal"], "rainy")
        self.assertEqual(d["items"]["death_rate"]["signal"], "rainy")
        self.assertLessEqual(d["overall"]["score"], -2)
        self.assertEqual(d["overall"]["signal"], "rainy")

    def test_historical_year(self):
        d = signal.province_weather("110000", year=2010, panel=self.panel)
        self.assertEqual(d["year"], 2010)
        self.assertEqual(d["items"]["pop_total"]["signal"], "sunny")
        # history reaches up to 2025 regardless of the viewed year
        self.assertEqual(d["series"][-1]["year"], 2025)

    def test_missing_inputs(self):
        self.assertIsNone(signal.province_weather("999999", panel=self.panel))
        self.assertIsNone(signal.national_weather(1999, panel=self.panel))

    def test_ranking_order_and_counts(self):
        r = signal.weather_ranking(panel=self.panel)
        self.assertEqual(r["n_total"], 3)
        self.assertEqual(r["provinces"][0]["province_name"], "黑龙江")
        self.assertEqual(r["provinces"][0]["overall"], "rainy")
        self.assertEqual(r["provinces"][-1]["province_name"], "广东")
        self.assertEqual(r["provinces"][-1]["overall"], "sunny")
        self.assertEqual(r["rainy"], 1)
        self.assertEqual(r["sunny"], 2)
        for p in r["provinces"]:
            self.assertEqual(set(p["signals"]), set(signal.INDICATORS))

    def test_national_structure(self):
        d = signal.national_weather(panel=self.panel)
        self.assertIn("31", d["scope"])
        self.assertEqual(len(d["items"]), 6)
        years = [r["year"] for r in d["series"]]
        self.assertEqual(years[0], 2000)
        self.assertEqual(years[-1], 2025)
        # first year has no prior-year change -> None signals
        self.assertTrue(all(s is None for s in
                            d["series"][0]["signals"].values()))

    def test_meta(self):
        m = signal.meta()
        self.assertEqual(m["indicator_order"], list(signal.INDICATORS))
        for key in signal.INDICATORS:
            self.assertIn("rule", m["indicators"][key])
        for s in signal.SIGNALS:
            self.assertIn("color", m["signals"][s])


if __name__ == "__main__":
    unittest.main()
