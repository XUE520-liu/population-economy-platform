# -*- coding: utf-8 -*-
"""Shared data access and metadata for the City Future Lab services.

The lab reads the fused silver panel produced by the data-update pipeline
(``data/data_update/panel.duckdb``, table ``silver_panel``) through a
read-only DuckDB connection with a small TTL cache, and derives two
presentation-level indicators on the fly:

* ``urban_rate``     urbanization rate (%) = pop_urban_stock / pop_total * 100
* ``gdp_per_capita_check`` is intentionally NOT exposed; the portal ships the
  official per-capita GDP directly.

All user-facing disclaimer texts live here so API responses and frontend
pages always carry the same wording.
"""
from __future__ import annotations

import os
import threading
import time

import duckdb
import pandas as pd

from app.services.data_update import config as du_config

# --------------------------------------------------------------------------- #
# Paths & disclaimers
# --------------------------------------------------------------------------- #
LAB_PARQUET_DIR = os.path.join(du_config.PARQUET_DIR, "lab")
MODEL_CACHE_LAB_DIR = os.path.join(du_config.MODEL_DIR, "lab")

DISCLAIMER_FORECAST = (
    "预测结果为基于历史数据的统计外推，置信区间仅表示模型不确定性，"
    "不构成任何政策建议。"
)
DISCLAIMER_CAUSAL = (
    "以下贡献度反映的是模型关注点，不等于因果关系。"
)

PANEL_TTL_SECONDS = 300

# --------------------------------------------------------------------------- #
# Indicator metadata (drives frontend rendering; missing data renders less)
# --------------------------------------------------------------------------- #
INDICATOR_META: dict[str, dict] = {
    "gdp": {
        "label": "地区生产总值", "short": "GDP", "unit": "亿元",
        "caliber": "地区生产总值", "derived": False,
        "description": "现行价地区生产总值（第五次全国经济普查修订后口径）",
    },
    "gdp_per_capita": {
        "label": "人均地区生产总值", "short": "人均GDP", "unit": "元",
        "caliber": "人均地区生产总值", "derived": False,
        "description": "地区生产总值与年平均常住人口之比",
    },
    "pop_total": {
        "label": "年末常住人口", "short": "常住人口", "unit": "万人",
        "caliber": "常住人口", "derived": False,
        "description": "年末常住人口总量",
    },
    "pop_urban_stock": {
        "label": "城镇常住人口", "short": "城镇人口", "unit": "万人",
        "caliber": "城镇人口", "derived": False,
        "description": "居住在城镇范围内的全部常住人口（2005 年起有连续数据）",
    },
    "urban_rate": {
        "label": "城镇化率", "short": "城镇化率", "unit": "%",
        "caliber": "城镇人口/常住人口", "derived": True,
        "description": "由城镇常住人口与常住人口派生（%）",
    },
    "birth_rate": {
        "label": "人口出生率", "short": "出生率", "unit": "‰",
        "caliber": "人口出生率", "derived": False,
        "description": "年出生人数与年平均总人口之比（‰）",
    },
    "death_rate": {
        "label": "人口死亡率", "short": "死亡率", "unit": "‰",
        "caliber": "人口死亡率", "derived": False,
        "description": "年死亡人数与年平均总人口之比（‰）",
    },
}

# Indicators the lab exposes, in display order.
LAB_INDICATORS = list(INDICATOR_META)

# Rate-style indicators: scenario deltas shift the level directly (‰ / %).
RATE_INDICATORS = {"birth_rate", "death_rate", "urban_rate"}
# Stock-style indicators: scenario deltas act as extra annual growth (pct pts).
STOCK_INDICATORS = {"gdp", "gdp_per_capita", "pop_total", "pop_urban_stock"}

# Forecast targets supported in P0.
FORECAST_TARGETS = ["pop_total", "gdp", "gdp_per_capita", "birth_rate",
                    "death_rate", "urban_rate"]

# Radar dimensions for the province identity card (order matters).
RADAR_DIMENSIONS = ["gdp_per_capita", "urban_rate", "pop_total",
                    "gdp", "birth_rate", "death_rate"]


# --------------------------------------------------------------------------- #
# Panel access (read-only, TTL-cached)
# --------------------------------------------------------------------------- #
_panel_cache: dict = {"df": None, "loaded_at": 0.0, "lock": threading.Lock()}


def _connect():
    return duckdb.connect(du_config.DUCKDB_PATH, read_only=True)


def _load_panel() -> pd.DataFrame:
    con = _connect()
    try:
        df = con.execute(
            "SELECT province_code, province_name, year, indicator, value, unit "
            "FROM silver_panel").fetchdf()
    finally:
        con.close()
    # derive urbanization rate
    wide = df.pivot_table(
        index=["province_code", "province_name", "year"],
        columns="indicator", values="value", aggfunc="mean").reset_index()
    if {"pop_urban_stock", "pop_total"}.issubset(wide.columns):
        mask = (wide["pop_urban_stock"].notna()
                & wide["pop_total"].notna()
                & (wide["pop_total"] > 0))
        wide.loc[mask, "urban_rate"] = (
            wide.loc[mask, "pop_urban_stock"] / wide.loc[mask, "pop_total"]
            * 100.0)
    return wide


def get_panel(force: bool = False) -> pd.DataFrame:
    """Return the wide province-year panel (one column per indicator)."""
    now = time.monotonic()
    if (not force and _panel_cache["df"] is not None
            and now - _panel_cache["loaded_at"] < PANEL_TTL_SECONDS):
        return _panel_cache["df"]
    with _panel_cache["lock"]:
        now = time.monotonic()
        if (not force and _panel_cache["df"] is not None
                and now - _panel_cache["loaded_at"] < PANEL_TTL_SECONDS):
            return _panel_cache["df"]
        df = _load_panel()
        _panel_cache["df"] = df
        _panel_cache["loaded_at"] = now
        return df


def invalidate_panel_cache() -> None:
    """Drop the cached panel (call after a data-update batch finishes)."""
    with _panel_cache["lock"]:
        _panel_cache["df"] = None
        _panel_cache["loaded_at"] = 0.0


# --------------------------------------------------------------------------- #
# Read helpers used by routers
# --------------------------------------------------------------------------- #
def available_indicators(panel: pd.DataFrame | None = None) -> list[dict]:
    """Indicator metadata for indicators actually present in the panel."""
    panel = panel if panel is not None else get_panel()
    out = []
    for key in LAB_INDICATORS:
        meta = INDICATOR_META[key]
        present = key in panel.columns and panel[key].notna().any()
        if not present:
            continue
        sub = panel[[key]].dropna()
        out.append({
            "key": key, **meta,
            "start_year": int(panel.loc[panel[key].notna(), "year"].min()),
            "end_year": int(panel.loc[panel[key].notna(), "year"].max()),
            "n_provinces": int(
                panel.loc[panel[key].notna(), "province_code"].nunique()),
        })
    return out


def list_provinces(panel: pd.DataFrame | None = None) -> list[dict]:
    panel = panel if panel is not None else get_panel()
    rows = []
    for (code, name), grp in panel.groupby(
            ["province_code", "province_name"], sort=True):
        rows.append({
            "code": code, "name": name,
            "start_year": int(grp["year"].min()),
            "end_year": int(grp["year"].max()),
            "indicators": [
                k for k in LAB_INDICATORS
                if k in grp.columns and grp[k].notna().any()],
        })
    return rows


def province_series(province_code: str, indicators: list[str] | None = None,
                    start: int | None = None, end: int | None = None,
                    panel: pd.DataFrame | None = None) -> list[dict]:
    """Long-form yearly series for one province."""
    panel = panel if panel is not None else get_panel()
    indicators = [i for i in (indicators or LAB_INDICATORS)
                  if i in INDICATOR_META]
    sub = panel[panel["province_code"] == str(province_code)]
    if start is not None:
        sub = sub[sub["year"] >= int(start)]
    if end is not None:
        sub = sub[sub["year"] <= int(end)]
    sub = sub.sort_values("year")
    out = []
    for _, row in sub.iterrows():
        item: dict = {"year": int(row["year"])}
        for ind in indicators:
            v = row.get(ind)
            item[ind] = None if pd.isna(v) else round(float(v), 4)
        out.append(item)
    return out


def snapshot(year: int, panel: pd.DataFrame | None = None) -> dict:
    """Single-year cross section: value + YoY per province and indicator."""
    panel = panel if panel is not None else get_panel()
    year = int(year)
    cur = panel[panel["year"] == year]
    prev = panel[panel["year"] == year - 1].set_index("province_code")
    provinces = []
    for _, row in cur.iterrows():
        code = row["province_code"]
        p = prev.loc[code] if code in prev.index else None
        items = []
        for ind in LAB_INDICATORS:
            v = row.get(ind)
            if pd.isna(v):
                continue
            v_prev = p.get(ind) if p is not None else None
            yoy = None
            if v_prev is not None and not pd.isna(v_prev) and v_prev != 0:
                yoy = round((float(v) - float(v_prev)) / abs(float(v_prev))
                            * 100.0, 2)
            items.append({"indicator": ind, "value": round(float(v), 4),
                          "yoy_pct": yoy})
        provinces.append({"province_code": code,
                          "province_name": row["province_name"],
                          "values": items})
    provinces.sort(key=lambda x: x["province_code"])
    return {"year": year, "provinces": provinces}


def profile(province_code: str, panel: pd.DataFrame | None = None) -> dict | None:
    """Aggregated identity-card payload for one province.

    Every indicator is evaluated on its own latest available year, because
    publication lags differ (e.g. GDP arrives before birth rates).
    """
    panel = panel if panel is not None else get_panel()
    sub = panel[panel["province_code"] == str(province_code)].sort_values("year")
    if sub.empty:
        return None
    province_name = str(sub.iloc[-1]["province_name"])
    latest_year = int(sub["year"].max())

    indicators = available_indicators(panel)
    latest_values: dict[str, float] = {}
    latest_years: dict[str, int] = {}
    raw_values: dict[str, float] = {}       # unrounded, for rank/radar math
    for ind in indicators:
        key = ind["key"]
        col = sub[["year", key]].dropna()
        if col.empty:
            continue
        r = col.iloc[-1]
        raw_values[key] = float(r[key])
        latest_values[key] = round(float(r[key]), 4)
        latest_years[key] = int(r["year"])

    # 5-year mean of the most recent <=5 years with data, per indicator
    mean_values: dict[str, float] = {}
    for ind in indicators:
        key = ind["key"]
        v = sub[["year", key]].dropna().tail(5)[key]
        if not v.empty:
            mean_values[key] = round(float(v.mean()), 4)

    # national ranking on each indicator's own latest year
    rank_values: dict[str, dict] = {}
    for ind in indicators:
        key = ind["key"]
        if key not in latest_values:
            continue
        yr = latest_years[key]
        cross = panel[panel["year"] == yr][["province_code", key]].dropna()
        if len(cross) < 3:
            continue
        # compare with the UNROUNDED value: a rounded value can sit strictly
        # below the province's own cross-section value and inflate the rank
        value = raw_values[key]
        if key == "death_rate":                 # lower is better
            better = int((cross[key] < value).sum())
        else:
            better = int((cross[key] > value).sum())
        rank_values[key] = {"rank": better + 1, "of": int(len(cross)),
                            "year": yr}

    # radar: min-max normalised latest values (0-100, higher = stronger)
    radar = []
    for key in RADAR_DIMENSIONS:
        if key not in latest_values or key not in panel.columns:
            continue
        yr = latest_years[key]
        cross = panel[panel["year"] == yr][key].dropna()
        if len(cross) < 3 or cross.max() == cross.min():
            continue
        norm = ((raw_values[key] - cross.min())
                / (cross.max() - cross.min()))
        if key == "death_rate":
            norm = 1.0 - norm
        radar.append({"indicator": key,
                      "score": round(float(max(0.0, min(1.0, norm)) * 100), 1),
                      "value": latest_values[key], "year": yr})

    history = province_series(province_code, panel=panel)
    return {
        "province_code": str(province_code),
        "province_name": province_name,
        "latest_year": latest_year,
        "latest_values": latest_values,
        "latest_years": latest_years,
        "mean_5y": mean_values,
        "rank": rank_values,
        "radar": radar,
        "history": history,
    }
