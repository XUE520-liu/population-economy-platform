# -*- coding: utf-8 -*-
"""Offline tests for the age-structure time machine service.

    python -m unittest tests.test_lab_age -v
"""
import os
import sys
import unittest

import pandas as pd

_BACKEND_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _BACKEND_ROOT not in sys.path:
    sys.path.insert(0, _BACKEND_ROOT)

from app.services.lab import age, common

PROVINCES = [("110000", "北京"), ("540000", "西藏")]
AGE_COLS = ["pop_sample_total", "pop_age_0_14", "pop_age_15_64",
            "pop_age_65_plus", "dep_total", "dep_youth", "dep_old"]


def make_panel() -> pd.DataFrame:
    """Beijing ages from 6% to 21% 65+ (crosses all thresholds); Tibet
    stays young at 5%. Age columns only exist from 2002 onward."""
    rows = []
    for code, name in PROVINCES:
        for y in range(2000, 2025):
            row = {"province_code": code, "province_name": name, "year": y}
            for c in AGE_COLS:
                row[c] = None
            # 2010 census year: no routine sample survey (gap, like reality)
            if y >= 2002 and y != 2010:
                j = y - 2002
                if code == "110000":
                    s65 = 6.0 + 15.0 * j / 22.0          # 6% -> 21%
                    s014 = 20.0 - 5.0 * j / 22.0         # 20% -> 15%
                else:
                    s65 = 5.0
                    s014 = 28.0
                s1564 = 100.0 - s65 - s014
                total = 10000
                row["pop_sample_total"] = total
                row["pop_age_0_14"] = round(total * s014 / 100.0)
                row["pop_age_15_64"] = round(total * s1564 / 100.0)
                row["pop_age_65_plus"] = round(total * s65 / 100.0)
                row["dep_youth"] = round(s014 / s1564 * 100.0, 1)
                row["dep_old"] = round(s65 / s1564 * 100.0, 1)
                row["dep_total"] = round(
                    (s014 + s65) / s1564 * 100.0, 1)
            rows.append(row)
    return pd.DataFrame(rows)


class AgeTestCase(unittest.TestCase):
    def setUp(self):
        self.panel = make_panel()
        self._orig = common.get_panel
        common.get_panel = lambda force=False: self.panel

    def tearDown(self):
        common.get_panel = self._orig

    def test_stage_thresholds(self):
        self.assertEqual(age.stage_of(None), None)
        self.assertEqual(age.stage_of(6.99), "young")
        self.assertEqual(age.stage_of(7.0), "aging")
        self.assertEqual(age.stage_of(13.99), "aging")
        self.assertEqual(age.stage_of(14.0), "aged")
        self.assertEqual(age.stage_of(19.99), "aged")
        self.assertEqual(age.stage_of(20.0), "super_aged")

    def test_series_shares_derive_and_cover(self):
        data = age.age_series("110000", panel=self.panel, census=False)
        self.assertEqual(data["province_name"], "北京")
        self.assertEqual(data["start_year"], 2002)   # 2000/01 dropped
        self.assertEqual(data["end_year"], 2024)
        # 23 calendar positions, 2010 inserted as null placeholder
        self.assertEqual(len(data["series"]), 23)
        self.assertEqual(len(data["available_years"]), 22)
        self.assertEqual(data["gap_years"], [2010])
        gap = next(r for r in data["series"] if r["year"] == 2010)
        self.assertIsNone(gap["share_65_plus"])
        self.assertIsNone(gap["aging_stage"])
        self.assertTrue(gap["is_gap"])
        first = data["series"][0]
        self.assertFalse(first["is_gap"])
        self.assertAlmostEqual(first["share_65_plus"], 6.0, places=1)
        # shares sum to 100 within rounding tolerance (real years only)
        for rec in data["series"]:
            if rec["share_0_14"] is None:
                continue
            total = (rec["share_0_14"] + rec["share_15_64"]
                     + rec["share_65_plus"])
            self.assertAlmostEqual(total, 100.0, delta=0.1)
        # 1% survey years flagged; census gap carries no survey flag
        flags = {rec["year"]: rec["sample_survey_pct"]
                 for rec in data["series"]}
        self.assertEqual(flags[2005], 1.0)
        self.assertEqual(flags[2015], 1.0)
        self.assertEqual(flags[2010], None)
        self.assertEqual(flags[2009], 0.1)

    def test_milestones_and_latest_stage(self):
        data = age.age_series("110000", panel=self.panel, census=False)
        m = data["milestones"]
        # s65 = 6 + 15*j/22; >=7 when j>=2 (2004); >=14 j>=12 (2014); 20 j>=21 (2023)
        self.assertEqual(m["first_aging_year"], 2004)
        self.assertEqual(m["first_aged_year"], 2014)
        self.assertEqual(m["first_super_aged_year"], 2023)
        self.assertEqual(data["latest"]["aging_stage"], "super_aged")
        self.assertEqual(data["latest"]["aging_stage_label"], "超老龄社会")
        # Tibet never crosses 7%
        tb = age.age_series("540000", panel=self.panel, census=False)
        self.assertEqual(tb["milestones"]["first_aging_year"], None)
        self.assertEqual(tb["latest"]["aging_stage"], "young")

    def test_snapshot_ranked(self):
        snap = age.age_snapshot(2024, panel=self.panel, census=False)
        self.assertEqual(snap["year"], 2024)
        self.assertEqual(len(snap["provinces"]), 2)
        self.assertEqual(snap["provinces"][0]["province_code"], "110000")
        self.assertEqual(snap["provinces"][0]["rank_65_plus"], 1)
        self.assertEqual(snap["provinces"][1]["rank_65_plus"], 2)

    def test_snapshot_empty_year(self):
        self.assertEqual(age.age_snapshot(2001, panel=self.panel,
                                          census=False)["provinces"], [])
        # census gap year with overlay disabled: no cross section available
        self.assertEqual(age.age_snapshot(2010, panel=self.panel,
                                          census=False)["provinces"], [])

    def test_snapshot_census_gap_flag(self):
        # overlay disabled -> 2010 is an in-range census hole: flagged
        # explicitly (not an error), while a year before coverage starts
        # is simply empty.
        gap = age.age_snapshot(2010, panel=self.panel, census=False)
        self.assertTrue(gap["gap"])
        self.assertEqual(gap["provinces"], [])
        self.assertIn("普查", gap["gap_reason"])
        before = age.age_snapshot(2001, panel=self.panel, census=False)
        self.assertFalse(before["gap"])
        self.assertIsNone(before["gap_reason"])
        real = age.age_snapshot(2024, panel=self.panel, census=False)
        self.assertFalse(real["gap"])

    def test_series_missing_province(self):
        self.assertIsNone(age.age_series("999999", panel=self.panel,
                                         census=False))

    def test_meta(self):
        m = age.meta(panel=self.panel, census=False)
        self.assertEqual([s["key"] for s in m["stages"]],
                         ["young", "aging", "aged", "super_aged"])
        self.assertEqual(m["start_year"], 2002)
        self.assertEqual(m["end_year"], 2024)
        self.assertEqual(m["gap_years"], [2010])
        self.assertEqual(len(m["available_years"]), 22)
        self.assertIn("抽样", m["caliber_note"])
        self.assertIsNone(m["census_note"])
        self.assertEqual(m["census_sources"], [])
        self.assertEqual(m["census_years"], [])

    def test_official_ratios_passthrough(self):
        data = age.age_series("540000", start=2024, end=2024,
                              panel=self.panel, census=False)
        rec = data["series"][0]
        # s65=5, s014=28, s1564=67 -> old ratio 7.46, youth 41.79
        self.assertAlmostEqual(rec["dep_old"], 7.5, places=1)
        self.assertAlmostEqual(rec["dep_youth"], 41.8, places=1)


FAKE_CENSUS_ROW = {
    "year": 2010, "province_code": "110000", "province_name": "北京",
    "share_0_14": 8.6, "share_15_64": 82.7, "share_65_plus": 8.7,
    "dep_total": 20.9, "dep_youth": 10.4, "dep_old": 10.5,
    "census_round": "sixth",
    "round_label": "第六次全国人口普查（2010年）",
    "dependency_source": "official_published",
}
FAKE_CENSUS_TB = {
    **FAKE_CENSUS_ROW, "province_code": "540000", "province_name": "西藏",
    "share_0_14": 24.0, "share_15_64": 70.0, "share_65_plus": 6.0,
    "dep_total": 42.9, "dep_youth": 34.3, "dep_old": 8.6,
    "dependency_source": "computed_from_census_bands",
}


class CensusOverlayTestCase(unittest.TestCase):
    """Census-year overlay enabled via a faked census_age module."""

    def setUp(self):
        self.panel = make_panel()
        self._orig_panel = common.get_panel
        common.get_panel = lambda force=False: self.panel
        ca = age.census_age
        self._orig = {k: getattr(ca, k) for k in (
            "available", "is_census_year", "years",
            "province_row", "province_rows", "snapshot", "sources")}
        ca.available = lambda: True
        ca.is_census_year = lambda y: int(y) == 2010
        ca.years = lambda: [2010]
        ca.province_row = lambda code, y: (
            dict(FAKE_CENSUS_ROW)
            if str(code) == "110000" and int(y) == 2010 else None)
        ca.province_rows = lambda code: (
            [dict(FAKE_CENSUS_ROW)] if str(code) == "110000" else [])
        ca.snapshot = lambda y: [dict(FAKE_CENSUS_ROW), dict(FAKE_CENSUS_TB)]
        ca.sources = lambda: [{
            "year": 2010, "census_round": "sixth",
            "round_label": "第六次全国人口普查（2010年）",
            "table": "3-3 各地区人口年龄构成和抚养比",
            "dependency_source": "official_published",
            "url": "https://www.stats.gov.cn/sj/pcsj/rkpc/6rp/excel/A0303.xls",
        }]

    def tearDown(self):
        common.get_panel = self._orig_panel
        ca = age.census_age
        for k, v in self._orig.items():
            setattr(ca, k, v)

    def test_census_overlay_series(self):
        data = age.age_series("110000", panel=self.panel)  # census on
        self.assertEqual(data["gap_years"], [])
        self.assertEqual(data["census_years"], [2010])
        self.assertEqual(len(data["available_years"]), 23)
        self.assertEqual(len(data["series"]), 23)
        rec = next(r for r in data["series"] if r["year"] == 2010)
        self.assertFalse(rec["is_gap"])
        self.assertEqual(rec["data_basis"], "census")
        self.assertEqual(rec["census_round"], "sixth")
        self.assertEqual(rec["census_round_label"],
                         "第六次全国人口普查（2010年）")
        self.assertAlmostEqual(rec["share_65_plus"], 8.7, places=2)
        self.assertEqual(rec["aging_stage"], "aging")
        self.assertIsNone(rec["sample_survey_pct"])
        self.assertEqual(rec["dependency_source"], "official_published")
        # survey years keep their survey tag
        r09 = next(r for r in data["series"] if r["year"] == 2009)
        self.assertEqual(r09["data_basis"], "sample_survey")
        # milestones unaffected: survey already crossed 7% in 2004
        self.assertEqual(data["milestones"]["first_aging_year"], 2004)

    def test_census_overlay_snapshot(self):
        snap = age.age_snapshot(2010, panel=self.panel)
        self.assertFalse(snap["gap"])
        self.assertIsNone(snap["gap_reason"])
        self.assertEqual(snap["data_basis"], "census")
        self.assertEqual(snap["census_round"], "sixth")
        self.assertEqual(snap["census_round_label"],
                         "第六次全国人口普查（2010年）")
        self.assertEqual(len(snap["provinces"]), 2)
        top = snap["provinces"][0]
        self.assertEqual(top["province_code"], "110000")
        self.assertEqual(top["rank_65_plus"], 1)
        self.assertEqual(top["data_basis"], "census")
        self.assertEqual(snap["provinces"][1]["rank_65_plus"], 2)

    def test_census_meta_fields(self):
        m = age.meta(panel=self.panel)
        self.assertEqual(m["census_years"], [2010])
        self.assertEqual(m["gap_years"], [])
        self.assertEqual(len(m["available_years"]), 23)
        self.assertIn("普查", m["census_note"])
        self.assertEqual(len(m["census_sources"]), 1)
        self.assertEqual(m["census_sources"][0]["census_round"], "sixth")

    def test_unknown_province_still_none(self):
        # overlay enabled but the province has no census rows either
        self.assertIsNone(age.age_series("999999", panel=self.panel))


if __name__ == "__main__":
    unittest.main()
