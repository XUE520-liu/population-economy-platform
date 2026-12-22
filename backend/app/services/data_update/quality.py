# -*- coding: utf-8 -*-
"""Deep-learning-assisted data quality monitoring.

Layers (cheapest first)
-----------------------
1. deterministic rules: range, missing gaps, year-over-year jumps, duplicates,
   GDP / per-capita / population identity cross-check
2. IsolationForest on (standardised value, YoY change, YoY z-score)
3. reconstruction autoencoder (PyTorch MLP; sklearn MLPRegressor fallback):
   rows whose reconstruction error lies beyond the training-distribution tail
   are flagged ml_outlier

The learned layers only activate past ``config.ML_MIN_SAMPLES`` rows; small
datasets therefore never produce hallucinated anomalies. Every finding is
persisted (quality_findings) and summarised in a 0-100 quality report.
"""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from typing import Optional

import numpy as np
import pandas as pd

from . import config, storage
from .canonical import INDICATORS
from .models import QualityFinding

logger = logging.getLogger(__name__)

try:
    import torch
    _HAVE_TORCH = True
except Exception:  # pragma: no cover - optional dependency
    _HAVE_TORCH = False


# --------------------------------------------------------------------------- #
# Feature matrix
# --------------------------------------------------------------------------- #
def build_feature_matrix(df: pd.DataFrame) -> tuple[np.ndarray, pd.DataFrame]:
    """Return (X, aligned_df) with per-indicator standardised features.

    The returned DataFrame has a fresh RangeIndex so its row order matches the
    numpy matrix positionally.
    """
    if df.empty:
        return np.zeros((0, 3), dtype=float), df.reset_index(drop=True)
    work = df.copy().sort_values(["indicator", "province_code", "year"])
    work = work.reset_index(drop=True)
    work["prev"] = work.groupby(["indicator", "province_code"])["value"].shift(1)
    work["yoy"] = (work["value"] - work["prev"]) / work["prev"].abs().replace(0, np.nan)
    blocks = []
    for ind, grp in work.groupby("indicator", sort=False):
        v = grp["value"].astype(float)
        yoy = grp["yoy"].astype(float)
        vv = (v - v.mean()) / (v.std(ddof=0) or 1.0)
        yy = (yoy - yoy.mean()) / (yoy.std(ddof=0) or 1.0)
        blocks.append(np.column_stack([
            vv.fillna(0.0).to_numpy(),
            yy.fillna(0.0).to_numpy(),
            np.zeros(len(grp)),
        ]))
    X = np.vstack(blocks) if blocks else np.zeros((0, 3))
    return X.astype(float), work


# --------------------------------------------------------------------------- #
# Deep autoencoder (torch) / sklearn fallback
# --------------------------------------------------------------------------- #
class TorchAutoencoder:
    def __init__(self, dim: int = 3):
        import torch.nn as nn
        self.torch = torch
        self.net = nn.Sequential(
            nn.Linear(dim, 8), nn.ReLU(),
            nn.Linear(8, 4), nn.ReLU(),
            nn.Linear(4, 2), nn.ReLU(),
            nn.Linear(2, 4), nn.ReLU(),
            nn.Linear(4, 8), nn.ReLU(),
            nn.Linear(8, dim),
        )

    def fit_score(self, X: np.ndarray, epochs: int = 250) -> np.ndarray:
        torch = self.torch
        t = torch.tensor(X, dtype=torch.float32)
        opt = torch.optim.Adam(self.net.parameters(), lr=1e-2, weight_decay=1e-5)
        loss_fn = torch.nn.MSELoss()
        self.net.train()
        for _ in range(epochs):
            opt.zero_grad()
            out = self.net(t)
            loss = loss_fn(out, t)
            loss.backward()
            opt.step()
        self.net.eval()
        with torch.no_grad():
            recon = self.net(t).numpy()
        return np.mean((X - recon) ** 2, axis=1)


class SklearnAutoencoder:
    def fit_score(self, X: np.ndarray) -> np.ndarray:
        from sklearn.neural_network import MLPRegressor
        model = MLPRegressor(hidden_layer_sizes=(8, 4, 8), activation="relu",
                             alpha=1e-4, max_iter=2000, random_state=42)
        model.fit(X, X)
        recon = model.predict(X)
        return np.mean((X - recon) ** 2, axis=1)


def _anomaly_rows(X: np.ndarray, backend: str) -> Optional[np.ndarray]:
    """Return boolean mask of ML anomalies, or None when ML is unavailable."""
    if len(X) < config.ML_MIN_SAMPLES:
        return None
    # --- IsolationForest ---
    from sklearn.ensemble import IsolationForest
    forest = IsolationForest(n_estimators=200, contamination=0.05,
                             random_state=42)
    forest_mask = forest.fit_predict(X) == -1
    # --- Autoencoder ---
    try:
        if backend == "ae" and _HAVE_TORCH:
            engine = TorchAutoencoder(dim=X.shape[1])
            errors = engine.fit_score(X)
            engine_name = "torch-autoencoder"
        else:
            engine = SklearnAutoencoder()
            errors = engine.fit_score(X)
            engine_name = "sklearn-mlp-autoencoder"
    except Exception as exc:  # pragma: no cover
        logger.warning("autoencoder failed, forest-only result: %s", exc)
        errors = None
        engine_name = "isolationforest"

    if errors is not None:
        threshold = float(np.quantile(errors, 0.99))
        ae_mask = errors > threshold
        mask = forest_mask | ae_mask
    else:
        ae_mask = np.zeros(len(X), dtype=bool)
        mask = forest_mask
    logger.info("ML QA backend=%s forest_flags=%d ae_flags=%d",
                engine_name, int(forest_mask.sum()), int(ae_mask.sum()))
    return mask


# --------------------------------------------------------------------------- #
# Rule checks
# --------------------------------------------------------------------------- #
def _rule_findings(batch_id: str, df: pd.DataFrame) -> list[QualityFinding]:
    findings: list[QualityFinding] = []
    rules = config.QUALITY_RULES

    def add(row, rule, severity, detail, value=None, year=None):
        findings.append(QualityFinding(
            batch_id=batch_id, source=row.source,
            province_code=row.province_code, province_name=row.province_name,
            indicator=row.indicator,
            year=int(year if year is not None else row.year),
            value=float(value if value is not None else row.value),
            rule=rule, severity=severity, detail=detail))

    for row in df.itertuples(index=False):
        meta = rules.get(row.indicator)
        v = float(row.value)
        if not np.isfinite(v):
            add(row, "non_finite", "error", f"{row.indicator} 非有限数值")
            continue
        if meta is not None:
            if v < meta["min"] or v > meta["max"]:
                add(row, "out_of_range", "error",
                    f"{v:.4g} 超出合理区间 [{meta['min']}, {meta['max']}]")

    # YoY jumps (compare adjacent observed years per province/indicator)
    for (prov, ind, cal), grp in df.groupby(
            ["province_code", "indicator", "caliber"]):
        grp = grp.sort_values("year")
        meta = rules.get(ind)
        prev = None
        for row in grp.itertuples(index=False):
            threshold = meta.get("yoy_abs_pct") if meta else None
            if prev is not None and threshold is not None:
                base = abs(prev.value)
                if base > 0:
                    change = abs(row.value - prev.value) / base
                    if change > threshold:
                        add(row, "yoy_jump", "warning",
                            f"{ind} {prev.year}->{row.year} 变动 "
                            f"{change:.1%} 超阈值 {threshold:.0%}")
            prev = row

    # Internal year gaps (missing years between first and last observation)
    for (prov, ind, cal), grp in df.groupby(
            ["province_code", "indicator", "caliber"]):
        years = set(int(y) for y in grp["year"])
        if years:
            for y in range(min(years), max(years)):
                if y not in years:
                    any_row = grp.iloc[0]
                    findings.append(QualityFinding(
                        batch_id=batch_id, source=str(any_row["source"]),
                        province_code=prov,
                        province_name=str(any_row["province_name"]),
                        indicator=ind, year=y, value=None,
                        rule="series_gap", severity="info",
                        detail=f"{ind} 时间序列缺失 {y} 年"))

    # Identity: 现价GDP(亿元) ≈ 人均GDP(元) * 常住人口(万人) / 1e4
    _cross_check_identity(batch_id, df, findings)
    return findings


def _cross_check_identity(batch_id: str, df: pd.DataFrame,
                          findings: list[QualityFinding]) -> None:
    wanted = {
        ("gdp", "现价GDP"), ("gdp_per_capita", "现价人均GDP"),
        ("pop_total", "常住人口"),
    }
    sub = df[df.apply(lambda r: (r["indicator"], r["caliber"]) in wanted,
                      axis=1)]
    if sub.empty:
        return
    need = ["gdp", "gdp_per_capita", "pop_total"]
    wide = sub.pivot_table(index=["province_code", "year"],
                           columns="indicator", values="value",
                           aggfunc="first")
    if not all(c in wide.columns for c in need):
        return
    wide = wide.dropna(subset=need)
    if wide.empty:
        return
    names = sub.drop_duplicates("province_code").set_index(
        "province_code")["province_name"]
    sources = sub.groupby("province_code")["source"].first()
    for (code, year), row in wide.iterrows():
        implied = row["gdp_per_capita"] * row["pop_total"] / 1e4
        if implied <= 0:
            continue
        rel = abs(implied - row["gdp"]) / max(abs(row["gdp"]), 1e-9)
        if rel > 0.10:
            findings.append(QualityFinding(
                batch_id=batch_id, source=str(sources.get(code, "")),
                province_code=code, province_name=str(names.get(code, code)),
                indicator="gdp", year=int(year),
                value=float(row["gdp"]), rule="identity_check",
                severity="warning",
                detail=(f"人均GDP*常住人口/1e4={implied:.2f} 与 GDP="
                        f"{row['gdp']:.2f} 偏差 {rel:.1%}(>10%)")))


# --------------------------------------------------------------------------- #
# Entry point
# --------------------------------------------------------------------------- #
def run_quality_check(batch_id: str,
                      panel: Optional[pd.DataFrame] = None) -> dict:
    if panel is None:
        panel = storage.read_silver()
    findings = _rule_findings(batch_id, panel)

    if not panel.empty:
        X, aligned = build_feature_matrix(panel)
        mask = _anomaly_rows(X, config.QA_MODEL_BACKEND)
        if mask is not None:
            flagged = aligned[mask]
            for row in flagged.itertuples(index=False):
                findings.append(QualityFinding(
                    batch_id=batch_id, source=row.source,
                    province_code=row.province_code,
                    province_name=row.province_name,
                    indicator=row.indicator, year=int(row.year),
                    value=float(row.value), rule="ml_outlier",
                    severity="warning",
                    detail="孤立森林/自编码器联合判定为离群点，请人工复核"))

    return _build_report(batch_id, panel, findings)


def _build_report(batch_id: str, panel: pd.DataFrame,
                  findings: list[QualityFinding]) -> dict:
    counts = {"info": 0, "warning": 0, "error": 0}
    by_rule: dict[str, int] = {}
    by_source: dict[str, dict] = {}
    for f in findings:
        counts[f.severity] = counts.get(f.severity, 0) + 1
        by_rule[f.rule] = by_rule.get(f.rule, 0) + 1
        bs = by_source.setdefault(f.source, {"info": 0, "warning": 0,
                                              "error": 0})
        bs[f.severity] += 1

    score = max(0.0, 100.0 - 1.5 * counts["warning"] - 4.0 * counts["error"])
    report = {
        "batch_id": batch_id,
        "generated_at": datetime.now(timezone.utc).strftime(
            "%Y-%m-%d %H:%M:%S"),
        "ml_backend": config.QA_MODEL_BACKEND,
        "torch_available": _HAVE_TORCH,
        "panel_rows": int(len(panel)),
        "provinces": int(panel["province_code"].nunique()) if not panel.empty else 0,
        "indicants": sorted(panel["indicator"].unique().tolist())
                      if not panel.empty else [],
        "score": round(score, 2),
        "counts": counts,
        "by_rule": by_rule,
        "by_source": by_source,
        "findings": [f.to_dict() for f in findings[:200]],
    }
    config.ensure_dirs()
    path = os.path.join(config.REPORT_DIR, f"quality_{batch_id}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2, default=str)
    report["_findings"] = findings
    return report
