# -*- coding: utf-8 -*-
"""SHAP-based model explanations for the City Future Lab.

Every forecast target is explained with TreeExplainer on the P50 booster
produced by :mod:`.quant_forecast`. Two entry points:

* :func:`explain_province` -- per-province driver breakdown for the most
  recent observed year (which features pushed this province's value away
  from the national average prediction);
* :func:`explain_global`   -- mean |SHAP| feature importance over the whole
  panel.

All payloads carry the fixed non-causality disclaimer: contributions show
what the model looks at, never a causal claim.
"""
from __future__ import annotations

import numpy as np
import shap

from . import common
from .quant_forecast import (ForecastArtifacts, feature_label,
                             get_artifacts, registry)


def _explain_values(arts: ForecastArtifacts, X):
    booster = arts.boosters[0.5]
    explainer = shap.TreeExplainer(booster)
    sv = np.asarray(explainer.shap_values(X))
    if sv.ndim == 2 and len(sv) == 1:      # single-row call -> 1-D vector
        sv = sv[0]
    expected = float(np.ravel(explainer.expected_value)[0])
    return sv, expected


def explain_province(province_code: str, target: str,
                     model: str = "xgb_quantile", top_n: int = 8) -> dict:
    """Driver breakdown for one province's latest observed year."""
    if model not in registry:
        raise ValueError(f"unknown model: {model}")
    panel = common.get_panel()
    arts = get_artifacts(target, model, panel)
    from .quant_forecast import XGBQuantileForecaster
    data, feats = XGBQuantileForecaster._design(panel, target)
    sub = data[data["province_code"] == str(province_code)].sort_values("year")
    if sub.empty:
        raise ValueError(f"no training rows for province: {province_code}")
    row = sub.iloc[[-1]][feats]
    sv, expected = _explain_values(arts, row)
    vals = row.iloc[0]                      # Series indexed by feature name
    drivers = sorted(
        ({"feature": f, "label": feature_label(f),
          "contribution": round(float(v), 6),
          "feature_value": (None if pd_is_na(vals.iloc[i])
                            else round(float(vals.iloc[i]), 4))}
         for i, (f, v) in enumerate(zip(feats, sv))),
        key=lambda d: abs(d["contribution"]), reverse=True)[:top_n]
    return {
        "province_code": str(province_code),
        "province_name": _province_name(panel, province_code),
        "target": target,
        "year": int(sub.iloc[-1]["year"]),
        "base_value": round(expected, 4),
        "drivers": drivers,
        "disclaimer": common.DISCLAIMER_CAUSAL,
    }


def explain_global(target: str, model: str = "xgb_quantile",
                   top_n: int = 10) -> dict:
    """Mean |SHAP| importance over the full training table."""
    if model not in registry:
        raise ValueError(f"unknown model: {model}")
    panel = common.get_panel()
    arts = get_artifacts(target, model, panel)
    from .quant_forecast import XGBQuantileForecaster
    data, feats = XGBQuantileForecaster._design(panel, target)
    sample = data[feats]
    if len(sample) > 800:                       # keep SHAP cheap
        sample = sample.sample(800, random_state=0)
    sv, _ = _explain_values(arts, sample)
    sv = np.abs(sv).mean(axis=0)
    order = np.argsort(sv)[::-1][:top_n]
    importance = [
        {"feature": feats[i], "label": feature_label(feats[i]),
         "importance": round(float(sv[i]), 6)}
        for i in order]
    return {
        "target": target,
        "n_samples": int(len(sample)),
        "importance": importance,
        "disclaimer": common.DISCLAIMER_CAUSAL,
    }


# --------------------------------------------------------------------------- #
def _province_name(panel, code: str) -> str:
    hit = panel[panel["province_code"] == str(code)]
    return str(hit.iloc[0]["province_name"]) if not hit.empty else str(code)


def pd_is_na(v) -> bool:
    try:
        return bool(np.isnan(v))
    except (TypeError, ValueError):
        return v is None
