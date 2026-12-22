# -*- coding: utf-8 -*-
"""Population & economy "weather forecast" signal service.

Each core indicator's latest year-over-year change is mapped to a traffic
light with an explicit, indicator-specific rule (the "good" direction is
not the same for birth rate and death rate):

    sunny  -- favorable / expanding
    cloudy -- flat or cooling
    rainy  -- contracting / worsening

Signals are computed for the 31-province aggregate and for every province,
along with an overall score and full history for time-scrubbing.
"""
from __future__ import annotations

import pandas as pd

from . import common

SIGNALS = ("sunny", "cloudy", "rainy")

SIGNAL_META = {
    "sunny": {"label": "晴", "emoji": "☀️",
              "color": "#f5a623", "bg": "#fff7e3",
              "desc": "向好 / 扩张"},
    "cloudy": {"emoji": "⛅", "label": "多云",
               "color": "#8a97a8", "bg": "#eef1f5",
               "desc": "走弱 / 横盘"},
    "rainy": {"emoji": "🌧️", "label": "雨",
              "color": "#3b7dd8", "bg": "#e6f0fc",
              "desc": "恶化 / 收缩"},
}

# kind: "pct"  = YoY percentage change; "diff" = absolute annual change in
# the indicator's own unit. Bounds are [sunny_min, cloudy_min]; below the
# second bound is rainy. "direction" flips the comparison for indicators
# whose increase is bad (death rate).
INDICATOR_RULES = {
    "pop_total": {"label": "常住人口", "unit": "万人", "kind": "pct",
                  "bounds": (0.05, -0.05), "direction": 1,
                  "rule": "同比增长0.05%以上为晴，减少超过0.05%为雨"},
    "gdp": {"label": "地区生产总值", "unit": "亿元", "kind": "pct",
            "bounds": (5.0, 0.0), "direction": 1,
            "rule": "实际名义同比增长5%以上为晴，负增长为雨"},
    "gdp_per_capita": {"label": "人均地区生产总值", "unit": "元",
                       "kind": "pct", "bounds": (5.0, 0.0), "direction": 1,
                       "rule": "同比增长5%以上为晴，负增长为雨"},
    "urban_rate": {"label": "城镇化率", "unit": "%", "kind": "diff",
                   "bounds": (0.5, 0.0), "direction": 1,
                   "rule": "一年提升0.5个百分点以上为晴，倒退为雨"},
    "birth_rate": {"label": "人口出生率", "unit": "‰", "kind": "diff",
                   "bounds": (0.0, -1.0), "direction": 1,
                   "rule": "出生率企稳回升为晴，一年下降超过1个千分点为雨"},
    "death_rate": {"label": "人口死亡率", "unit": "‰", "kind": "diff",
                   "bounds": (0.0, 1.0), "direction": -1,
                   "rule": "死亡率回落或持平为晴，一年上升超过1个千分点为雨"},
}
INDICATORS = tuple(INDICATOR_RULES)

CALIBER_NOTE = ("信号灯按最新两个可得年度的变化判定，不做未来预测；地区生产总值为名义增速，"
                "出生率/死亡率为各省年末人口加权的全国率。信号是对趋势方向的直观比喻，"
                "不等于学术景气指数，也不构成投资或政策建议。")
DISCLAIMER = ("本页所有信号均由国家统计局公布的省级历史数据按固定规则计算，"
              "不预测未来，仅供人口与经济研究参考。")

_SIGNAL_SCORE = {"sunny": 1, "cloudy": 0, "rainy": -1, None: 0}


# --------------------------------------------------------------------------- #
# Core mechanics
# --------------------------------------------------------------------------- #
def _classify(change: float | None, key: str) -> str | None:
    if change is None:
        return None
    rule = INDICATOR_RULES[key]
    b0, b1 = rule["bounds"]
    d = rule["direction"]
    # for reverse-direction indicators both bounds flip sign together
    sunny_min, cloudy_min = b0 * d, b1 * d
    x = float(change) * d
    if x >= sunny_min:
        return "sunny"
    if x >= cloudy_min:
        return "cloudy"
    return "rainy"


def _pct_change(cur: float, prev: float) -> float | None:
    if cur is None or prev is None or prev == 0:
        return None
    return round((cur - prev) / abs(prev) * 100.0, 3)


def _overall(signals: dict[str, str | None]) -> dict:
    scored = [s for s in signals.values() if s is not None]
    score = sum(_SIGNAL_SCORE[s] for s in scored)
    if not scored:
        overall = None
    elif score >= 2:
        overall = "sunny"
    elif score <= -2:
        overall = "rainy"
    else:
        overall = "cloudy"
    counts = {k: sum(1 for s in signals.values() if s == k) for k in SIGNALS}
    return {"signal": overall, "score": score,
            "n_available": len(scored), **counts}


def _series_from_frame(df: pd.DataFrame) -> list[dict]:
    """Per-year indicator values/changes/signals from a tidy frame that
    already contains the six indicator columns plus 'year'."""
    years = sorted(int(y) for y in df["year"].unique())
    prev_vals = None
    out = []
    for yr in years:
        row = df[df["year"] == yr]
        vals = {}
        for key in INDICATORS:
            v = row[key].dropna()
            vals[key] = float(v.iloc[0]) if not v.empty else None
        change, signal = {}, {}
        for key in INDICATORS:
            if prev_vals is not None and vals[key] is not None and \
                    prev_vals.get(key) is not None:
                if INDICATOR_RULES[key]["kind"] == "pct":
                    change[key] = _pct_change(vals[key], prev_vals[key])
                else:
                    change[key] = round(vals[key] - prev_vals[key], 3)
            else:
                change[key] = None
            signal[key] = _classify(change[key], key)
        out.append({"year": yr, "values": vals,
                    "changes": change, "signals": signal,
                    "overall": _overall(signal)})
        prev_vals = vals
    return out


def _as_of(series: list[dict], year: int | None) -> dict | None:
    if not series:
        return None
    if year is None:
        return series[-1]
    eligible = [r for r in series if r["year"] <= int(year)]
    return eligible[-1] if eligible else None


def pick_default_year(series: list[dict], min_lights: int = 5) -> int | None:
    """Latest year where enough lights are actually computable.

    Stock series (GDP/population) arrive earlier than social rates, so the
    bare latest year can carry only 3 of 6 lights; prefer the most recent
    year with broad coverage for a meaningful headline weather.
    """
    full = [r["year"] for r in series
            if sum(s is not None for s in r["signals"].values()) >= min_lights]
    if full:
        return full[-1]
    return series[-1]["year"] if series else None


def _detail_payload(series: list[dict], name: str, code: str,
                    year: int | None) -> dict | None:
    cur = _as_of(series, year)
    if cur is None:
        return None
    full_years = [r["year"] for r in series
                  if sum(s is not None for s in r["signals"].values()) >= 5]
    items = {}
    for key in INDICATORS:
        rule = INDICATOR_RULES[key]
        items[key] = {
            "label": rule["label"], "unit": rule["unit"],
            "value": cur["values"][key],
            "change": cur["changes"][key],
            "change_kind": rule["kind"],
            "signal": cur["signals"][key],
            "rule": rule["rule"],
        }
    return {"province_code": code, "province_name": name,
            "year": cur["year"], "items": items,
            "overall": cur["overall"], "series": series,
            "full_years": full_years,
            "latest_year": series[-1]["year"] if series else None}


# --------------------------------------------------------------------------- #
# Province level
# --------------------------------------------------------------------------- #
def _province_frame(panel: pd.DataFrame, code: str) -> pd.DataFrame:
    sub = panel[panel["province_code"] == str(code)].copy()
    sub = sub[["province_name", "year", *INDICATORS]]
    # per-capita GDP is recomputed from GDP / population where missing
    mask = sub["gdp_per_capita"].isna() & sub["gdp"].notna() & \
        sub["pop_total"].notna() & (sub["pop_total"] != 0)
    sub.loc[mask, "gdp_per_capita"] = (
        sub.loc[mask, "gdp"] * 10000.0 / sub.loc[mask, "pop_total"])
    return sub.sort_values("year")


def province_weather(province_code: str, year: int | None = None,
                     panel: pd.DataFrame | None = None) -> dict | None:
    panel = panel if panel is not None else common.get_panel()
    missing = [k for k in INDICATORS if k not in panel.columns]
    if missing:
        raise RuntimeError(f"信号灯指标缺失: {','.join(missing)}")
    sub = _province_frame(panel, province_code)
    if sub.empty:
        return None
    name = str(sub.iloc[-1]["province_name"])
    series = _series_from_frame(sub)
    if year is None:
        year = pick_default_year(series)
    return _detail_payload(series, name, str(province_code), year)


# --------------------------------------------------------------------------- #
# National aggregate (31-province) level
# --------------------------------------------------------------------------- #
def _national_frame(panel: pd.DataFrame) -> pd.DataFrame:
    g = panel[["province_code", "year", *INDICATORS]].copy()
    rows = []
    for yr, sub in g.groupby("year"):
        pop = sub["pop_total"].sum(min_count=1)
        gdp = sub["gdp"].sum(min_count=1)
        urban_stock = sub["pop_urban_stock"].sum(min_count=1) \
            if "pop_urban_stock" in sub.columns else None
        # population-weighted rates
        w = sub["pop_total"].fillna(0)
        wsum = w.sum()

        def wavg(col):
            vals = sub[col]
            ok = vals.notna() & sub["pop_total"].notna()
            if not ok.any() or wsum == 0:
                return None
            return float((vals[ok] * w[ok]).sum() / w[ok].sum())

        rows.append({
            "year": int(yr),
            "pop_total": float(pop) if pd.notna(pop) else None,
            "gdp": float(gdp) if pd.notna(gdp) else None,
            "gdp_per_capita": (float(gdp) * 10000.0 / float(pop)
                               if pd.notna(gdp) and pd.notna(pop) and pop else None),
            "urban_rate": (float(urban_stock) / float(pop) * 100.0
                           if urban_stock is not None and pop else None),
            "birth_rate": wavg("birth_rate"),
            "death_rate": wavg("death_rate"),
        })
    return pd.DataFrame(rows).sort_values("year")


def national_weather(year: int | None = None,
                     panel: pd.DataFrame | None = None) -> dict | None:
    panel = panel if panel is not None else common.get_panel()
    missing = [k for k in INDICATORS if k not in panel.columns]
    if missing:
        raise RuntimeError(f"信号灯指标缺失: {','.join(missing)}")
    df = _national_frame(panel)
    series = _series_from_frame(df)
    if year is None:
        year = pick_default_year(series)
    payload = _detail_payload(series, "全国（31省合计）", "", year)
    if payload is not None:
        payload["scope"] = "31个省级行政区合计/加权（不含港澳台）"
    return payload


# --------------------------------------------------------------------------- #
# Cross-section ranking
# --------------------------------------------------------------------------- #
def weather_ranking(year: int | None = None,
                    panel: pd.DataFrame | None = None) -> dict:
    panel = panel if panel is not None else common.get_panel()
    nat_series = _series_from_frame(_national_frame(panel))
    if year is None:
        year = pick_default_year(nat_series)
    full_years = [r["year"] for r in nat_series
                  if sum(s is not None for s in r["signals"].values()) >= 5]
    codes = sorted(panel["province_code"].unique())
    rows, used_year = [], year
    for code in codes:
        d = province_weather(str(code), year, panel=panel)
        if d is None:
            continue
        used_year = d["year"]
        rows.append({
            "province_code": str(code),
            "province_name": d["province_name"],
            "year": d["year"],
            "overall": d["overall"]["signal"],
            "score": d["overall"]["score"],
            "signals": {k: d["items"][k]["signal"] for k in INDICATORS},
            "changes": {k: d["items"][k]["change"] for k in INDICATORS},
        })
    rows.sort(key=lambda x: (x["score"], x["province_code"]))
    for i, r in enumerate(rows, start=1):
        r["rank"] = i
    counts = {k: sum(1 for r in rows if r["overall"] == k) for k in SIGNALS}
    return {"year": used_year, "requested_year": year,
            "full_years": full_years,
            "provinces": rows, "n_total": len(rows), **counts}


def meta() -> dict:
    return {
        "signals": SIGNAL_META,
        "indicators": INDICATOR_RULES,
        "indicator_order": list(INDICATORS),
        "caliber_note": CALIBER_NOTE,
        "disclaimer": DISCLAIMER,
    }
