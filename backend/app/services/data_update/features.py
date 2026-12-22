# -*- coding: utf-8 -*-
"""Feature engineering for stage-2 model training.

Turns the fused long-form silver panel into a province-year wide feature table
and derives standard time-series features per indicator (lags, differences,
rolling means, log levels, year-over-year rates). Results are written as
Parquet under feature_store/ so downstream training jobs need no database
client -- Pandas/DuckDB/Spark can all read them directly.
"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd

from . import config, storage

# Caliber selected when an indicator has multiple calibers in silver.
PRIMARY_CALIBER = {
    "gdp": "现价GDP",
    "gdp_per_capita": "现价人均GDP",
    "gdp_growth": "GDP实际增速",
    "pop_total": "常住人口",
    "pop_urban": "城镇化率",
    "pop_urban_stock": "城镇人口",
    "birth_rate": "人口出生率",
    "death_rate": "人口死亡率",
}
_STOCK_INDICATORS = {"gdp", "gdp_per_capita", "pop_total", "pop_urban_stock"}
# Sample-survey counts are intermediate quantities (age-share derivation
# only) and contain a designed 10x jump in 1% survey years (2005/2015);
# their lag/rolling features would only pollute the model feature store.
_DERIVE_SKIP = {"pop_sample_total", "pop_age_0_14", "pop_age_15_64",
                "pop_age_65_plus"}


def build_feature_store(panel: pd.DataFrame | None = None) -> tuple[pd.DataFrame, str]:
    if panel is None:
        panel = storage.read_silver()
    if panel.empty:
        return panel, config.FEATURE_STORE_DIR

    wide = _to_wide(panel)
    feats = _derive(wide)

    config.ensure_dirs()
    wide_path = os.path.join(config.FEATURE_STORE_DIR, "province_panel_wide.parquet")
    feat_path = os.path.join(config.FEATURE_STORE_DIR, "province_features.parquet")
    wide.to_parquet(wide_path, index=False)
    feats.to_parquet(feat_path, index=False)
    return feats, config.FEATURE_STORE_DIR


def _to_wide(panel: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for ind, grp in panel.groupby("indicator"):
        prefer = PRIMARY_CALIBER.get(ind)
        if prefer and (grp["caliber"] == prefer).any():
            grp = grp[grp["caliber"] == prefer]
        else:
            # deterministic tie-break: first caliber alphabetically
            keep = sorted(grp["caliber"].unique())[0]
            grp = grp[grp["caliber"] == keep]
        rows.append(grp)
    chosen = pd.concat(rows, ignore_index=True)
    wide = chosen.pivot_table(
        index=["province_code", "province_name", "year"],
        columns="indicator", values="value", aggfunc="first",
    ).reset_index()
    return wide.sort_values(["province_code", "year"])


def _derive(wide: pd.DataFrame) -> pd.DataFrame:
    df = wide.copy()
    df["year"] = df["year"].astype(int)
    ymin, ymax = df["year"].min(), df["year"].max()
    span = max(1, ymax - ymin)
    df["year_norm"] = (df["year"] - ymin) / span

    for ind in config.QUALITY_RULES:
        if ind not in df.columns or ind in _DERIVE_SKIP:
            continue
        grp = df.groupby("province_code", sort=False)[ind]
        for lag in (1, 2, 5):
            df[f"{ind}_lag{lag}"] = grp.shift(lag)
        df[f"{ind}_diff1"] = grp.diff(1)
        df[f"{ind}_roll3"] = grp.transform(
            lambda s: s.rolling(3, min_periods=1).mean())
        df[f"{ind}_roll5"] = grp.transform(
            lambda s: s.rolling(5, min_periods=1).mean())
        # year-over-year growth rate for stock variables
        if ind in _STOCK_INDICATORS:
            prev = grp.shift(1)
            df[f"{ind}_yoy"] = (df[ind] - prev) / prev.abs().replace(0, np.nan)
        if ind in ("gdp", "pop_total"):
            df[f"log_{ind}"] = np.log(
                pd.to_numeric(df[ind], errors="coerce").where(df[ind] > 0))

    # Interaction features frequently used by demographic-economic models
    if {"gdp", "pop_total"}.issubset(df.columns):
        df["gdp_per_capita_check"] = df["gdp"] * 1e4 / df["pop_total"].replace(0, np.nan)
    if {"birth_rate", "death_rate"}.issubset(df.columns):
        df["natural_growth"] = df["birth_rate"] - df["death_rate"]
    return df
