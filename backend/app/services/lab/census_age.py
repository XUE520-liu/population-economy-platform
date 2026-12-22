# -*- coding: utf-8 -*-
"""Census-year age-structure overlay for the Lab time machine.

The annual NBS sample survey has no age-composition cells in census years
(2010 sixth census, 2020 seventh census). The census yearbooks themselves
do publish province-level 0-14 / 15-64 / 65+ population and shares. Those
official workbooks are extracted once by ``scripts/build_census_age.py``
into an auditable frozen CSV (``data/lab_census/``); this module reads
that CSV so :mod:`age` can serve real census data instead of leaving the
census years blank.

Caliber difference (surfaced to the UI): census figures cover the whole
population at the census reference instant, whereas every other year is a
1-per-mille sample survey. The two are structurally comparable shares but
must not be presented as the same instrument. 2010 dependency ratios are
the census-published values; the 2020 yearbook omits them, so they are
computed from the census age bands with the standard definition.
"""
from __future__ import annotations

import os
import threading

import pandas as pd

from app.services.data_update import config as du_config

CSV_PATH = os.path.join(du_config.DATA_DIR, "lab_census",
                        "age_structure_census.csv")

CENSUS_YEARS: tuple[int, ...] = (2010, 2020)

CENSUS_ROUND_LABEL = {"sixth": "第六次全国人口普查（2010年）",
                      "seventh": "第七次全国人口普查（2020年）"}

CENSUS_CALIBER_NOTE = (
    "2010、2020年为人口普查年，未开展人口变动情况抽样调查，这两年的年龄"
    "构成与抚养比改用全国人口普查资料（普查时点全覆盖口径，与常规年份1‰"
    "抽样调查为不同调查方式，三段占比可用于观察结构转折，但不应与抽样年"
    "份直接作精度对比）。2010年抚养比为普查公布值；2020年普查资料未公布"
    "分省抚养比，由普查年龄别人口按标准定义（非劳动年龄人口/15-64岁劳动"
    "年龄人口）计算。"
)

_lock = threading.Lock()
_frame: pd.DataFrame | None = None


def _load() -> pd.DataFrame:
    global _frame
    if _frame is not None:
        return _frame
    with _lock:
        if _frame is None:
            df = pd.read_csv(CSV_PATH, dtype={"province_code": str})
            df["province_code"] = df["province_code"].str.zfill(6)
            df["year"] = df["year"].astype(int)
            _frame = df
        return _frame


def is_census_year(year: int) -> bool:
    return int(year) in CENSUS_YEARS


def years() -> list[int]:
    return list(CENSUS_YEARS)


def available() -> bool:
    return os.path.exists(CSV_PATH)


def _row(province_code: str, year: int) -> dict | None:
    df = _load()
    sub = df[(df["province_code"] == str(province_code).zfill(6))
             & (df["year"] == int(year))]
    if sub.empty:
        return None
    r = sub.iloc[0].to_dict()
    r["round_label"] = CENSUS_ROUND_LABEL.get(r.get("census_round"), "")
    return r


def province_row(province_code: str, year: int) -> dict | None:
    """Raw census row for one province (or 000000 national) and year."""
    return _row(province_code, year)


def province_rows(province_code: str) -> list[dict]:
    """All census rows for one province, in chronological order."""
    df = _load()
    sub = df[df["province_code"] == str(province_code).zfill(6)]
    out = []
    for _, r in sub.sort_values("year").iterrows():
        d = r.to_dict()
        d["round_label"] = CENSUS_ROUND_LABEL.get(d.get("census_round"), "")
        out.append(d)
    return out


def snapshot(year: int) -> list[dict]:
    """31 mainland-province census rows for one census year."""
    df = _load()
    sub = df[(df["year"] == int(year))
             & (df["province_code"] != "000000")].sort_values("province_code")
    out = []
    for _, r in sub.iterrows():
        d = r.to_dict()
        d["round_label"] = CENSUS_ROUND_LABEL.get(d.get("census_round"), "")
        out.append(d)
    return out


def sources() -> list[dict]:
    """Provenance for the UI / audit trail."""
    df = _load()
    out = []
    for _, r in (df[df["province_code"] == "000000"]
                 .sort_values("year")).iterrows():
        out.append({
            "year": int(r["year"]),
            "census_round": r["census_round"],
            "round_label": CENSUS_ROUND_LABEL.get(r["census_round"], ""),
            "table": r["source_table"],
            "dependency_source": r["dependency_source"],
            "url": r["source_url"],
        })
    return out
