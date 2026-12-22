# -*- coding: utf-8 -*-
"""Offline tests for the City Future Lab forecasting service.

Runs the XGBoost quantile forecaster on a small synthetic panel; the trend
is deliberately simple (constant growth) so predictions can be sanity-bound
without pinning exact numbers::

    python -m unittest tests.test_lab_forecast -v
"""
import os
import sys
import unittest

import pandas as pd

_BACKEND_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _BACKEND_ROOT not in sys.path:
    sys.path.insert(0, _BACKEND_ROOT)

from app.services.lab import common
from app.services.lab import quant_forecast as qf

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_lab_data import make_panel  # noqa: E402  (shared fixture)


class ForecastTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.panel = make_panel()
        cls._orig_get_panel = common.get_panel
        common.get_panel = lambda force=False: cls.panel

    @classmethod
    def tearDownClass(cls):
        common.get_panel = cls._orig_get_panel

    def setUp(self):
        qf._arts_cache.clear()

    # ------------------------------------------------------------------ #
    def test_run_forecast_shape_and_years(self):
        out = qf.run_forecast("440000", "pop_total", horizon=5)
        self.assertEqual(out["target"], "pop_total")
        self.assertEqual(out["base_year"], 2024)
        self.assertIn(common.DISCLAIMER_FORECAST, out["disclaimer"])
        series = out["series"]
        self.assertEqual([r["year"] for r in series],
                         [2025, 2026, 2027, 2028, 2029])
        for r in series:
            self.assertLessEqual(r["p10"], r["p50"])
            self.assertLessEqual(r["p50"], r["p90"])

    def test_band_widens_with_horizon(self):
        series = qf.run_forecast("440000", "gdp", horizon=5)["series"]
        widths = [r["p90"] - r["p10"] for r in series]
        for a, b in zip(widths, widths[1:]):
            self.assertGreater(b, a)

    def test_prediction_sanity_near_last_value(self):
        last = float(self.panel.query("province_code=='440000'")
                      .sort_values("year").iloc[-1]["pop_total"])
        p50 = qf.run_forecast("440000", "pop_total", horizon=1)["series"][0]["p50"]
        self.assertLess(p50, last * 1.15)
        self.assertGreater(p50, last * 0.85)

    def test_horizon_clamped(self):
        out = qf.run_forecast("440000", "pop_total", horizon=99)
        self.assertEqual(len(out["series"]), qf.HORIZON_MAX)

    def test_scenario_stock_delta_raises_and_compounds(self):
        base = qf.run_forecast("440000", "pop_total", 3)["series"]
        boost = qf.run_forecast("440000", "pop_total", 3,
                                {"pop_total": 1.0})["series"]
        for b, s in zip(base, boost):
            self.assertGreater(s["p50"], b["p50"])
            # the +1pp growth boost must compound relative to base
            self.assertGreater(
                s["p50"] / b["p50"],
                boost[0]["p50"] / base[0]["p50"] * 0.999)

    def test_scenario_rate_delta_shifts_level(self):
        base = qf.run_forecast("440000", "birth_rate", 2)["series"]
        up = qf.run_forecast("440000", "birth_rate", 2,
                             {"birth_rate": 2.0})["series"]
        self.assertAlmostEqual(up[0]["p50"] - base[0]["p50"], 2.0, places=3)

    def test_unknown_provinces_and_targets(self):
        with self.assertRaises(ValueError):
            qf.run_forecast("999999", "pop_total", 1)
        with self.assertRaises(ValueError):
            qf.run_forecast("440000", "not_a_target", 1)

    def test_unknown_model_rejected(self):
        with self.assertRaises(ValueError):
            qf.create_forecaster("transformer_xtreme")

    def test_backtest_recorded(self):
        arts = qf.get_artifacts("gdp")
        bt = arts.backtest
        self.assertIn("years", bt)
        self.assertIn("coverage_p10_p90", bt)
        self.assertGreater(bt["n_test"], 0)
        self.assertLessEqual(bt["coverage_p10_p90"], 1.0)

    def test_artifact_cache_reused(self):
        a1 = qf.get_artifacts("gdp")
        a2 = qf.get_artifacts("gdp")
        self.assertIs(a1, a2)

    def test_feature_label_chinese(self):
        self.assertEqual(qf.feature_label("year_norm"), "时间趋势")
        self.assertEqual(qf.feature_label("pop_total_lag1"), "上一年常住人口")
        self.assertEqual(qf.feature_label("gdp_roll3"), "GDP三年均值")
        self.assertEqual(qf.feature_label("totally_unknown"), "totally_unknown")


if __name__ == "__main__":
    unittest.main()
