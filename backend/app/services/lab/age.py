# -*- coding: utf-8 -*-
"""Age-structure time machine service.

The silver panel carries the national population *sample survey* counts in
three age bands (0-14 / 15-64 / 65+) plus the three official dependency
ratios. The sample counts are NOT population totals (annual survey is 1 per
mille; 2005 and 2015 are 1% census-style surveys), so this layer only
derives age-band SHARES from them and never returns the raw counts as
absolute population. Dependency ratios are served as published.

Aging stages follow the UN convention on the 65+ share:

* ``young``      < 7%   年轻型人口
* ``aging``      7-14%  老龄化社会
* ``aged``       14-20% 老龄社会
* ``super_aged`` >= 20% 超老龄社会
"""
from __future__ import annotations

import pandas as pd

from . import census_age, common

# Sample-count columns (intermediate) and published ratio columns.
SAMPLE_COLS = ("pop_sample_total", "pop_age_0_14",
               "pop_age_15_64", "pop_age_65_plus")
RATIO_COLS = ("dep_total", "dep_youth", "dep_old")
SHARE_COLS = ("share_0_14", "share_15_64", "share_65_plus")

AGE_START_YEAR = 2002
AGE_END_YEAR = 2024

# Instrument tag carried on every yearly record so the UI can mark census
# years (whole-population census) distinctly from the 1-per-mille survey.
BASIS_SURVEY = "sample_survey"
BASIS_CENSUS = "census"

STAGES: list[dict] = [
    {"key": "young", "label": "年轻型", "min": None, "max": 7.0,
     "desc": "65岁及以上人口占比低于7%"},
    {"key": "aging", "label": "老龄化社会", "min": 7.0, "max": 14.0,
     "desc": "65岁及以上人口占比达到7%"},
    {"key": "aged", "label": "老龄社会", "min": 14.0, "max": 20.0,
     "desc": "65岁及以上人口占比达到14%"},
    {"key": "super_aged", "label": "超老龄社会", "min": 20.0, "max": None,
     "desc": "65岁及以上人口占比达到20%"},
]

CALIBER_NOTE = (
    "常规年份年龄结构基于国家统计局人口变动情况抽样调查（1‰，2005与2015年"
    "为1%大样本），三段占比由同口径抽样人数派生，仅反映结构、不代表绝对"
    "人口规模，抚养比为国家统计局发布值。2010、2020年为人口普查年，未开展"
    "常规抽样调查，这两年改用全国人口普查资料的分省年龄构成（普查时点全"
    "覆盖口径），图中以普查标记区分；两种调查口径的占比可用于观察结构，"
    "但不宜直接作精度对比。"
)
DISCLAIMER = (
    "阶段划分依据联合国常用标准对抽样调查与人口普查历史数据的归类，仅"
    "用于结构观察，不构成人口政策或养老规划建议。"
)


def gap_reason(year: int) -> str:
    """User-facing explanation when a census year is genuinely unavailable."""
    return (f"{int(year)}年为人口普查年，普查年龄构成数据暂未载入，"
            f"该年曲线留空。")


def stage_of(share65: float | None) -> str | None:
    if share65 is None or pd.isna(share65):
        return None
    if share65 >= 20.0:
        return "super_aged"
    if share65 >= 14.0:
        return "aged"
    if share65 >= 7.0:
        return "aging"
    return "young"


def stage_label(key: str | None) -> str | None:
    if key is None:
        return None
    for s in STAGES:
        if s["key"] == key:
            return s["label"]
    return None


def _blank_year(year: int) -> dict:
    """Placeholder record for a year with neither survey nor census data."""
    return {
        "year": int(year),
        "share_0_14": None, "share_15_64": None, "share_65_plus": None,
        "dep_total": None, "dep_youth": None, "dep_old": None,
        "aging_stage": None, "aging_stage_label": None,
        "sample_survey_pct": None, "is_gap": True,
        "data_basis": None, "census_round": None,
        "census_round_label": None, "dependency_source": None,
    }


def _year_row(row: pd.Series) -> dict:
    """Build one API year record from a wide-panel sample-survey row."""
    total = row.get("pop_sample_total")
    bands = {
        "share_0_14": row.get("pop_age_0_14"),
        "share_15_64": row.get("pop_age_15_64"),
        "share_65_plus": row.get("pop_age_65_plus"),
    }
    shares: dict[str, float | None] = {}
    for key, v in bands.items():
        if (total is not None and not pd.isna(total) and total > 0
                and v is not None and not pd.isna(v)):
            shares[key] = round(float(v) / float(total) * 100.0, 2)
        else:
            shares[key] = None

    ratios: dict[str, float | None] = {}
    for col in RATIO_COLS:
        v = row.get(col)
        ratios[col] = None if v is None or pd.isna(v) else round(float(v), 2)

    s65 = shares["share_65_plus"]
    stage = stage_of(s65)
    return {
        "year": int(row["year"]),
        **shares,
        **ratios,
        "aging_stage": stage,
        "aging_stage_label": stage_label(stage),
        "sample_survey_pct": 1.0 if int(row["year"]) in (2005, 2015) else 0.1,
        "is_gap": False,
        "data_basis": BASIS_SURVEY,
        "census_round": None, "census_round_label": None,
        "dependency_source": "official_published",
    }


def _census_record(raw: dict) -> dict:
    """Build an API year record from a frozen census-yearbook row."""
    s65 = round(float(raw["share_65_plus"]), 2)
    stage = stage_of(s65)
    return {
        "year": int(raw["year"]),
        "share_0_14": round(float(raw["share_0_14"]), 2),
        "share_15_64": round(float(raw["share_15_64"]), 2),
        "share_65_plus": s65,
        "dep_total": round(float(raw["dep_total"]), 2),
        "dep_youth": round(float(raw["dep_youth"]), 2),
        "dep_old": round(float(raw["dep_old"]), 2),
        "aging_stage": stage,
        "aging_stage_label": stage_label(stage),
        "sample_survey_pct": None,
        "is_gap": False,
        "data_basis": BASIS_CENSUS,
        "census_round": raw.get("census_round"),
        "census_round_label": raw.get("round_label"),
        "dependency_source": raw.get("dependency_source"),
    }


def _census_enabled(census: bool) -> bool:
    return bool(census) and census_age.available()


def age_series(province_code: str, start: int | None = None,
               end: int | None = None,
               panel: pd.DataFrame | None = None,
               census: bool = True) -> dict | None:
    """Full age-structure trajectory for one province, 2002-2024.

    Sample-survey years come from the panel; census years (2010/2020) are
    overlaid with the frozen census yearbook rows when ``census`` is on.
    """
    panel = panel if panel is not None else common.get_panel()
    needed = set(SAMPLE_COLS) | set(RATIO_COLS)
    if not needed.issubset(panel.columns):
        missing = sorted(needed - set(panel.columns))
        raise RuntimeError(f"年龄结构指标缺失: {','.join(missing)}")

    use_census = _census_enabled(census)
    sub = panel[panel["province_code"] == str(province_code)]
    if start is not None:
        sub = sub[sub["year"] >= int(start)]
    if end is not None:
        sub = sub[sub["year"] <= int(end)]
    sub = sub.sort_values("year")
    # only years where the age survey actually has data
    sub = sub[sub["pop_sample_total"].notna()]
    if sub.empty:
        # unknown province must still 404 when it has no census rows either
        if not use_census or not census_age.province_rows(province_code):
            return None

    real = [_year_row(r) for _, r in sub.iterrows()]
    province_name = (str(sub.iloc[-1]["province_name"]) if not sub.empty
                     else str(province_code))

    survey_years = {r["year"] for r in real}
    if real:
        y0, y1 = real[0]["year"], real[-1]["year"]
    else:
        cy = [y for y in census_age.years()
              if (start is None or y >= int(start))
              and (end is None or y <= int(end))]
        if not cy:
            return None
        y0, y1 = min(cy), max(cy)

    records = []
    for yr in range(y0, y1 + 1):
        if yr in survey_years:
            records.append(next(r for r in real if r["year"] == yr))
        elif use_census and census_age.is_census_year(yr):
            raw = census_age.province_row(province_code, yr)
            records.append(_census_record(raw) if raw else _blank_year(yr))
        else:
            records.append(_blank_year(yr))

    milestones: dict[str, int | None] = {
        "first_aging_year": None, "first_aged_year": None,
        "first_super_aged_year": None,
    }
    for rec in records:
        s65 = rec["share_65_plus"]
        if s65 is None:
            continue
        if milestones["first_aging_year"] is None and s65 >= 7.0:
            milestones["first_aging_year"] = rec["year"]
        if milestones["first_aged_year"] is None and s65 >= 14.0:
            milestones["first_aged_year"] = rec["year"]
        if milestones["first_super_aged_year"] is None and s65 >= 20.0:
            milestones["first_super_aged_year"] = rec["year"]

    latest = next((r for r in reversed(records) if not r["is_gap"]),
                  records[-1])
    return {
        "province_code": str(province_code),
        "province_name": province_name,
        "start_year": y0,
        "end_year": y1,
        "available_years": [r["year"] for r in records if not r["is_gap"]],
        "gap_years": [r["year"] for r in records if r["is_gap"]],
        "census_years": [r["year"] for r in records
                         if r.get("data_basis") == BASIS_CENSUS],
        "latest": latest,
        "milestones": milestones,
        "series": records,
    }


def age_snapshot(year: int, panel: pd.DataFrame | None = None,
                 census: bool = True) -> dict:
    """One-year cross section of all provinces ranked by 65+ share.

    Census years use the census yearbook cross section; if that overlay is
    unavailable they degrade to an explicit gap (never an out-of-range 404).
    """
    panel = panel if panel is not None else common.get_panel()
    year = int(year)
    use_census = _census_enabled(census)

    if use_census and census_age.is_census_year(year):
        rows = census_age.snapshot(year)
        provinces = []
        for raw in rows:
            rec = _census_record(raw)
            rec["province_code"] = raw["province_code"]
            rec["province_name"] = raw["province_name"]
            provinces.append(rec)
        provinces.sort(key=lambda x: (x["share_65_plus"] is None,
                                      -(x["share_65_plus"] or 0)))
        for i, rec in enumerate(provinces, start=1):
            rec["rank_65_plus"] = i
        return {"year": year, "provinces": provinces, "gap": False,
                "gap_reason": None, "data_basis": BASIS_CENSUS,
                "census_round": provinces[0]["census_round"]
                if provinces else None,
                "census_round_label": provinces[0]["census_round_label"]
                if provinces else None}

    coverage = year_range(panel, census=census)
    is_gap = year in set(coverage["gap_years"])
    sub = panel[(panel["year"] == year)
                & panel["pop_sample_total"].notna()].copy()
    provinces = []
    for _, row in sub.iterrows():
        rec = _year_row(row)
        rec["province_code"] = row["province_code"]
        rec["province_name"] = row["province_name"]
        provinces.append(rec)
    provinces.sort(key=lambda x: (x["share_65_plus"] is None,
                                  -(x["share_65_plus"] or 0)))
    for i, rec in enumerate(provinces, start=1):
        rec["rank_65_plus"] = i if rec["share_65_plus"] is not None else None
    return {"year": year, "provinces": provinces,
            "gap": is_gap,
            "gap_reason": gap_reason(year) if is_gap else None,
            "data_basis": BASIS_SURVEY if provinces else None,
            "census_round": None, "census_round_label": None}


def year_range(panel: pd.DataFrame | None = None,
               census: bool = True) -> dict:
    """Coverage of survey years plus census-overlay years."""
    panel = panel if panel is not None else common.get_panel()
    use_census = _census_enabled(census)
    census_yrs = census_age.years() if use_census else []
    if "pop_sample_total" not in panel.columns:
        yrs = list(census_yrs)
    else:
        survey_yrs = [int(y) for y in
                      panel.loc[panel["pop_sample_total"].notna(),
                                "year"].unique()]
        yrs = sorted(set(survey_yrs) | set(census_yrs))
    if not yrs:
        return {"start_year": AGE_START_YEAR, "end_year": AGE_END_YEAR,
                "available_years": [], "gap_years": [],
                "census_years": []}
    have = set(yrs)
    gaps = [y for y in range(yrs[0], yrs[-1] + 1) if y not in have]
    return {"start_year": yrs[0], "end_year": yrs[-1],
            "available_years": yrs, "gap_years": gaps,
            "census_years": [y for y in census_yrs if yrs[0] <= y <= yrs[-1]]}


def meta(panel: pd.DataFrame | None = None,
         census: bool = True) -> dict:
    use_census = _census_enabled(census)
    payload = {
        "stages": STAGES,
        "caliber_note": CALIBER_NOTE if use_census else (
            CALIBER_NOTE + "（当前未载入普查资料，普查年留空。）"),
        "disclaimer": DISCLAIMER,
        "bands": [
            {"key": "share_0_14", "label": "0-14岁", "color": "#5b8ff9"},
            {"key": "share_15_64", "label": "15-64岁", "color": "#61ddaa"},
            {"key": "share_65_plus", "label": "65岁及以上",
             "color": "#f6bd16"},
        ],
        "ratios": [
            {"key": "dep_youth", "label": "少年儿童抚养比",
             "color": "#5b8ff9"},
            {"key": "dep_old", "label": "老年人口抚养比", "color": "#f6bd16"},
            {"key": "dep_total", "label": "总抚养比", "color": "#ff6b6b"},
        ],
        "census_note": census_age.CENSUS_CALIBER_NOTE if use_census else None,
        "census_sources": census_age.sources() if use_census else [],
        **year_range(panel, census=census),
    }
    return payload
