# -*- coding: utf-8 -*-
"""Canonical dictionaries for province panel data.

Every incoming record -- regardless of source -- is normalised to:

    province_code  GB/T 2260 six-digit prefix (e.g. 110000 = Beijing)
    province_name  official short name (e.g. 北京)
    indicator      internal indicator code (gdp / pop_total / ...)
    year           int
    value          float in the canonical unit of the indicator

Caliber (口径, e.g. 常住人口 vs 户籍人口) is preserved separately: values with
different calibers are NEVER merged by the fusion layer.
"""
from __future__ import annotations

import re

# --------------------------------------------------------------------------- #
# Provinces: code -> (official short name, aliases accepted in raw files)
# --------------------------------------------------------------------------- #
_PROVINCES: dict[str, tuple[str, tuple[str, ...]]] = {
    "110000": ("北京", ("北京市", "Beijing", "beijing")),
    "120000": ("天津", ("天津市", "Tianjin", "tianjin")),
    "130000": ("河北", ("河北省", "Hebei", "hebei")),
    "140000": ("山西", ("山西省", "Shanxi", "shanxi")),
    "150000": ("内蒙古", ("内蒙古自治区", "内蒙", "内蒙古省", "Inner Mongolia", "neimenggu")),
    "210000": ("辽宁", ("辽宁省", "Liaoning", "liaoning")),
    "220000": ("吉林", ("吉林省", "Jilin", "jilin")),
    "230000": ("黑龙江", ("黑龙江省", "Heilongjiang", "heilongjiang")),
    "310000": ("上海", ("上海市", "Shanghai", "shanghai")),
    "320000": ("江苏", ("江苏省", "Jiangsu", "jiangsu")),
    "330000": ("浙江", ("浙江省", "Zhejiang", "zhejiang")),
    "340000": ("安徽", ("安徽省", "Anhui", "anhui")),
    "350000": ("福建", ("福建省", "Fujian", "fujian")),
    "360000": ("江西", ("江西省", "Jiangxi", "jiangxi")),
    "370000": ("山东", ("山东省", "Shandong", "shandong")),
    "410000": ("河南", ("河南省", "Henan", "henan")),
    "420000": ("湖北", ("湖北省", "Hubei", "hubei")),
    "430000": ("湖南", ("湖南省", "Hunan", "hunan")),
    "440000": ("广东", ("广东省", "Guangdong", "guangdong")),
    "450000": ("广西", ("广西壮族自治区", "广西省", "广西自治区", "Guangxi", "guangxi")),
    "460000": ("海南", ("海南省", "Hainan", "hainan")),
    "500000": ("重庆", ("重庆市", "Chongqing", "chongqing")),
    "510000": ("四川", ("四川省", "Sichuan", "sichuan")),
    "520000": ("贵州", ("贵州省", "Guizhou", "guizhou")),
    "530000": ("云南", ("云南省", "Yunnan", "yunnan")),
    "540000": ("西藏", ("西藏自治区", "西藏省", "Tibet", "Xizang", "xizang")),
    "610000": ("陕西", ("陕西省", "Shaanxi", "shaanxi")),
    "620000": ("甘肃", ("甘肃省", "Gansu", "gansu")),
    "630000": ("青海", ("青海省", "Qinghai", "qinghai")),
    "640000": ("宁夏", ("宁夏回族自治区", "宁夏省", "宁夏自治区", "Ningxia", "ningxia")),
    "650000": ("新疆", ("新疆维吾尔自治区", "新疆省", "新疆自治区", "Xinjiang", "xinjiang")),
    # Aggregate / non-provincial rows published together with province tables
    "000000": ("全国", ("中国", "全国合计", "China", "Nation", "national")),
    "710000": ("台湾", ("台湾省", "Taiwan", "taiwan")),
    "810000": ("香港", ("香港特别行政区", "香港特区", "Hong Kong", "hongkong")),
    "820000": ("澳门", ("澳门特别行政区", "澳门特区", "Macao", "Macau", "macao")),
}

PROVINCE_NAME_BY_CODE: dict[str, str] = {c: v[0] for c, v in _PROVINCES.items()}

# Fast lookup tables built once
_ALIAS_TO_CODE: dict[str, str] = {}
for _code, (_name, _aliases) in _PROVINCES.items():
    _ALIAS_TO_CODE[_name] = _code
    for _a in _aliases:
        _ALIAS_TO_CODE[_a.strip().lower()] = _code

PROVINCE_CODES = set(PROVINCE_NAME_BY_CODE)
MAINLAND_PROVINCE_CODES = PROVINCE_CODES - {"000000", "710000", "810000", "820000"}

_NOISE = re.compile(r"[\s　*※注()（）\[\]【】]+")


def normalize_province(raw: str | None) -> tuple[str | None, str]:
    """Map a raw province label to (code, canonical short name).

    Returns (None, raw_text) when nothing matches; callers log the row as an
    unmapped-region quality finding instead of silently dropping it.
    """
    if raw is None:
        return None, ""
    text = str(raw).strip()
    if not text:
        return None, ""
    key = _NOISE.sub("", text).lower()
    # exact alias hit
    code = _ALIAS_TO_CODE.get(key) or _ALIAS_TO_CODE.get(str(text).strip().lower())
    if code:
        return code, PROVINCE_NAME_BY_CODE[code]
    # fuzzy: strip generic suffixes and match official-name prefix
    for alias, c in _ALIAS_TO_CODE.items():
        if len(alias) >= 2 and key.startswith(alias):
            return c, PROVINCE_NAME_BY_CODE[c]
    return None, text


# --------------------------------------------------------------------------- #
# Indicator dictionary
# --------------------------------------------------------------------------- #
INDICATORS: dict[str, dict] = {
    "gdp":            {"name_cn": "地区生产总值", "canonical_unit": "亿元",
                       "aliases": ["gdp", "地区生产总值", "国内生产总值", "生产总值", "grp"]},
    "gdp_per_capita": {"name_cn": "人均地区生产总值", "canonical_unit": "元",
                       "aliases": ["人均gdp", "人均地区生产总值", "人均生产总值", "gdp_per_capita", "per capitagdp"]},
    "gdp_growth":     {"name_cn": "GDP增长指数/增速", "canonical_unit": "%",
                       "aliases": ["gdp增长率", "gdp增速", "gdp增长指数", "地区生产总值指数", "gdp_growth", "经济增长率"]},
    "pop_total":      {"name_cn": "年末人口", "canonical_unit": "万人",
                       "aliases": ["人口", "总人口", "常住人口", "年末常住人口", "年末总人口", "population", "pop_total"]},
    "pop_urban":      {"name_cn": "城镇化率", "canonical_unit": "%",
                       "aliases": ["城镇化率", "城市化率", "城镇人口比重", "urban"]},
    "pop_urban_stock": {"name_cn": "城镇人口", "canonical_unit": "万人",
                        "aliases": ["城镇人口", "urban population", "pop_urban_stock"]},
    "birth_rate":     {"name_cn": "人口出生率", "canonical_unit": "‰",
                       "aliases": ["出生率", "人口出生率", "birth_rate", "cbr"]},
    "death_rate":     {"name_cn": "人口死亡率", "canonical_unit": "‰",
                       "aliases": ["死亡率", "人口死亡率", "death_rate", "cdr"]},
    # Age structure (population sample survey; sample counts kept in 人 and
    # only used to derive shares -- never interpreted as population totals).
    "pop_sample_total": {"name_cn": "抽样调查总人口(样本数)", "canonical_unit": "人",
                         "aliases": ["抽样总人口", "人口抽样调查总人口", "pop_sample_total"]},
    "pop_age_0_14":   {"name_cn": "0-14岁人口(抽样样本数)", "canonical_unit": "人",
                       "aliases": ["0-14岁人口", "014岁人口", "pop_age_0_14"]},
    "pop_age_15_64":  {"name_cn": "15-64岁人口(抽样样本数)", "canonical_unit": "人",
                       "aliases": ["15-64岁人口", "pop_age_15_64"]},
    "pop_age_65_plus": {"name_cn": "65岁及以上人口(抽样样本数)", "canonical_unit": "人",
                        "aliases": ["65岁及以上人口", "65岁以上人口", "pop_age_65_plus"]},
    "dep_total":      {"name_cn": "总抚养比", "canonical_unit": "%",
                       "aliases": ["总抚养比", "dep_total"]},
    "dep_youth":      {"name_cn": "少年儿童抚养比", "canonical_unit": "%",
                       "aliases": ["少年儿童抚养比", "少儿抚养比", "dep_youth"]},
    "dep_old":        {"name_cn": "老年人口抚养比", "canonical_unit": "%",
                       "aliases": ["老年人口抚养比", "老年抚养比", "dep_old"]},
}
_INDICATOR_ALIAS: dict[str, str] = {}
for code, meta in INDICATORS.items():
    _INDICATOR_ALIAS[code] = code
    for a in meta["aliases"]:
        _INDICATOR_ALIAS[_NOISE.sub("", a).lower()] = code


def normalize_indicator(raw: str | None) -> str | None:
    if raw is None:
        return None
    key = _NOISE.sub("", str(raw).strip()).lower()
    if key in _INDICATOR_ALIAS:
        return _INDICATOR_ALIAS[key]
    for alias, code in _INDICATOR_ALIAS.items():
        if len(alias) >= 3 and alias in key:
            return code
    return None


# --------------------------------------------------------------------------- #
# Unit normalisation
# --------------------------------------------------------------------------- #
# Multiplicative factor FROM the listed unit TO the canonical unit.
# Missing combinations return None -> quality finding, never a guessed factor.
_UNIT_FACTORS: dict[str, dict[str, float]] = {
    "gdp": {"亿元": 1.0, "万元": 1e-4, "元": 1e-8, "万亿元": 1e4, "亿": 1.0},
    "gdp_per_capita": {"元": 1.0, "万元": 1e4, "万元/人": 1e4, "元/人": 1.0},
    "gdp_growth": {"%": 1.0, "百分数": 1.0},
    "pop_total": {"万人": 1.0, "人": 1e-4, "亿人": 1e4, "千人": 1e-3, "万": 1.0},
    "pop_urban": {"%": 1.0, "百分数": 1.0},
    "pop_urban_stock": {"万人": 1.0, "人": 1e-4, "亿人": 1e4, "万": 1.0},
    "birth_rate": {"‰": 1.0, "千分点": 1.0, "%": 10.0},
    "death_rate": {"‰": 1.0, "千分点": 1.0, "%": 10.0},
    "pop_sample_total": {"人": 1.0, "万人": 1e4, "千人": 1e3},
    "pop_age_0_14": {"人": 1.0, "万人": 1e4, "千人": 1e3},
    "pop_age_15_64": {"人": 1.0, "万人": 1e4, "千人": 1e3},
    "pop_age_65_plus": {"人": 1.0, "万人": 1e4, "千人": 1e3},
    "dep_total": {"%": 1.0, "百分数": 1.0},
    "dep_youth": {"%": 1.0, "百分数": 1.0},
    "dep_old": {"%": 1.0, "百分数": 1.0},
}

_UNIT_NOISE = re.compile(r"[\s　（）()]+")


def convert_unit(value: float, indicator: str, raw_unit: str | None) -> tuple[float | None, str]:
    """Convert *value* from *raw_unit* to the indicator canonical unit.

    Returns (converted_value, canonical_unit); (None, canonical_unit) when the
    unit is unrecognised or the value looks like a missing placeholder.
    """
    meta = INDICATORS.get(indicator)
    if meta is None:
        return None, ""
    canonical = meta["canonical_unit"]
    if value is None:
        return None, canonical
    unit = (canonical if raw_unit is None or str(raw_unit).strip() == ""
            else _UNIT_NOISE.sub("", str(raw_unit).strip()))
    table = _UNIT_FACTORS.get(indicator, {})
    factor = table.get(unit)
    if factor is None:
        return None, canonical
    return float(value) * factor, canonical


# NBS publishes index (上年=100); consumers expect a growth rate in %.
def index_to_growth(value: float | None) -> float | None:
    if value is None:
        return None
    return value - 100.0


YEAR_RE = re.compile(r"^(19|20)\d{2}$")


def parse_year(raw) -> int | None:
    """Parse 2023 / '2023年' / 'YR2023' / 2023.0 into an int year."""
    if raw is None:
        return None
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        y = int(raw)
        return y if 1949 <= y <= 2100 else None
    m = re.search(r"(19|20)\d{2}", str(raw))
    if not m:
        return None
    y = int(m.group(0))
    return y if 1949 <= y <= 2100 else None
