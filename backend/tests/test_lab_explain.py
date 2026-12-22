# -*- coding: utf-8 -*-
"""Offline tests for SHAP-based explanation services (app.services.lab.explain).

    python -m unittest tests.test_lab_explain -v
"""
import math
import os
import sys
import unittest

_BACKEND_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _BACKEND_ROOT not in sys.path:
    sys.path.insert(0, _BACKEND_ROOT)

from app.services.lab import common
from app.services.lab import explain, quant_forecast as qf

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_lab_data import make_panel  # noqa: E402  (shared fixture)


class ExplainTestCase(unittest.TestCase):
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
    def test_explain_province_payload(self):
        out = explain.explain_province("440000", "pop_total", top_n=5)
        self.assertEqual(out["province_code"], "440000")
        self.assertEqual(out["province_name"], "广东")
        self.assertEqual(out["year"], 2024)               # last training row
        self.assertIsInstance(out["base_value"], float)
        self.assertEqual(out["disclaimer"], common.DISCLAIMER_CAUSAL)
        drivers = out["drivers"]
        self.assertEqual(len(drivers), 5)
        contribs = [d["contribution"] for d in drivers]
        # sorted by absolute contribution, descending
        self.assertEqual(contribs, sorted(contribs, key=abs, reverse=True))
        for d in drivers:
            self.assertNotEqual(d["label"], d["feature"])  # Chinese labels
            if d["feature_value"] is not None:
                self.assertFalse(math.isnan(d["feature_value"]))

    def test_explain_province_unknown(self):
        with self.assertRaises(ValueError):
            explain.explain_province("999999", "pop_total")
        with self.assertRaises(ValueError):
            explain.explain_province("440000", "not_a_target")

    def test_explain_province_unknown_model(self):
        with self.assertRaises(ValueError):
            explain.explain_province("440000", "pop_total",
                                     model="mystery_model")

    def test_explain_global_payload(self):
        out = explain.explain_global("gdp", top_n=4)
        self.assertGreater(out["n_samples"], 0)
        self.assertEqual(out["disclaimer"], common.DISCLAIMER_CAUSAL)
        imp = out["importance"]
        self.assertLessEqual(len(imp), 4)
        vals = [i["importance"] for i in imp]
        self.assertEqual(vals, sorted(vals, reverse=True))
        for i in imp:
            self.assertGreaterEqual(i["importance"], 0.0)
            self.assertNotEqual(i["label"], i["feature"])


if __name__ == "__main__":
    unittest.main()
