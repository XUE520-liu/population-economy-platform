# -*- coding: utf-8 -*-
"""Offline tests for the automatic data download & update module.

Run from backend/::

    python -m unittest tests.test_data_update -v
    python scripts/update_data.py --selftest

Everything runs against a temp DATA_UPDATE_DIR; no external network is used
(NBS payloads are synthesised, gridded rasters are generated locally, HTTP
retry is verified against a loop-back server).
"""
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

import numpy as np
import pandas as pd

_BACKEND_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _BACKEND_ROOT not in sys.path:
    sys.path.insert(0, _BACKEND_ROOT)

from app.services.data_update import config as du_config
from app.services.data_update import (
    canonical, fusion, quality, scheduler, storage,
)
from app.services.data_update.http_client import HttpClient, SourceBlockedError
from app.services.data_update.journal import utc_now_iso
from app.services.data_update.models import DatasetSpec, NormalizedRecord, RawRecord
from app.services.data_update.pipeline import DataUpdatePipeline
from app.services.data_update.sources import register_source
from app.services.data_update.sources.nbs import NBSSource
from app.services.data_update.sources.nbs_dg import NBSNewPortalSource


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
class TempEnvTestCase(unittest.TestCase):
    # 这些模块级配置会被改写，tearDown 必须还原：
    # 否则临时目录删除后，lab 等按 du_config.DUCKDB_PATH 连接的模块会 500。
    _TEMP_ATTRS = (
        "DATA_UPDATE_DIR", "RAW_DIR", "INBOX_DIR", "INBOX_PROCESSED_DIR",
        "GRID_DIR", "CONFIG_DIR", "PARQUET_DIR", "BRONZE_PARQUET_DIR",
        "SILVER_PARQUET_DIR", "FEATURE_STORE_DIR", "REPORT_DIR", "MODEL_DIR",
        "DUCKDB_PATH", "JOURNAL_JSONL", "PROVINCE_BOUNDARY_FILE",
        "GRID_BASE_URL", "RANKER_BACKEND", "QA_MODEL_BACKEND",
    )

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="du_test_")
        self._saved_config = {
            attr: getattr(du_config, attr, None) for attr in self._TEMP_ATTRS
        }
        dirs = {
            "DATA_UPDATE_DIR": "data_update",
            "RAW_DIR": "data_update/raw",
            "INBOX_DIR": "data_update/inbox",
            "INBOX_PROCESSED_DIR": "data_update/inbox/processed",
            "GRID_DIR": "data_update/grid",
            "CONFIG_DIR": "data_update/config",
            "PARQUET_DIR": "data_update/parquet",
            "BRONZE_PARQUET_DIR": "data_update/parquet/bronze",
            "SILVER_PARQUET_DIR": "data_update/parquet/silver",
            "FEATURE_STORE_DIR": "data_update/feature_store",
            "REPORT_DIR": "data_update/reports",
            "MODEL_DIR": "model_cache/data_update",
        }
        for attr, rel in dirs.items():
            setattr(du_config, attr, os.path.join(self.tmp, rel.replace("/", os.sep)))
            os.makedirs(getattr(du_config, attr), exist_ok=True)
        du_config.DUCKDB_PATH = os.path.join(self.tmp, "panel.duckdb")
        du_config.JOURNAL_JSONL = os.path.join(self.tmp, "journal.jsonl")
        du_config.PROVINCE_BOUNDARY_FILE = os.path.join(
            du_config.CONFIG_DIR, "china_provinces.geojson")
        du_config.GRID_BASE_URL = ""
        du_config.RANKER_BACKEND = "heuristic"
        du_config.QA_MODEL_BACKEND = "rules"
        storage.init_db()

    def tearDown(self):
        for attr, value in self._saved_config.items():
            setattr(du_config, attr, value)
        shutil.rmtree(self.tmp, ignore_errors=True)


def norm_record(source="nbs", code="110000", name="北京", indicator="gdp",
                year=2023, value=40000.0, unit="亿元", caliber="现价GDP",
                dataset_key=None, batch="b1", content_hash="h1") -> NormalizedRecord:
    return NormalizedRecord(
        source=source, dataset_key=dataset_key or f"{source}_{indicator}",
        province_code=code, province_name=name, indicator=indicator,
        year=year, value=value, unit=unit, caliber=caliber,
        fetched_at=utc_now_iso(), content_hash=content_hash)


# --------------------------------------------------------------------------- #
# 1. Canonical dictionaries
# --------------------------------------------------------------------------- #
class CanonicalTests(unittest.TestCase):
    def test_province_aliases(self):
        cases = {
            "北京市": "110000", "北京": "110000", "Beijing": "110000",
            "广西省": "450000", "广西壮族自治区": "450000",
            "内蒙古": "150000", "西藏": "540000", "新疆": "650000",
        }
        for raw, code in cases.items():
            got_code, got_name = canonical.normalize_province(raw)
            self.assertEqual(got_code, code, raw)
            self.assertTrue(got_name)
        code, _ = canonical.normalize_province("火星省")
        self.assertIsNone(code)

    def test_unit_conversion(self):
        v, unit = canonical.convert_unit(1_000_000, "gdp", "万元")
        self.assertAlmostEqual(v, 100.0)             # 万元 -> 亿元
        self.assertEqual(unit, "亿元")
        v, _ = canonical.convert_unit(10_000, "pop_total", "人")
        self.assertAlmostEqual(v, 1.0)              # 人 -> 万人
        v, _ = canonical.convert_unit(1.2, "pop_total", "亿人")
        self.assertAlmostEqual(v, 12000.0)
        v2, _ = canonical.convert_unit(1.0, "gdp", "立方米")
        self.assertIsNone(v2)

    def test_year_and_indicator(self):
        self.assertEqual(canonical.parse_year("2023年"), 2023)
        self.assertEqual(canonical.parse_year("YR2019"), 2019)
        self.assertIsNone(canonical.parse_year("1800"))
        self.assertEqual(canonical.normalize_indicator("人均GDP"),
                         "gdp_per_capita")
        self.assertEqual(canonical.normalize_indicator("年末常住人口"),
                         "pop_total")
        self.assertIsNone(canonical.normalize_indicator("未知指标xyz"))

    def test_index_to_growth(self):
        self.assertAlmostEqual(canonical.index_to_growth(105.2), 5.2)


# --------------------------------------------------------------------------- #
# 2. Storage: idempotent upsert
# --------------------------------------------------------------------------- #
class StorageTests(TempEnvTestCase):
    def test_upsert_new_update_skip(self):
        rows = [norm_record(batch="b1")]
        c1 = storage.upsert_normalized("b1", rows)
        self.assertEqual(c1, {"new": 1, "updated": 0, "skipped": 0})

        c2 = storage.upsert_normalized("b2", rows)
        self.assertEqual(c2["skipped"], 1)

        changed = [norm_record(batch="b3", value=41234.0, content_hash="h2")]
        c3 = storage.upsert_normalized("b3", changed)
        self.assertEqual(c3["updated"], 1)

        df = storage.read_normalized()
        self.assertEqual(len(df), 1)
        self.assertAlmostEqual(df.iloc[0]["value"], 41234.0)

    def test_parquet_roundtrip(self):
        storage.upsert_normalized("b1", [
            norm_record(code="110000", year=2022),
            norm_record(code="320000", name="江苏", year=2022),
        ])
        out = os.path.join(self.tmp, "parq")
        df = storage.read_normalized()
        storage.export_parquet(df, out, partition_by=["indicator"])
        back = pd.read_parquet(out)
        self.assertEqual(len(back), 2)
        self.assertTrue(os.path.isdir(os.path.join(out, "indicator=gdp")))


# --------------------------------------------------------------------------- #
# 3. NBS payload parser
# --------------------------------------------------------------------------- #
class NBSParserTests(unittest.TestCase):
    def _spec(self):
        return DatasetSpec(
            source="nbs", dataset_key="nbs_province_gdp", indicator="gdp",
            update_frequency_days=365, priority=10,
            params={"zb_code": "A0301", "dbcode": "fsnd",
                    "unit": "亿元", "caliber": "地区生产总值",
                    "time_window": "LAST3"})

    def test_population_dataset_configured(self):
        specs = {s.dataset_key: s for s in NBSSource(http=object()).list_datasets()}
        self.assertIn("nbs_province_pop", specs)
        pop = specs["nbs_province_pop"]
        self.assertEqual(pop.params["zb_code"], "A020101")
        self.assertEqual(pop.indicator, "pop_total")

    def test_parse_datamatrix(self):
        payload = {
            "wdnodes": [
                {"wdcode": "zb", "nodes": [
                    {"code": "A0301", "cname": "地区生产总值", "unit": "亿元"}]},
                {"wdcode": "reg", "nodes": [
                    {"code": "110000", "cname": "北京市"},
                    {"code": "320000", "cname": "江苏省"}]},
                {"wdcode": "sj", "nodes": [
                    {"code": "2022", "cname": "2022年"},
                    {"code": "2023", "cname": "2023年"}]},
            ],
            "datanodes": [
                {"code": "zb.A0301_reg.110000_sj.2022",
                 "data": {"strdata": "41,610.9"}},
                {"code": "zb.A0301_reg.110000_sj.2023",
                 "data": {"strdata": "43,760.4"}},
                {"code": "zb.A0301_reg.320000_sj.2022",
                 "data": {"strdata": "122,875.6"}},
                {"code": "zb.A0301_reg.320000_sj.2023",
                 "data": {"strdata": ""}},
            ],
        }
        src = NBSSource(http=object())
        records = src._parse_datamatrix(self._spec(), payload, "hashx")
        self.assertEqual(len(records), 4)
        by = {(r.extra["reg_code"], r.year_raw): r for r in records}
        self.assertEqual(by[("110000", 2023)].value_raw, "43760.4")
        self.assertEqual(by[("110000", 2023)].province_raw, "北京市")
        self.assertIsNone(by[("320000", 2023)].value_raw)
        self.assertEqual(records[0].unit_raw, "亿元")


# --------------------------------------------------------------------------- #
# 3b. NBS new portal (国家数据·新版) adapter
# --------------------------------------------------------------------------- #
class NBSNewPortalTests(TempEnvTestCase):
    BIRTH_ID = "9e94affdd1484380b721710ddd17e93e"
    DEATH_ID = "1efd92374d9043a491b4d30bf9f3678f"
    CID = "05d3864c379f469292a08f7061e59562"

    def _spec(self, which="birth_rate"):
        return next(s for s in NBSNewPortalSource(http=object()).list_datasets()
                    if s.indicator == which)

    def test_rate_datasets_configured(self):
        specs = {s.indicator: s for s
                 in NBSNewPortalSource(http=object()).list_datasets()}
        self.assertEqual(
            set(specs),
            {"birth_rate", "death_rate", "gdp", "gdp_per_capita",
             "pop_total", "pop_urban_stock",
             "pop_sample_total", "pop_age_0_14", "pop_age_15_64",
             "pop_age_65_plus", "dep_total", "dep_youth", "dep_old"})
        birth = specs["birth_rate"]
        self.assertEqual(birth.dataset_key, "nbs_dg_birth_rate")
        self.assertEqual(birth.params["indicator_id"], self.BIRTH_ID)
        self.assertEqual(birth.params["catalog_id"], self.CID)
        self.assertEqual(birth.params["unit"], "‰")
        self.assertEqual(birth.params["start_year"], 2000)
        death = specs["death_rate"]
        self.assertEqual(death.params["indicator_id"], self.DEATH_ID)
        # national accounts & population stocks (ids verified live 2026-10)
        self.assertEqual(specs["gdp"].params["indicator_id"],
                         "aff57de5ee994283974705914fbed246")
        self.assertEqual(specs["gdp"].params["unit"], "亿元")
        self.assertEqual(specs["gdp_per_capita"].params["indicator_id"],
                         "779b419f7be14d8f823e5e61810a4909")
        self.assertEqual(specs["pop_total"].params["indicator_id"],
                         "4810ad6e9ddc41fc804a66134afe587f")
        self.assertEqual(specs["pop_total"].params["caliber"], "常住人口")
        self.assertEqual(specs["pop_urban_stock"].params["indicator_id"],
                         "1cca167b5743463886f3c18e4a4ae934")
        self.assertEqual(specs["pop_urban_stock"].params["unit"], "万人")
        # age structure catalog (ids verified live 2026-10)
        age_cid = "5a4602c60d764cc6adc7d88d9b512efc"
        for ind, iid, unit in [
            ("pop_sample_total", "cf6fe2ed074745648a1a5114e1e5594c", "人"),
            ("pop_age_0_14", "c5ef6db9cb894f8f8402e0d0bccee615", "人"),
            ("pop_age_15_64", "0ba22c830b97417eb524c44473738dce", "人"),
            ("pop_age_65_plus", "7c25a7d860b7449ea612223ad2d749c0", "人"),
            ("dep_total", "15ceea1529d740a59ab5924ba52d0e29", "%"),
            ("dep_youth", "4d05890bf715430cb8d2c626863b22a6", "%"),
            ("dep_old", "d65bc0f04b2e4f3aac70a02c33ce7e56", "%"),
        ]:
            self.assertEqual(specs[ind].params["catalog_id"], age_cid)
            self.assertEqual(specs[ind].params["indicator_id"], iid)
            self.assertEqual(specs[ind].params["unit"], unit)

    def test_year_codes(self):
        spec = self._spec()
        codes = NBSNewPortalSource._year_codes(spec.params, [2021, 2022, 2023])
        self.assertEqual(codes, [["2021YY"], ["2022YY"], ["2023YY"]])

    def test_parse_province_blocks(self):
        spec = self._spec()
        blocks = [
            {"code": "110000000000", "name": "北京市", "values": [
                {"_id": self.BIRTH_ID, "ek": "ek1", "_name": "出生率",
                 "du_name": "‰", "dt": "2023YY", "value": "5.63"},
                {"_id": self.DEATH_ID, "ek": "ek2", "_name": "死亡率",
                 "du_name": "‰", "dt": "2023YY", "value": "6.13"},
                {"_id": self.BIRTH_ID, "ek": "ek1", "_name": "出生率",
                 "du_name": "‰", "dt": "2022YY", "value": ""},
            ]},
            {"code": "320000000000", "name": "江苏省", "values": [
                {"_id": self.BIRTH_ID, "ek": "ek1", "_name": "出生率",
                 "du_name": "‰", "dt": "2023YY", "value": "6.20"},
            ]},
        ]
        src = NBSNewPortalSource(http=object())
        records = src._parse_blocks(spec, blocks, "hashdg")
        # only birth-rate cells: 2 provinces x 2023 + Beijing empty 2022 = 3
        self.assertEqual(len(records), 3)
        by = {(r.extra["reg_code"], r.year_raw): r for r in records}
        self.assertEqual(by[("110000", 2023)].value_raw, "5.63")
        self.assertEqual(by[("110000", 2023)].unit_raw, "‰")
        self.assertEqual(by[("110000", 2023)].caliber, "人口出生率")
        self.assertIsNone(by[("110000", 2022)].value_raw)
        self.assertEqual(by[("320000", 2023)].province_raw, "江苏省")

        # canonical normalisation accepts the records (unit ‰, hint, reg code)
        normalized, findings = fusion.normalize_records(
            "b1", records, {"nbs_dg_birth_rate": "birth_rate"}, {})
        good = [n for n in normalized if n.province_code == "110000"
                and n.year == 2023]
        self.assertEqual(len(good), 1)
        self.assertAlmostEqual(good[0].value, 5.63)
        self.assertEqual(good[0].unit, "‰")
        self.assertTrue(all(f.rule != "unknown_unit" for f in findings))

    def test_fetch_uses_esdata_showtype2_per_year(self):
        import dataclasses
        captured = {}
        posts = []

        class _Resp:
            def __init__(self, body: bytes):
                self.content = body
                self.elapsed_ms = 7
                self.headers = {}

        class _FakeSession:
            cookies = {"JSESSIONID": "test-session"}

            def get(self, url, timeout=None, headers=None):
                return _Resp(b"")

            def close(self):
                pass

        class _FakeHttp:
            session = _FakeSession()

            def get(self, url, params=None, headers=None, etag=""):
                if url.endswith("getDaCatalogTreeByIndicatorCid"):
                    body = {"data": [
                        {"_id": "a10dceae75d245008bf4b9a0e6fe1d55",
                         "_name": "全部地区"},
                    ]}
                elif url.endswith("getDasByDaCatalogId"):
                    body = {"data": [
                        {"show_name": "北京市", "name_value": "110000000000"},
                        {"show_name": "江苏省", "name_value": "320000000000"},
                    ]}
                elif url.endswith("queryIndexTreeAsync"):
                    body = {"data": [{"treeinfo_pid": "rootfsnd"}]}
                elif url.endswith("queryDtByCid"):
                    body = {"data": {"dt_all": "2023YY", "dt_name": "2023年"}}
                else:
                    raise AssertionError(url)
                return _Resp(json.dumps(body).encode("utf-8"))

            def request(self, method, url, params=None, data=None,
                        headers=None, stream=False):
                body = json.loads(data)
                posts.append(body)
                captured["method"] = method
                captured["url"] = url
                dt = body["dts"][0]
                value = {"2022YY": "5.67", "2023YY": "5.63"}[dt]
                payload = {"success": True, "state": 20000, "data": [
                    {"code": "110000000000", "name": "北京市", "values": [
                        {"_id": BIRTH_ID, "ek": "ek1",
                         "du_name": "‰", "dt": dt, "value": value}]},
                    {"code": "320000000000", "name": "江苏省", "values": [
                        {"_id": BIRTH_ID, "ek": "ek1",
                         "du_name": "‰", "dt": dt,
                         "value": {"2022YY": "5.90", "2023YY": "6.20"}[dt]}]},
                ]}
                return _Resp(json.dumps(payload, ensure_ascii=False).encode("utf-8"))

        BIRTH_ID = self.BIRTH_ID
        spec = dataclasses.replace(self._spec())
        spec.params = {**spec.params, "start_year": 2022}

        src = NBSNewPortalSource(http=_FakeHttp())
        result = src.fetch(spec, None)
        self.assertTrue(result.ok, result.message)
        self.assertEqual(result.row_count, 4)           # 2 provinces x 2 years
        self.assertEqual([b["dts"] for b in posts],
                         [["2022YY"], ["2023YY"]])      # one call per year
        self.assertTrue(all(b["showType"] == 2 for b in posts))
        last = posts[-1]
        self.assertEqual(captured["method"], "POST")
        self.assertTrue(captured["url"].endswith("/stream/esData"))
        self.assertEqual(last["cid"], self.CID)
        self.assertEqual(last["indicatorIds"], [self.BIRTH_ID])
        self.assertEqual(len(last["das"]), 2)

        # second identical fetch -> hash gate reports not-modified
        src2 = NBSNewPortalSource(http=_FakeHttp())
        result2 = src2.fetch(spec, {"last_hash": result.content_hash})
        self.assertTrue(result2.ok)
        self.assertTrue(result2.not_modified)
        self.assertEqual(result2.row_count, 0)


# --------------------------------------------------------------------------- #
# 4. Excel inbox (both orientations)
# --------------------------------------------------------------------------- #
class ExcelInboxTests(TempEnvTestCase):
    def _write_gdp_orientation_a(self):
        path = os.path.join(du_config.INBOX_DIR, "省级GDP面板6.0.xlsx")
        df = pd.DataFrame({
            "地区": ["北京市", "江苏省", "广西省", "无效行"],
            2020: [36102.6, 102719.0, 22156.7, "abc"],
            2021: [40269.6, 116364.2, 24740.9, 0],
            2022: [41610.9, 122875.6, 26300.9, "…"],
        })
        df.to_excel(path, index=False)
        return path

    def _write_pop_orientation_b(self):
        path = os.path.join(du_config.INBOX_DIR, "population人口数据.xlsx")
        df = pd.DataFrame({
            "年份": [2020, 2021, 2022],
            "北京市": [2189.3, 2188.6, 2184.3],
            "江苏省": [8477.3, 8505.4, 8515.0],
            "广东省": [12601.3, 12684.0, 12656.8],
        })
        df.to_excel(path, index=False)
        return path

    def test_ingest_and_incremental(self):
        from app.services.data_update.sources.excel_inbox import ExcelInboxSource
        self._write_gdp_orientation_a()
        self._write_pop_orientation_b()

        src = ExcelInboxSource()
        specs = {(s.dataset_key, s.indicator) for s in src.list_datasets()}
        self.assertIn(("pinggu_gdp", "gdp"), specs)
        self.assertIn(("pinggu_pop_total", "pop_total"), specs)

        gdp_spec = next(s for s in src.list_datasets()
                        if s.dataset_key == "pinggu_gdp")
        result = src.fetch(gdp_spec, None)
        self.assertTrue(result.ok)
        # 3 valid provinces x 3 years; the unrecognised "无效行" is dropped
        self.assertEqual(result.row_count, 9)
        years = {r.year_raw for r in result.records}
        self.assertEqual(years, {2020, 2021, 2022})
        self.assertTrue(all(r.province_raw != "无效行"
                            for r in result.records))

        # second run: hash gate -> nothing new
        src2 = ExcelInboxSource()
        gdp_spec2 = next(s for s in src2.list_datasets()
                         if s.dataset_key == "pinggu_gdp")
        result2 = src2.fetch(gdp_spec2, None)
        self.assertTrue(result2.not_modified)
        self.assertEqual(result2.row_count, 0)

    def test_orientation_b_values(self):
        from app.services.data_update.sources.excel_inbox import ExcelInboxSource
        self._write_pop_orientation_b()
        src = ExcelInboxSource()
        spec = next(s for s in src.list_datasets()
                    if s.dataset_key == "pinggu_pop_total")
        result = src.fetch(spec, None)
        self.assertEqual(result.row_count, 9)
        beijing_2022 = [r for r in result.records
                        if r.province_raw == "北京" and r.year_raw == 2022]
        self.assertEqual(len(beijing_2022), 1)
        self.assertAlmostEqual(float(beijing_2022[0].value_raw), 2184.3)


# --------------------------------------------------------------------------- #
# 5. Fusion: priority, conflict, revision, caliber separation
# --------------------------------------------------------------------------- #
class FusionTests(TempEnvTestCase):
    def test_winner_conflict_revision_caliber(self):
        # NBS and academic disagree strongly -> conflict warning, NBS wins
        storage.upsert_normalized("b1", [
            norm_record("nbs", "110000", "北京", "gdp", 2023, 40000.0,
                        "亿元", "现价GDP", "nbs_gdp", "b1"),
            norm_record("pinggu", "110000", "北京", "gdp", 2023, 30000.0,
                        "亿元", "现价GDP", "pinggu_gdp", "b1"),
        ])
        panel, revisions, findings, stats = fusion.fuse("b1")
        row = panel[(panel.province_code == "110000")].iloc[0]
        self.assertEqual(row["source"], "nbs")
        self.assertAlmostEqual(row["value"], 40000.0)
        self.assertTrue(any(f.rule == "cross_source_conflict" for f in findings))
        self.assertEqual(len(revisions), 0)  # first ever value -> no revision

        # NBS revises its number down below tolerance -> revision logged
        storage.upsert_normalized("b2", [
            norm_record("nbs", "110000", "北京", "gdp", 2023, 38500.0,
                        "亿元", "现价GDP", "nbs_gdp", "b2"),
        ])
        panel2, revisions2, _, _ = fusion.fuse("b2")
        self.assertEqual(len(revisions2), 1)
        self.assertAlmostEqual(revisions2.iloc[0]["old_value"], 40000.0)
        self.assertAlmostEqual(revisions2.iloc[0]["new_value"], 38500.0)

        # Different calibers stay separate series
        storage.upsert_normalized("b3", [
            norm_record("nbs", "110000", "北京", "pop_total", 2023, 2184.3,
                        "万人", "常住人口", "nbs_pop", "b3"),
            norm_record("pinggu", "110000", "北京", "pop_total", 2023, 1400.0,
                        "万人", "户籍人口", "pinggu_pop", "b3"),
        ])
        panel3, _, _, _ = fusion.fuse("b3")
        pops = panel3[(panel3.province_code == "110000")
                      & (panel3.indicator == "pop_total")]
        self.assertEqual(len(pops), 2)
        self.assertEqual(set(pops["caliber"]), {"常住人口", "户籍人口"})

    def test_normalize_rejects(self):
        raw = [
            RawRecord(source="x", dataset_key="x_gdp", indicator_raw="地区生产总值",
                      province_raw="北京市", year_raw=2023, value_raw="1,000",
                      unit_raw="亿元", caliber=""),
            RawRecord(source="x", dataset_key="x_gdp", indicator_raw="地区生产总值",
                      province_raw="火星", year_raw=2023, value_raw="1",
                      unit_raw="亿元", caliber=""),
            RawRecord(source="x", dataset_key="x_gdp", indicator_raw="地区生产总值",
                      province_raw="北京市", year_raw="bad", value_raw="1",
                      unit_raw="亿元", caliber=""),
            RawRecord(source="x", dataset_key="x_gdp", indicator_raw="地区生产总值",
                      province_raw="北京市", year_raw=2022, value_raw=None,
                      unit_raw="亿元", caliber=""),
            RawRecord(source="x", dataset_key="x_gdp", indicator_raw="地区生产总值",
                      province_raw="北京市", year_raw=2021, value_raw="1000000",
                      unit_raw="万元", caliber=""),
        ]
        normalized, findings = fusion.normalize_records(
            "b1", raw, {"x_gdp": "gdp"}, {})
        self.assertEqual(len(normalized), 2)  # 1000亿元 + 100亿元
        self.assertAlmostEqual(
            next(n.value for n in normalized if n.year == 2021), 100.0)
        rules = {f.rule for f in findings}
        self.assertEqual(rules, {"unknown_region", "bad_year", "missing_value"})


# --------------------------------------------------------------------------- #
# 6. Quality: rules + ML activation
# --------------------------------------------------------------------------- #
class QualityTests(TempEnvTestCase):
    def _panel(self, n_provinces=4, years=range(2018, 2024)):
        rows = []
        provinces = [("110000", "北京"), ("320000", "江苏"),
                     ("440000", "广东"), ("510000", "四川")]
        for i, (code, name) in enumerate(provinces[:n_provinces]):
            base = 30000 * (i + 1)
            for j, y in enumerate(years):
                rows.append({
                    "province_code": code, "province_name": name,
                    "indicator": "gdp", "year": y, "caliber": "现价GDP",
                    "value": base * (1.05 ** j), "unit": "亿元",
                    "source": "nbs", "dataset_key": "nbs_gdp",
                    "updated_at": utc_now_iso(), "batch_id": "bq"})
        return pd.DataFrame(rows)

    def test_rules_range_gap_identity(self):
        panel = self._panel()
        # out of range + yoy jump
        panel.loc[0, "value"] = 9_999_999.0
        panel.loc[1, "value"] = panel.loc[1, "value"] * 3
        # series gap: drop one interior year for one province
        panel = panel[~((panel.province_code == "510000")
                        & (panel.year == 2020))]
        report = quality.run_quality_check("bq", panel)
        rules = {f["rule"] for f in report["findings"]}
        self.assertIn("out_of_range", rules)
        self.assertIn("yoy_jump", rules)
        self.assertIn("series_gap", rules)
        self.assertLess(report["score"], 100)

    def test_identity_cross_check(self):
        rows = []
        for y in (2022, 2023):
            rows.append({"province_code": "110000", "province_name": "北京",
                         "indicator": "gdp", "year": y, "caliber": "现价GDP",
                         "value": 40000.0, "unit": "亿元", "source": "nbs",
                         "dataset_key": "k", "updated_at": utc_now_iso(),
                         "batch_id": "bi"})
            rows.append({"province_code": "110000", "province_name": "北京",
                         "indicator": "gdp_per_capita", "year": y,
                         "caliber": "现价人均GDP", "value": 100000.0,
                         "unit": "元", "source": "nbs", "dataset_key": "k",
                         "updated_at": utc_now_iso(), "batch_id": "bi"})
            rows.append({"province_code": "110000", "province_name": "北京",
                         "indicator": "pop_total", "year": y,
                         "caliber": "常住人口", "value": 2184.0, "unit": "万人",
                         "source": "nbs", "dataset_key": "k",
                         "updated_at": utc_now_iso(), "batch_id": "bi"})
        # implied = 100000 * 2184 / 1e4 = 21840 vs 40000 -> far beyond 10%
        report = quality.run_quality_check("bi", pd.DataFrame(rows))
        self.assertTrue(any(f["rule"] == "identity_check"
                            for f in report["findings"]))

    def test_ml_detects_gross_outlier(self):
        du_config.QA_MODEL_BACKEND = "ae"
        du_config.ML_MIN_SAMPLES = 30
        panel = self._panel(n_provinces=5, years=range(2010, 2023))
        panel.loc[panel.index[0], "value"] = panel.loc[panel.index[0], "value"] * 10
        report = quality.run_quality_check("bm", panel)
        rules = {f["rule"] for f in report["findings"]}
        self.assertIn("ml_outlier", rules)


# --------------------------------------------------------------------------- #
# 7. Gridded archive aggregation
# --------------------------------------------------------------------------- #
class GridAggregationTests(TempEnvTestCase):
    def _boundary(self):
        gj = {"type": "FeatureCollection", "features": [
            {"type": "Feature",
             "properties": {"code": "110000", "name": "北京"},
             "geometry": {"type": "Polygon", "coordinates": [[
                 [0, 5], [5, 5], [5, 10], [0, 10], [0, 5]]]}},
            {"type": "Feature",
             "properties": {"code": "320000", "name": "江苏"},
             "geometry": {"type": "Polygon", "coordinates": [[
                 [5, 0], [10, 0], [10, 5], [5, 5], [5, 0]]]}},
        ]}
        with open(du_config.PROVINCE_BOUNDARY_FILE, "w", encoding="utf-8") as f:
            json.dump(gj, f)

    def _raster(self, path):
        import rasterio
        from rasterio.transform import Affine
        band = np.full((10, 10), 2.0, dtype="float32")
        with rasterio.open(path, "w", driver="GTiff", height=10, width=10,
                           count=1, dtype="float32", crs="EPSG:4326",
                           transform=Affine(1, 0, 0, 0, -1, 10)) as dst:
            dst.write(band, 1)

    def test_aggregate_and_missing_boundary(self):
        from app.services.data_update.sources.jiang_grid import (
            JiangGridSource, BoundaryMissing)
        tif = os.path.join(self.tmp, "2020.tif")
        self._raster(tif)
        src = JiangGridSource()
        spec = DatasetSpec(
            source="jiang_grid", dataset_key="jiang_grid_population",
            indicator="pop_total", update_frequency_days=365, priority=6,
            params={"variable": "population", "agg": "sum",
                    "unit": "人", "scale": 1.0, "caliber": "格点人口聚合",
                    "path_tmpl": "population/{year}.tif"})

        # without boundary: registered downloads still work, aggregation raises
        with self.assertRaises(BoundaryMissing):
            src._load_boundaries()

        self._boundary()
        records, series = src._aggregate(spec, [(tif, 2020)], spec.params, True)
        self.assertEqual(len(records), 2)
        values = sorted(r.value_raw for r in records)
        self.assertGreater(values[0], 0)
        self.assertEqual(len(series), 2)
        self.assertTrue(os.path.exists(tif))

        # persisted to grid_series
        con = storage.connect()
        try:
            n = con.execute(
                "SELECT count(*) FROM grid_series WHERE dataset_key=?",
                ["jiang_grid_population"]).fetchone()[0]
            self.assertEqual(n, 2)
        finally:
            con.close()


# --------------------------------------------------------------------------- #
# 8. Scheduler ordering
# --------------------------------------------------------------------------- #
class SchedulerTests(TempEnvTestCase):
    def test_plan_priority_and_blocked_tail(self):
        du_config.RANKER_BACKEND = "heuristic"
        fresh = DatasetSpec("nbs", "nbs_fresh", "gdp", 365, 10, {})
        due_low = DatasetSpec("jiang_grid", "g_low", "pop_total", 30, 2, {})
        storage.update_source_state("nbs", "nbs_fresh",
                                    last_success_at=utc_now_iso(),
                                    status="success", success_count=1)
        old = time.strftime("%Y-%m-%d %H:%M:%S",
                            time.localtime(time.time() - 400 * 86400))
        storage.update_source_state("jiang_grid", "g_low",
                                    last_success_at=old, status="success",
                                    success_count=1)
        specs = [fresh, due_low]
        states = {("nbs", "nbs_fresh"): storage.get_source_state("nbs", "nbs_fresh"),
                  ("jiang_grid", "g_low"): storage.get_source_state("jiang_grid", "g_low")}
        plans = scheduler.plan(specs, states,
                               {"error": 0, "blocked": False, "rtt_ms": 20})
        self.assertTrue(plans[0]["fetch"])
        self.assertEqual(plans[0]["spec"].dataset_key, "g_low")
        self.assertFalse(plans[1]["fetch"])   # fresh high priority within cadence

        # blocked network: due dataset sinks to tail behind the skip? fetchers
        # order key = (not fetch, blocked, -score); the fetchable due item still
        # precedes the skipped one but a blocked due item lands after healthy ones
        plans_blocked = scheduler.plan(
            [due_low],
            {("jiang_grid", "g_low"): states[("jiang_grid", "g_low")]},
            {"error": 1, "blocked": True, "rtt_ms": 8000})
        self.assertTrue(plans_blocked[0]["blocked"])


# --------------------------------------------------------------------------- #
# 9. HTTP retry / WAF behaviour on loop-back
# --------------------------------------------------------------------------- #
class _Handler(BaseHTTPRequestHandler):
    failures = 2
    def log_message(self, *args):
        pass
    def do_GET(self):
        if self.path == "/blocked":
            self.send_response(403); self.end_headers(); return
        if self.path.startswith("/ok"):
            if _Handler.failures > 0:
                _Handler.failures -= 1
                self.send_response(503); self.end_headers(); return
            body = b'{"returncode": 200}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(404); self.end_headers()


class HttpRetryTests(unittest.TestCase):
    def test_retry_then_success_and_403(self):
        server = HTTPServer(("127.0.0.1", 0), _Handler)
        port = server.server_address[1]
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
        _Handler.failures = 2
        try:
            client = HttpClient(timeout=5, retries=4, backoff=0.01)
            resp = client.get(f"http://127.0.0.1:{port}/ok")
            self.assertEqual(resp.status_code, 200)
            with self.assertRaises(SourceBlockedError):
                client.get(f"http://127.0.0.1:{port}/blocked")
        finally:
            server.shutdown()


# --------------------------------------------------------------------------- #
# 10. End-to-end pipeline with a fake local source
# --------------------------------------------------------------------------- #
class FakeSource:
    name = "fake"
    label = "fake local source"
    mutable_values = {}

    def __init__(self, http=None):
        self.http = http or _FakeHttp()

    def list_datasets(self):
        return [DatasetSpec(
            source="fake", dataset_key="fake_gdp", indicator="gdp",
            update_frequency_days=365, priority=10,
            params={"unit": "亿元", "caliber": "地区生产总值"})]

    def fetch(self, spec, state, force=False):
        from app.services.data_update.models import FetchResult
        records = []
        provinces = [("110000", "北京"), ("320000", "江苏"), ("440000", "广东")]
        for i, (code, name) in enumerate(provinces):
            for j, y in enumerate(range(2019, 2025)):
                val = FakeSource.mutable_values.get(
                    (code, y), 30000 * (i + 1) * (1.05 ** j))
                records.append(RawRecord(
                    source="fake", dataset_key="fake_gdp",
                    indicator_raw="地区生产总值", province_raw=name,
                    year_raw=y, value_raw=f"{val:.2f}", unit_raw="亿元",
                    caliber="地区生产总值", source_url="fake://local",
                    fetched_at=utc_now_iso(),
                    extra={"reg_code": code}))
        return FetchResult(source="fake", dataset_key="fake_gdp", ok=True,
                           records=records, bytes_received=1234,
                           latency_ms=5, content_hash="constant",
                           source_url="fake://local")


class _FakeHttp:
    def probe(self):
        return {"reachable": True, "blocked": False, "status_code": 200,
                "rtt_ms": 10, "error": 0}


class PipelineEndToEndTests(TempEnvTestCase):
    def setUp(self):
        super().setUp()
        FakeSource.mutable_values = {}
        register_source(FakeSource)

    def test_full_run_incremental_revision_features(self):
        p1 = DataUpdatePipeline(http=_FakeHttp()).run(["fake"])
        self.assertEqual(p1.status, "success")
        self.assertEqual(p1.datasets_ok, 1)
        self.assertEqual(p1.rows_new, 18)
        self.assertEqual(p1.rows_updated, 0)
        self.assertTrue(os.path.exists(
            os.path.join(du_config.FEATURE_STORE_DIR, "province_features.parquet")))
        self.assertTrue(os.path.isdir(
            os.path.join(du_config.SILVER_PARQUET_DIR, "indicator=gdp")))
        self.assertTrue(os.path.exists(du_config.JOURNAL_JSONL))

        silver = storage.read_silver()
        self.assertEqual(len(silver), 18)

        # second identical batch (force bypasses the cadence gate so the row
        # gate is exercised): payload identical -> all 18 rows skipped
        p2 = DataUpdatePipeline(http=_FakeHttp()).run(["fake"], force=True)
        self.assertEqual(p2.rows_new, 0)
        self.assertEqual(p2.rows_updated, 0)
        self.assertEqual(p2.rows_skipped, 18)

        # upstream revision for one cell -> one updated row + revision log
        FakeSource.mutable_values[("110000", 2024)] = 99999.0
        p3 = DataUpdatePipeline(http=_FakeHttp()).run(["fake"], force=True)
        self.assertGreaterEqual(p3.rows_updated, 1)
        con = storage.connect()
        try:
            rev = con.execute(
                "SELECT old_value, new_value FROM revision_log "
                "WHERE province_code='110000' AND year=2024").fetchall()
        finally:
            con.close()
        self.assertEqual(len(rev), 1)
        self.assertAlmostEqual(rev[0][1], 99999.0)

        # feature store is readable and contains engineered columns
        feats = pd.read_parquet(
            os.path.join(du_config.FEATURE_STORE_DIR, "province_features.parquet"))
        self.assertIn("gdp_lag1", feats.columns)
        self.assertIn("log_gdp", feats.columns)
        self.assertIn("year_norm", feats.columns)

    def test_dry_run_does_not_download(self):
        rep = DataUpdatePipeline(http=_FakeHttp()).run(["fake"], dry_run=True)
        self.assertEqual(rep.status, "success")
        self.assertEqual(rep.rows_fetched, 0)
        self.assertTrue(any(s["step"] == "schedule" for s in rep.steps))
        self.assertTrue(storage.read_silver().empty)


if __name__ == "__main__":
    unittest.main(verbosity=2)
