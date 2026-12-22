# -*- coding: utf-8 -*-
"""Population contraction observation service ("消失的县城").

Data granularity constraint: the NBS open-data portal only carries
PROVINCE-level annual population (dbcode=fsnd). The quarterly city tree
(fsjd) has no population indicators at all, and no county-level panel is
available from any configured source. This service therefore detects
contraction on province-level permanent-resident population and never
asserts county-level facts. The UI must state this caliber explicitly.

Signals per province:

* latest YoY growth (%) and a three-way status (shrinking / plateau / growing)
* peak year / peak population and drawdown from the peak (%)
* first decline year ("人口拐点") and current consecutive-decline streak
* cumulative change over the latest 5 / 10 observed years
"""
from __future__ import annotations

import pandas as pd

from . import common

INDICATOR = "pop_total"

# |YoY| below this is treated as a plateau rather than growth/shrink.
PLATEAU_PCT = 0.05

STATUS_META = [
    {"key": "shrinking", "label": "持续收缩", "color": "#e05a47",
     "desc": "最新年份常住人口同比减少"},
    {"key": "plateau", "label": "横盘", "color": "#e6a23c",
     "desc": "最新年份同比变化幅度在 ±0.05% 以内"},
    {"key": "growing", "label": "增长", "color": "#52c41a",
     "desc": "最新年份常住人口同比增加"},
]

CALIBER_NOTE = (
    "本模块基于国家统计局公布的省级年末常住人口（2000年以来）。人口收缩"
    "往往率先发生在县域，但公开数据库不提供连续的县级常住人口序列，"
    "因此本页只呈现省级收缩信号与拐点，不给出、也不推断具体县城名单。"
)
DISCLAIMER = (
    "收缩信号是对历史常住人口变化的统计描述，峰值回撤、连续减少等指标"
    "不代表城市衰败程度，亦不构成人口政策或投资建议。"
)


def _status_of(yoy: float | None) -> str | None:
    if yoy is None or pd.isna(yoy):
        return None
    if yoy < -PLATEAU_PCT:
        return "shrinking"
    if yoy > PLATEAU_PCT:
        return "growing"
    return "plateau"


def _series(sub: pd.DataFrame) -> list[dict]:
    """Year / value / yoy records for one province's pop_total."""
    col = sub[["year", INDICATOR]].dropna().sort_values("year")
    records = []
    prev = None
    for _, r in col.iterrows():
        v = float(r[INDICATOR])
        yoy = None
        if prev is not None and prev != 0:
            yoy = round((v - prev) / abs(prev) * 100.0, 3)
        records.append({"year": int(r["year"]), "value": round(v, 2),
                        "yoy_pct": yoy, "status": _status_of(yoy)})
        prev = v
    return records


def _summary(records: list[dict]) -> dict:
    if not records:
        return {}
    values = [r["value"] for r in records]
    peak_idx = max(range(len(records)), key=lambda i: values[i])
    peak = records[peak_idx]
    latest = records[-1]
    drawdown = round((latest["value"] - peak["value"]) / peak["value"] * 100.0, 2)

    decline_years = [r["year"] for r in records
                     if r["yoy_pct"] is not None and r["yoy_pct"] < 0]
    streak = 0
    for r in reversed(records):
        if r["yoy_pct"] is not None and r["yoy_pct"] < 0:
            streak += 1
        else:
            break
    # start of the CURRENT decline run -- robust to one-off revisions in
    # census-adjusted years (e.g. a single negative YoY back in 2005)
    streak_start = decline_years[-streak] if streak > 0 else None

    def cum_change(n: int) -> float | None:
        if len(records) < n + 1:
            return None
        old = records[-n - 1]["value"]
        if old == 0:
            return None
        return round((latest["value"] - old) / old * 100.0, 2)

    return {
        "peak_year": peak["year"],
        "peak_value": peak["value"],
        "latest_year": latest["year"],
        "latest_value": latest["value"],
        "latest_yoy_pct": latest["yoy_pct"],
        "status": _status_of(latest["yoy_pct"]),
        "drawdown_pct": drawdown,
        "first_decline_year": decline_years[0] if decline_years else None,
        "decline_streak": streak,
        "streak_start": streak_start,
        "decline_years": decline_years,
        "change_5y_pct": cum_change(5),
        "change_10y_pct": cum_change(10),
    }


def province_detail(province_code: str,
                    panel: pd.DataFrame | None = None) -> dict | None:
    panel = panel if panel is not None else common.get_panel()
    if INDICATOR not in panel.columns:
        raise RuntimeError("常住人口指标缺失")
    sub = panel[panel["province_code"] == str(province_code)]
    if sub.empty or sub[INDICATOR].dropna().empty:
        return None
    name = str(sub.iloc[-1]["province_name"])
    records = _series(sub)
    return {"province_code": str(province_code), "province_name": name,
            **_summary(records), "series": records}


def contraction_ranking(year: int | None = None,
                        panel: pd.DataFrame | None = None) -> dict:
    """Cross section ranked by YoY change (most negative first).

    With ``year=None`` every province is evaluated at its own latest
    observed year; otherwise at the requested year (falling back to the
    latest available year at/before it).
    """
    panel = panel if panel is not None else common.get_panel()
    rows = []
    for code, grp in panel.groupby("province_code", sort=True):
        recs = _series(grp)
        if not recs:
            continue
        if year is None:
            rec = recs[-1]
        else:
            eligible = [r for r in recs if r["year"] <= int(year)]
            if not eligible:
                continue
            rec = eligible[-1]
        summ = _summary(recs)
        # when viewing a past year, recompute drawdown/streak as of then
        upto = [r for r in recs if r["year"] <= rec["year"]]
        upto_sum = _summary(upto)
        rows.append({
            "province_code": code,
            "province_name": str(grp.iloc[-1]["province_name"]),
            "year": rec["year"],
            "yoy_pct": rec["yoy_pct"],
            "status": rec["status"],
            "value": rec["value"],
            "drawdown_pct": upto_sum.get("drawdown_pct"),
            "decline_streak": upto_sum.get("decline_streak", 0),
            "streak_start": upto_sum.get("streak_start"),
            "first_decline_year": upto_sum.get("first_decline_year"),
            "latest_status": summ.get("status"),
        })
    rows.sort(key=lambda x: (x["yoy_pct"] is None, x["yoy_pct"] or 0.0))
    for i, r in enumerate(rows, start=1):
        r["rank"] = i
    shrinking = [r for r in rows if r["status"] == "shrinking"]
    return {
        "year": year,
        "provinces": rows,
        "n_shrinking": len(shrinking),
        "n_total": len(rows),
        "shrinking_codes": [r["province_code"] for r in shrinking],
    }


def national_aggregate(panel: pd.DataFrame | None = None) -> dict:
    """Sum of the 31 province permanent populations per year.

    Excludes Hong Kong/Macao/Taiwan; close to but not identical to the
    official national figure.
    """
    panel = panel if panel is not None else common.get_panel()
    sub = panel[["province_code", "year", INDICATOR]].dropna()
    if sub.empty:
        return {"series": []}
    totals = sub.groupby("year")[INDICATOR].sum().sort_index()
    records = []
    prev = None
    for year, value in totals.items():
        v = float(value)
        yoy = None if prev is None or prev == 0 else round(
            (v - prev) / abs(prev) * 100.0, 3)
        records.append({"year": int(year), "value": round(v, 2),
                        "yoy_pct": yoy, "status": _status_of(yoy)})
        prev = v
    summ = _summary(records)
    return {"scope": "31个省级行政区合计（不含港澳台）", **summ,
            "series": records}


def meta() -> dict:
    return {
        "statuses": STATUS_META,
        "plateau_pct": PLATEAU_PCT,
        "caliber_note": CALIBER_NOTE,
        "disclaimer": DISCLAIMER,
        "indicator": "pop_total",
        "unit": "万人",
    }
