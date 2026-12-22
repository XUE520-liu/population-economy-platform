"""Intelligent download scheduler.

Each dataset is scored at planning time from:

* update staleness relative to the publisher's release cadence
* business importance (priority: critical freshly-released NBS GDP/population)
* upstream reachability / measured RTT (blocked hosts sink to the tail)
* historical fail rate and average latency of this dataset
* time-of-day (night-window bonus for heavy gridded archives)

The ranker has three backends:

heuristic  transparent weighted score (always available, cold-start ranker)
gb         HistGradientBoosting on the same features (default; robust default
           for tabular utility regression with very few historical samples)
mlp        3-hidden-layer MLP regressor -- the deep-learning ranker; enabled
           with DATA_UPDATE_RANKER=mlp, activates once enough outcomes exist

Until enough batches have been observed the learned model is blended with the
heuristic score so ordering stays sensible during cold start.
"""
from __future__ import annotations

import logging
import math
import os
from datetime import datetime, timezone
from typing import Optional

import numpy as np

from . import config, storage
from .incremental import staleness_ratio, age_days

logger = logging.getLogger(__name__)

FEATURE_KEYS = [
    "staleness", "priority", "fail_rate", "latency", "net_error",
    "net_rtt", "hour", "never_fetched", "importance",
]


def build_features(spec, state: Optional[dict], network: dict) -> dict:
    st = staleness_ratio(spec, state)
    fail = 0.0
    latency_log = 0.0
    never = 1.0
    if state:
        nf = float(state.get("fail_count") or 0)
        ns = float(state.get("success_count") or 0)
        fail = nf / max(1.0, nf + ns)
        latency_log = math.log1p(float(state.get("avg_latency_ms") or 0)) / 10.0
        never = 0.0 if state.get("last_success_at") else 1.0
    hour = datetime.now(timezone.utc).hour
    return {
        "staleness": min(5.0, st) / 5.0,                 # 0..1
        "priority": spec.priority / 10.0,                # 0..1
        "fail_rate": fail,
        "latency": min(1.0, latency_log),
        "net_error": 1.0 if network.get("error") or network.get("blocked") else 0.0,
        "net_rtt": min(1.0, (network.get("rtt_ms", 0) or 0) / 5000.0),
        "hour": math.sin(2 * math.pi * hour / 24.0) * 0.5 + 0.5,
        "never_fetched": never,
        # importance mirrors priority but keeps critical NBS releases on top
        "importance": 1.0 if spec.priority >= 9 else 0.0,
    }


def heuristic_score(feats: dict) -> float:
    return (
        0.34 * feats["staleness"]
        + 0.26 * feats["priority"]
        + 0.14 * feats["never_fetched"]
        + 0.10 * feats["importance"]
        - 0.25 * feats["fail_rate"]
        - 0.20 * feats["net_error"]
        - 0.05 * feats["net_rtt"]
        - 0.03 * feats["latency"]
    )


class LearnedRanker:
    """Wraps gb/mlp learning; falls back to heuristic during cold start."""

    def __init__(self, backend: str = config.RANKER_BACKEND):
        self.backend = backend if backend in ("gb", "mlp") else "gb"
        self.model = None
        self.n_samples = 0
        self._load()

    def _model_path(self) -> str:
        return os.path.join(config.MODEL_DIR, f"scheduler_rank_{self.backend}.joblib")

    def _load(self) -> None:
        try:
            import joblib
            if os.path.exists(self._model_path()):
                blob = joblib.load(self._model_path())
                self.model = blob.get("model")
                self.n_samples = blob.get("n_samples", 0)
        except Exception as exc:  # corrupt model must never break scheduling
            logger.warning("ranker load failed, using heuristic: %s", exc)
            self.model = None

    def train(self) -> dict:
        df = storage.scheduler_history_df()
        self.n_samples = len(df)
        if self.n_samples < config.RANKER_MIN_SAMPLES:
            self.model = None
            return {"trained": False, "samples": self.n_samples,
                    "required": config.RANKER_MIN_SAMPLES}
        import joblib
        X, y = [], []
        for row in df.itertuples(index=False):
            import json
            feats = json.loads(row.features_json)
            X.append([feats.get(k, 0.0) for k in FEATURE_KEYS])
            y.append(max(0.0, min(2.0, float(row.utility))))
        X = np.asarray(X, dtype=float)
        y = np.asarray(y, dtype=float)
        if self.backend == "mlp":
            from sklearn.neural_network import MLPRegressor
            model = MLPRegressor(
                hidden_layer_sizes=(32, 16, 8), activation="relu",
                alpha=1e-3, max_iter=2000, random_state=42,
            )
        else:
            from sklearn.ensemble import HistGradientBoostingRegressor
            model = HistGradientBoostingRegressor(
                max_iter=200, max_depth=4, learning_rate=0.05,
                random_state=42,
            )
        model.fit(X, y)
        self.model = model
        config.ensure_dirs()
        joblib.dump({"model": model, "n_samples": self.n_samples,
                     "feature_keys": FEATURE_KEYS}, self._model_path())
        return {"trained": True, "samples": self.n_samples,
                "backend": self.backend}

    def _confidence(self) -> float:
        if self.model is None:
            return 0.0
        # 0.5 at activation threshold -> 1.0 after ~100 samples
        return min(1.0, 0.5 + 0.5 * (self.n_samples - config.RANKER_MIN_SAMPLES)
                   / max(1, 100 - config.RANKER_MIN_SAMPLES))

    def score(self, feats: dict) -> float:
        base = heuristic_score(feats)
        if self.model is None:
            return base
        vec = np.asarray([[feats.get(k, 0.0) for k in FEATURE_KEYS]], dtype=float)
        try:
            pred = float(self.model.predict(vec)[0]) - 1.0   # centre utility
        except Exception:
            return base
        alpha = self._confidence()
        return (1 - alpha) * base + alpha * pred


def plan(specs: list, states: dict, network: dict,
         force: bool = False) -> list[dict]:
    """Return dataset plans ordered best-first.

    Each plan: {spec, score, features, fetch, reason}. ``fetch=False`` marks
    the cadence gate (still visible in logs; skipped without network use).
    """
    ranker = LearnedRanker()
    plans = []
    for spec in specs:
        state = states.get((spec.source, spec.dataset_key))
        feats = build_features(spec, state, network)
        score = ranker.score(feats)
        within, reason = (False, "forced") if force else \
            _cadence_gate(spec, state)
        plans.append({
            "spec": spec,
            "score": round(float(score), 4),
            "features": feats,
            "fetch": not within,
            "reason": reason,
            "blocked": bool(feats["net_error"]),
        })
    # Best score first; blocked sources sink to the tail but are retained so
    # the journal records their status instead of silently disappearing.
    plans.sort(key=lambda p: (not p["fetch"], p["blocked"], -p["score"]))
    return plans


def _cadence_gate(spec, state) -> tuple[bool, str]:
    """Cadence gate with failure-aware grace: failed due-datasets retry."""
    from .incremental import is_within_cadence
    within, reason = is_within_cadence(spec, state)
    if within and state and state.get("status") == "failed":
        return False, reason + "; retrying after previous failure"
    return within, reason
