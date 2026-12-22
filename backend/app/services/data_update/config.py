# -*- coding: utf-8 -*-
"""Configuration for the deep-learning-driven automatic data update module.

All paths derive from the central :mod:`app.config`; nothing here is hard-coded
to an absolute machine path. Source-specific parameters (NBS indicator codes,
grid archive URLs, inbox keyword mapping) can be overridden with an optional
JSON file placed at ``DATA_UPDATE_CONFIG_FILE`` -- the in-code defaults are
used for every key the override does not mention, so upgrading never wipes
local customisation.

Environment variables (all optional)
-------------------------------------
DATA_UPDATE_RANKER        heuristic | gb | mlp   (default: gb)
DATA_UPDATE_QA_MODEL      rules | forest | ae     (default: ae, deep autoencoder)
DATA_UPDATE_HTTP_PROXY    e.g. http://127.0.0.1:7890  (WAF/network workaround)
DATA_UPDATE_NBS_BASE      NBS easyquery entry (override when the portal moves)
DATA_UPDATE_GRID_BASE     base URL of the Jiang Tong team gridded archive
DATA_UPDATE_USER_AGENT    contact UA used for polite crawling
"""
from __future__ import annotations

import json
import os

from app.config import (
    DATA_DIR,
    LOGS_DIR,
    MODEL_CACHE_DIR,
)

# --------------------------------------------------------------------------- #
# Filesystem layout
# --------------------------------------------------------------------------- #
DATA_UPDATE_DIR = os.path.join(DATA_DIR, "data_update")
RAW_DIR = os.path.join(DATA_UPDATE_DIR, "raw")                 # original payloads
INBOX_DIR = os.path.join(DATA_UPDATE_DIR, "inbox")             # manual Excel drops
INBOX_PROCESSED_DIR = os.path.join(INBOX_DIR, "processed")
GRID_DIR = os.path.join(DATA_UPDATE_DIR, "grid")               # gridded archives
CONFIG_DIR = os.path.join(DATA_UPDATE_DIR, "config")
PARQUET_DIR = os.path.join(DATA_UPDATE_DIR, "parquet")
BRONZE_PARQUET_DIR = os.path.join(PARQUET_DIR, "bronze")
SILVER_PARQUET_DIR = os.path.join(PARQUET_DIR, "silver")
FEATURE_STORE_DIR = os.path.join(DATA_UPDATE_DIR, "feature_store")
REPORT_DIR = os.path.join(DATA_UPDATE_DIR, "reports")

DUCKDB_PATH = os.path.join(DATA_UPDATE_DIR, "panel.duckdb")
DATA_UPDATE_CONFIG_FILE = os.path.join(CONFIG_DIR, "source_mapping.json")
MODEL_DIR = os.path.join(MODEL_CACHE_DIR, "data_update")
JOURNAL_JSONL = os.path.join(LOGS_DIR, "data_update_journal.jsonl")

PROVINCE_BOUNDARY_FILE = os.path.join(CONFIG_DIR, "china_provinces.geojson")

ALL_DIRS = (
    DATA_UPDATE_DIR, RAW_DIR, INBOX_DIR, INBOX_PROCESSED_DIR, GRID_DIR,
    CONFIG_DIR, BRONZE_PARQUET_DIR, SILVER_PARQUET_DIR, FEATURE_STORE_DIR,
    REPORT_DIR, MODEL_DIR,
)


def ensure_dirs() -> None:
    for p in ALL_DIRS:
        os.makedirs(p, exist_ok=True)


# --------------------------------------------------------------------------- #
# Runtime switches (env driven)
# --------------------------------------------------------------------------- #
RANKER_BACKEND = os.environ.get("DATA_UPDATE_RANKER", "gb").strip().lower()
QA_MODEL_BACKEND = os.environ.get("DATA_UPDATE_QA_MODEL", "ae").strip().lower()
HTTP_PROXY = os.environ.get("DATA_UPDATE_HTTP_PROXY", "").strip()
NBS_BASE_URL = os.environ.get(
    "DATA_UPDATE_NBS_BASE", "https://data.stats.gov.cn/easyquery.htm"
).strip()
# New national-data portal (publicrelease / dsf gateway), which replaced the
# legacy easyquery contract behind a global edge ACL. Reachable without any
# special network; dataset IDs are portal indicator uuids, not A-codes.
NBS_DG_BASE_URL = os.environ.get(
    "DATA_UPDATE_NBS_DG_BASE",
    "https://data.stats.gov.cn/dg/website/publicrelease/web/external",
).strip()
NBS_DG_PAGE_URL = "https://data.stats.gov.cn/dg/website/page.html"
GRID_BASE_URL = os.environ.get("DATA_UPDATE_GRID_BASE", "").strip()
USER_AGENT = os.environ.get(
    "DATA_UPDATE_USER_AGENT",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
)

HTTP_TIMEOUT = 30
HTTP_RETRY = 3
HTTP_BACKOFF = 1.5          # seconds, exponential base
NETWORK_PROBE_URL = os.environ.get(
    "DATA_UPDATE_PROBE_URL", "https://data.stats.gov.cn/"
)

# --------------------------------------------------------------------------- #
# Source registry defaults
# --------------------------------------------------------------------------- #
# update_frequency_days: how often the publisher releases new data
# priority: 1 (lowest) - 10 (critical, e.g. freshly released NBS GDP/population)
NBS_DATASETS = [
    # NOTE: "zb" codes follow the public easyquery contract of the NBS regional
    # annual database (dbcode=fsnd). Codes can be rotated by the bureau; verify
    # with the getTree helper (CLI: update_data.py --list-tree nbs) and override
    # via source_mapping.json -- do NOT hard-code them in business logic.
    {
        "dataset_key": "nbs_province_gdp",
        "indicator": "gdp",
        "zb_code": "A0301",
        "dbcode": "fsnd",
        "unit": "亿元",
        "caliber": "地区生产总值",
        "update_frequency_days": 365,
        "priority": 10,
        "time_window": "LAST6",
    },
    {
        "dataset_key": "nbs_province_gdp_pc",
        "indicator": "gdp_per_capita",
        "zb_code": "A0303",
        "dbcode": "fsnd",
        "unit": "元",
        "caliber": "人均地区生产总值",
        "update_frequency_days": 365,
        "priority": 8,
        "time_window": "LAST6",
    },
    {
        "dataset_key": "nbs_province_gdp_index",
        "indicator": "gdp_growth",
        "zb_code": "A0304",
        "dbcode": "fsnd",
        "unit": "%",
        "caliber": "地区生产总值指数(上年=100)",
        "update_frequency_days": 365,
        "priority": 7,
        "time_window": "LAST6",
    },
    # fsnd indicator tree: A02 人口 -> A0201 总人口 -> A020101 年末常住人口.
    # Verified against the live easyquery contract (province x year, unit 万人);
    # the same code appears in published QueryData URLs (dbcode=fsnd,
    # rowcode=reg, colcode=sj). NOTE: the legacy easyquery endpoint is now
    # blocked at the edge for every client (WangSu UrlACL, HTTP 403); newer
    # indicators such as birth/death rates are configured on the new portal
    # instead -- see NBS_DG_DATASETS below.
    {
        "dataset_key": "nbs_province_pop",
        "indicator": "pop_total",
        "zb_code": "A020101",
        "dbcode": "fsnd",
        "unit": "万人",
        "caliber": "年末常住人口",
        "update_frequency_days": 365,
        "priority": 10,
        "time_window": "LAST6",
    },
]

# New national-data portal (国家数据·新版, publicrelease/dsf gateway).
# Identifiers below were read live from the portal itself:
#   tree     new/queryIndexTreeAsync?code=6 (6 = fsnd 分省年度库)
#   catalog  人口 -> 人口出生率、死亡率和自然增长率
#            cid = 05d3864c379f469292a08f7061e59562 (series start at 2000)
#   leaves   new/queryIndicatorsByCid?cid=<catalog id>
# Data: POST stream/esData, showType=2 (province blocks x years), unit ‰.
# These uuids are stable portal metadata, not legacy zb codes; browse them
# with `python scripts/update_data.py --list-tree nbs_dg --dbcode fsnd`.
NBS_DG_DATASETS = [
    {
        "dataset_key": "nbs_dg_birth_rate",
        "indicator": "birth_rate",
        "dbcode": "fsnd",
        "catalog_id": "05d3864c379f469292a08f7061e59562",
        "indicator_id": "9e94affdd1484380b721710ddd17e93e",
        "indicator_ek": "7a4cb40373884722be20f465497c2c1a",
        "unit": "‰",
        "caliber": "人口出生率",
        "start_year": 2000,
        "update_frequency_days": 365,
        "priority": 10,
    },
    {
        "dataset_key": "nbs_dg_death_rate",
        "indicator": "death_rate",
        "dbcode": "fsnd",
        "catalog_id": "05d3864c379f469292a08f7061e59562",
        "indicator_id": "1efd92374d9043a491b4d30bf9f3678f",
        "indicator_ek": "fd98db6b2b764280a8052f68283cb66b",
        "unit": "‰",
        "caliber": "人口死亡率",
        "start_year": 2000,
        "update_frequency_days": 365,
        "priority": 10,
    },
    # National accounts: fsnd 国民经济核算 -> 地区生产总值 (cid below, from
    # 1992, revised after the 5th national economic census). The catalog hosts
    # 14 indicator leaves; we consume the two aggregate ones. All ids below
    # were read live from new/queryIndicatorsByCid -- browse with
    # `python scripts/update_data.py --list-tree nbs_dg --dbcode fsnd`.
    {
        "dataset_key": "nbs_dg_province_gdp",
        "indicator": "gdp",
        "dbcode": "fsnd",
        "catalog_id": "6f8fbd415cbc40ffa7ecb7fd917f2598",
        "indicator_id": "aff57de5ee994283974705914fbed246",
        "indicator_ek": "db8e5a86c08246e79b1b11251927e740",
        "unit": "亿元",
        "caliber": "地区生产总值",
        "start_year": 2000,
        "update_frequency_days": 365,
        "priority": 10,
    },
    {
        "dataset_key": "nbs_dg_province_gdp_pc",
        "indicator": "gdp_per_capita",
        "dbcode": "fsnd",
        "catalog_id": "6f8fbd415cbc40ffa7ecb7fd917f2598",
        "indicator_id": "779b419f7be14d8f823e5e61810a4909",
        "indicator_ek": "ec3de3099fe9432e94fafa1f2460a047",
        "unit": "元",
        "caliber": "人均地区生产总值",
        "start_year": 2000,
        "update_frequency_days": 365,
        "priority": 9,
    },
    # fsnd 人口 -> 总人口 (cid below, from 2000). Leaves: 年末常住人口 /
    # 城镇人口 / 乡村人口 (all 万人). NOTE: pop_urban in QUALITY_RULES stays a
    # percentage indicator; the urban *stock* therefore registers under its
    # own code and the urbanization rate is derived downstream (lab services).
    {
        "dataset_key": "nbs_dg_province_pop_total",
        "indicator": "pop_total",
        "dbcode": "fsnd",
        "catalog_id": "755d5f6efbcf41a6a411ad819aa93c17",
        "indicator_id": "4810ad6e9ddc41fc804a66134afe587f",
        "indicator_ek": "fd645f085ac24732b78f2bc009206806",
        "unit": "万人",
        "caliber": "常住人口",
        "start_year": 2000,
        "update_frequency_days": 365,
        "priority": 10,
    },
    {
        "dataset_key": "nbs_dg_province_pop_urban_stock",
        "indicator": "pop_urban_stock",
        "dbcode": "fsnd",
        "catalog_id": "755d5f6efbcf41a6a411ad819aa93c17",
        "indicator_id": "1cca167b5743463886f3c18e4a4ae934",
        "indicator_ek": "106320100002|fd645f085ac24732b78f2bc009206806",
        "unit": "万人",
        "caliber": "城镇人口",
        "start_year": 2000,
        "update_frequency_days": 365,
        "priority": 8,
    },
    # 人口 -> 人口年龄构成和抚养比 (人口抽样调查). The four stock indicators
    # are SAMPLE COUNTS (1 per-mille annual survey; 1% in 2005/2015), NOT
    # population totals -- they are ingested only to derive age shares in the
    # lab layer and never displayed as absolute population. The three
    # dependency ratios are weighted percentages directly usable.
    # Verified live: three age bands sum exactly to the sample total and the
    # published ratios equal (youth+old)/working-age recomputation.
    {
        "dataset_key": "nbs_dg_pop_sample_total",
        "indicator": "pop_sample_total",
        "dbcode": "fsnd",
        "catalog_id": "5a4602c60d764cc6adc7d88d9b512efc",
        "indicator_id": "cf6fe2ed074745648a1a5114e1e5594c",
        "indicator_ek": "601020100002|fd645f085ac24732b78f2bc009206806",
        "unit": "人",
        "caliber": "人口抽样调查样本数",
        "start_year": 2000,
        "update_frequency_days": 365,
        "priority": 6,
    },
    {
        "dataset_key": "nbs_dg_pop_age_0_14",
        "indicator": "pop_age_0_14",
        "dbcode": "fsnd",
        "catalog_id": "5a4602c60d764cc6adc7d88d9b512efc",
        "indicator_id": "c5ef6db9cb894f8f8402e0d0bccee615",
        "indicator_ek": "1176501057478-601020100002|fd645f085ac24732b78f2bc009206806",
        "unit": "人",
        "caliber": "人口抽样调查样本数",
        "start_year": 2000,
        "update_frequency_days": 365,
        "priority": 6,
    },
    {
        "dataset_key": "nbs_dg_pop_age_15_64",
        "indicator": "pop_age_15_64",
        "dbcode": "fsnd",
        "catalog_id": "5a4602c60d764cc6adc7d88d9b512efc",
        "indicator_id": "0ba22c830b97417eb524c44473738dce",
        "indicator_ek": "117650157468-601020100002|fd645f085ac24732b78f2bc009206806",
        "unit": "人",
        "caliber": "人口抽样调查样本数",
        "start_year": 2000,
        "update_frequency_days": 365,
        "priority": 6,
    },
    {
        "dataset_key": "nbs_dg_pop_age_65_plus",
        "indicator": "pop_age_65_plus",
        "dbcode": "fsnd",
        "catalog_id": "5a4602c60d764cc6adc7d88d9b512efc",
        "indicator_id": "7c25a7d860b7449ea612223ad2d749c0",
        "indicator_ek": "107720102145-601020100002|fd645f085ac24732b78f2bc009206806",
        "unit": "人",
        "caliber": "人口抽样调查样本数",
        "start_year": 2000,
        "update_frequency_days": 365,
        "priority": 6,
    },
    {
        "dataset_key": "nbs_dg_dep_total",
        "indicator": "dep_total",
        "dbcode": "fsnd",
        "catalog_id": "5a4602c60d764cc6adc7d88d9b512efc",
        "indicator_id": "15ceea1529d740a59ab5924ba52d0e29",
        "indicator_ek": "601020100002|354e9d1921f54a4f9a52344910b45d5e",
        "unit": "%",
        "caliber": "总抚养比",
        "start_year": 2000,
        "update_frequency_days": 365,
        "priority": 7,
    },
    {
        "dataset_key": "nbs_dg_dep_youth",
        "indicator": "dep_youth",
        "dbcode": "fsnd",
        "catalog_id": "5a4602c60d764cc6adc7d88d9b512efc",
        "indicator_id": "4d05890bf715430cb8d2c626863b22a6",
        "indicator_ek": "601020100002-601070100001|354e9d1921f54a4f9a52344910b45d5e",
        "unit": "%",
        "caliber": "少年儿童抚养比",
        "start_year": 2000,
        "update_frequency_days": 365,
        "priority": 7,
    },
    {
        "dataset_key": "nbs_dg_dep_old",
        "indicator": "dep_old",
        "dbcode": "fsnd",
        "catalog_id": "5a4602c60d764cc6adc7d88d9b512efc",
        "indicator_id": "d65bc0f04b2e4f3aac70a02c33ce7e56",
        "indicator_ek": "601020100002-601070100002|354e9d1921f54a4f9a52344910b45d5e",
        "unit": "%",
        "caliber": "老年人口抚养比",
        "start_year": 2000,
        "update_frequency_days": 365,
        "priority": 7,
    },
]

# 经管之家「中国省级综合数据库 6.0」 ships as an Excel attachment behind login.
# Drop the downloaded workbook into data/data_update/inbox/; the ExcelInboxSource
# auto-detects structure. filename_hint drives indicator recognition.
PINGGU_FILE_HINTS = {
    "gdp": ["gdp", "生产总值", "经济"],
    "gdp_per_capita": ["人均gdp", "人均生产总值", "per_capita"],
    "gdp_growth": ["增速", "增长率", "增长指数"],
    "pop_total": ["人口", "population", "常住人口"],
    "pop_urban": ["城镇化", "城镇人口", "urban"],
    "birth_rate": ["出生率", "birth"],
    "death_rate": ["死亡率", "death"],
}

# Jiang Tong team (NUIST) gridded datasets. Each entry is resolved against
# GRID_BASE_URL; year is parsed from the file name. Without a configured
# boundary file the adapter still downloads/registers/incremental-checks the
# archives; province-level aggregation runs once china_provinces.geojson exists.
GRID_DATASETS = [
    {
        "dataset_key": "jiang_grid_population",
        "indicator": "pop_total",
        "variable": "population",
        "path_tmpl": "population/{year}.tif",
        "agg": "sum",
        "unit": "人",
        "scale": 1.0,
        "caliber": "格点人口聚合",
        "update_frequency_days": 365,
        "priority": 6,
        "year_regex": r"(19|20)\d{2}",
    },
]

# Source priority for fusion: official > academic > gridded-derived.
SOURCE_FUSION_PRIORITY = {
    "nbs": 100,
    "nbs_dg": 100,
    "pinggu": 60,
    "jiang_grid": 40,
    "manual": 30,
}

# Quality rule thresholds
QUALITY_RULES = {
    "gdp":           {"min": 0, "max": 2000000.0, "yoy_abs_pct": 0.35},
    "gdp_per_capita": {"min": 0, "max": 4_000_000.0, "yoy_abs_pct": 0.30},
    "gdp_growth":    {"min": -50.0, "max": 150.0, "yoy_abs_pct": 0.40},
    "pop_total":     {"min": 0, "max": 120000.0, "yoy_abs_pct": 0.10},
    "pop_urban":     {"min": 0, "max": 100.0, "yoy_abs_pct": 0.15},
    "pop_urban_stock": {"min": 0, "max": 120000.0, "yoy_abs_pct": 0.10},
    "birth_rate":    {"min": 0.0, "max": 60.0, "yoy_abs_pct": 0.50},
    "death_rate":    {"min": 0.0, "max": 40.0, "yoy_abs_pct": 0.50},
    # Sample-survey counts: only non-negativity is checked -- the sampling
    # fraction changes 10x in census years (2005/2015), so a YoY rule would
    # raise false alarms on an expected survey-design jump.
    "pop_sample_total": {"min": 0.0, "max": 2_000_000.0},
    "pop_age_0_14":  {"min": 0.0, "max": 800_000.0},
    "pop_age_15_64": {"min": 0.0, "max": 1_600_000.0},
    "pop_age_65_plus": {"min": 0.0, "max": 500_000.0},
    "dep_total":     {"min": 10.0, "max": 120.0, "yoy_abs_pct": 0.40},
    "dep_youth":     {"min": 5.0, "max": 100.0, "yoy_abs_pct": 0.40},
    "dep_old":       {"min": 5.0, "max": 80.0, "yoy_abs_pct": 0.40},
}

# Minimum rows before ML components activate (otherwise rules only)
ML_MIN_SAMPLES = 30
RANKER_MIN_SAMPLES = 20


def load_overrides() -> dict:
    """Return user overrides from source_mapping.json ({} when absent)."""
    if not os.path.exists(DATA_UPDATE_CONFIG_FILE):
        return {}
    try:
        with open(DATA_UPDATE_CONFIG_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def nbs_datasets() -> list[dict]:
    ov = load_overrides()
    custom = ov.get("nbs_datasets")
    return custom if isinstance(custom, list) and custom else NBS_DATASETS


def nbs_dg_datasets() -> list[dict]:
    ov = load_overrides()
    custom = ov.get("nbs_dg_datasets")
    return custom if isinstance(custom, list) and custom else NBS_DG_DATASETS


def grid_datasets() -> list[dict]:
    ov = load_overrides()
    custom = ov.get("grid_datasets")
    return custom if isinstance(custom, list) and custom else GRID_DATASETS
