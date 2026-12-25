# -*- coding: utf-8 -*-
"""Incremental-update gates.

Three layers, cheapest first -- each layer that says "nothing changed" stops
the more expensive layers from running:

1. schedule gate   a dataset fetched inside its publisher cadence is skipped
2. transfer gate   ETag / Last-Modified conditional GET -> HTTP 304
                   (implemented in the HTTP client / source adapters)
3. payload gate    SHA-256 of the raw bytes compared with source_state
4. row gate        per-key value/hash comparison in storage.upsert_normalized
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional


def _parse_ts(value) -> Optional[datetime]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(str(value)[:19], fmt).replace(
                tzinfo=timezone.utc)
        except ValueError:
            # 依次尝试多种时间格式，不匹配则继续下一个
            continue
    return None


def age_days(state: Optional[dict]) -> Optional[float]:
    if not state:
        return None
    ts = _parse_ts(state.get("last_success_at"))
    if ts is None:
        return None
    return (datetime.now(timezone.utc) - ts).total_seconds() / 86400.0


def is_within_cadence(spec, state: Optional[dict],
                      grace_days: float = 0.0) -> tuple[bool, str]:
    """True when the dataset is fresher than its update cadence."""
    age = age_days(state)
    if age is None:
        return False, "never fetched"
    limit = spec.update_frequency_days + grace_days
    if age < limit:
        return True, f"within cadence ({age:.1f}d < {limit:.0f}d)"
    return False, f"due ({age:.1f}d >= {limit:.0f}d)"


def staleness_ratio(spec, state: Optional[dict]) -> float:
    """0 = freshly updated, >=1 = due; large when never fetched."""
    age = age_days(state)
    if age is None:
        return 5.0
    return age / max(1, spec.update_frequency_days)
