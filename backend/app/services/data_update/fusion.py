# -*- coding: utf-8 -*-
"""Multi-source fusion: raw records -> normalized -> fused silver panel.

Caliber policy (口径)
---------------------
Records are comparable only within the same *normalized caliber*: e.g. 常住
人口 and 户籍人口 are deliberately kept as separate silver series and never
averaged. Caliber labels are reduced to a small canonical vocabulary per
indicator; values published in different prices (现价 / 不变价) stay apart.

Winner selection
----------------
For each (province, indicator, year, caliber) the source with the highest
configured trust priority wins (official NBS > academic 经管之家 > gridded
aggregates). When a losing source differs beyond the indicator tolerance, a
``cross_source_conflict`` warning is emitted for QA, and any silver value
change is appended to revision_log for full traceability.
"""
from __future__ import annotations

import math
import pandas as pd

from . import config, storage
from .canonical import (
    PROVINCE_NAME_BY_CODE,
    convert_unit,
    index_to_growth,
    normalize_indicator,
    normalize_province,
)
from .journal import utc_now_iso
from .models import NormalizedRecord, QualityFinding, RawRecord

# Relative tolerance beyond which two same-caliber values "conflict".
CONFLICT_TOLERANCE = {
    "gdp": 0.02, "gdp_per_capita": 0.02, "gdp_growth": 0.05,
    "pop_total": 0.02, "pop_urban": 0.03,
    "birth_rate": 0.05, "death_rate": 0.05,
}
DEFAULT_TOLERANCE = 0.03


def normalize_caliber(indicator: str, caliber: str) -> str:
    t = (caliber or "").replace(" ", "")
    if indicator == "gdp":
        if "不变" in t or "可比" in t:
            return "不变价GDP"
        return "现价GDP"
    if indicator == "gdp_per_capita":
        if "不变" in t or "可比" in t:
            return "不变价人均GDP"
        return "现价人均GDP"
    if indicator == "gdp_growth":
        return "GDP实际增速"
    if indicator == "pop_total":
        if "户籍" in t:
            return "户籍人口"
        if "常住" in t:
            return "常住人口"
        return t or "未注明口径"
    if indicator == "pop_urban":
        return "城镇化率"
    return t or "默认口径"


def normalize_records(
    batch_id: str,
    records: list[RawRecord],
    indicator_hint: dict[str, str],
    transforms: dict[str, str],
) -> tuple[list[NormalizedRecord], list[QualityFinding]]:
    """Dictionary/unit normalisation; every rejection becomes a QA finding."""
    out: list[NormalizedRecord] = []
    findings: list[QualityFinding] = []

    for r in records:
        indicator = indicator_hint.get(r.dataset_key) or normalize_indicator(
            r.indicator_raw)
        if indicator is None:
            findings.append(_finding(batch_id, r, None, None, None,
                                     "unknown_indicator", "warning",
                                     f"无法识别指标: {r.indicator_raw}"))
            continue

        reg_code = (r.extra or {}).get("reg_code")
        if reg_code and reg_code in PROVINCE_NAME_BY_CODE:
            code, pname = reg_code, PROVINCE_NAME_BY_CODE[reg_code]
        else:
            code, pname = normalize_province(r.province_raw)
        if code is None:
            findings.append(_finding(batch_id, r, None, str(r.province_raw),
                                     indicator, "unknown_region", "warning",
                                     f"无法识别地区: {r.province_raw}"))
            continue

        year = r.year_raw if isinstance(r.year_raw, int) else None
        if year is None:
            findings.append(_finding(batch_id, r, code, pname, indicator,
                                     "bad_year", "warning",
                                     f"无法识别年份: {r.year_raw}"))
            continue

        if r.value_raw is None or (isinstance(r.value_raw, float)
                                   and math.isnan(r.value_raw)):
            findings.append(_finding(batch_id, r, code, pname, indicator,
                                     "missing_value", "info",
                                     f"{pname} {year} 缺失值", year))
            continue
        try:
            value = float(str(r.value_raw).replace(",", ""))
        except (TypeError, ValueError):
            findings.append(_finding(batch_id, r, code, pname, indicator,
                                     "bad_value", "warning",
                                     f"无法解析数值: {r.value_raw}", year))
            continue

        if transforms.get(r.dataset_key) == "index_minus_100" \
                and indicator == "gdp_growth":
            value = index_to_growth(value)

        converted, unit = convert_unit(value, indicator, r.unit_raw)
        if converted is None:
            findings.append(_finding(batch_id, r, code, pname, indicator,
                                     "unknown_unit", "warning",
                                     f"无法换算单位 '{r.unit_raw}'", year))
            continue

        out.append(NormalizedRecord(
            source=r.source, dataset_key=r.dataset_key, province_code=code,
            province_name=pname, indicator=indicator, year=year,
            value=converted, unit=unit,
            caliber=normalize_caliber(indicator, r.caliber),
            source_url=r.source_url, fetched_at=r.fetched_at,
            content_hash=r.content_hash,
        ))
    return out, findings


def fuse(batch_id: str) -> tuple[pd.DataFrame, pd.DataFrame, list[QualityFinding], dict]:
    """Build the silver panel from all normalized per-source data."""
    df = storage.read_normalized()
    findings: list[QualityFinding] = []
    if df.empty:
        return (pd.DataFrame(columns=["province_code", "province_name",
                                      "indicator", "year", "caliber", "value",
                                      "unit", "source", "dataset_key",
                                      "updated_at", "batch_id"]),
                pd.DataFrame(columns=["province_code", "indicator", "year",
                                      "caliber", "old_value", "new_value",
                                      "old_source", "new_source", "batch_id",
                                      "changed_at"]),
                findings, {"keys": 0})

    df["priority"] = df["source"].map(config.SOURCE_FUSION_PRIORITY).fillna(0)
    df = df.sort_values(["priority", "source"], ascending=[False, True])

    # Duplicate keys inside one source: keep first but flag data quality.
    dup_mask = df.duplicated(
        subset=["source", "province_code", "indicator", "year", "caliber"],
        keep="first")
    for row in df[dup_mask].itertuples(index=False):
        findings.append(QualityFinding(
            batch_id=batch_id, source=row.source,
            province_code=row.province_code, province_name=row.province_name,
            indicator=row.indicator, year=int(row.year),
            value=float(row.value), rule="duplicate_key", severity="warning",
            detail=f"{row.source} 同口径重复记录，已取首条"))
    df = df[~dup_mask]

    # Cross-source conflict scan BEFORE selecting winners.
    tol_by_ind = CONFLICT_TOLERANCE
    for (code, ind, yr, cal), grp in df.groupby(
            ["province_code", "indicator", "year", "caliber"]):
        if grp["source"].nunique() < 2:
            continue
        winner = grp.iloc[0]
        tol = tol_by_ind.get(ind, DEFAULT_TOLERANCE)
        for row in grp.iloc[1:].itertuples(index=False):
            denom = max(abs(winner["value"]), 1e-9)
            if abs(row.value - winner["value"]) / denom > tol:
                findings.append(QualityFinding(
                    batch_id=batch_id, source=row.source,
                    province_code=code, province_name=row.province_name,
                    indicator=ind, year=int(yr), value=float(row.value),
                    rule="cross_source_conflict", severity="warning",
                    detail=(f"{row.source}={row.value:.4g} 与 "
                            f"{winner['source']}={winner['value']:.4g} "
                            f"差异超容差 {tol:.0%};采用{winner['source']}")))

    winners = df.groupby(
        ["province_code", "indicator", "year", "caliber"], as_index=False
    ).first()

    now = utc_now_iso()
    panel = pd.DataFrame({
        "province_code": winners["province_code"],
        "province_name": winners["province_name"],
        "indicator": winners["indicator"],
        "year": winners["year"].astype(int),
        "caliber": winners["caliber"],
        "value": winners["value"].astype(float),
        "unit": winners["unit"],
        "source": winners["source"],
        "dataset_key": winners["dataset_key"],
        "updated_at": now,
        "batch_id": batch_id,
    })

    revisions = _diff_against_silver(batch_id, panel, now)
    stats = storage.replace_silver(panel, revisions, batch_id)
    return panel, revisions, findings, stats


def _diff_against_silver(batch_id: str, new_panel: pd.DataFrame,
                         now: str) -> pd.DataFrame:
    old = storage.read_silver()
    rows = []
    if old.empty:
        return pd.DataFrame(columns=["province_code", "indicator", "year",
                                     "caliber", "old_value", "new_value",
                                     "old_source", "new_source", "batch_id",
                                     "changed_at"])
    idx = old.set_index(["province_code", "indicator", "year", "caliber"])
    for row in new_panel.itertuples(index=False):
        key = (row.province_code, row.indicator, row.year, row.caliber)
        if key not in idx.index:
            continue
        prev = idx.loc[key]
        if isinstance(prev, pd.DataFrame):
            prev = prev.iloc[0]
        old_v = float(prev["value"])
        if abs(old_v - row.value) > 1e-9 and old_v != 0:
            tol = CONFLICT_TOLERANCE.get(row.indicator, DEFAULT_TOLERANCE)
            if abs(old_v - row.value) / max(abs(old_v), 1e-9) <= tol \
                    and prev["source"] == row.source:
                continue  # ignore sub-tolerance jitter from the same source
            rows.append({
                "province_code": row.province_code,
                "indicator": row.indicator,
                "year": int(row.year),
                "caliber": row.caliber,
                "old_value": old_v,
                "new_value": float(row.value),
                "old_source": prev["source"],
                "new_source": row.source,
                "batch_id": batch_id,
                "changed_at": now,
            })
    return pd.DataFrame(rows)


def _finding(batch_id: str, r: RawRecord, code, pname, indicator, rule,
             severity, detail, year=None) -> QualityFinding:
    return QualityFinding(
        batch_id=batch_id, source=r.source, province_code=code,
        province_name=pname or str(r.province_raw), indicator=indicator or "",
        year=year, value=None, rule=rule, severity=severity, detail=detail)
