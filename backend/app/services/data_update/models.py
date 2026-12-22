# -*- coding: utf-8 -*-
"""Lightweight data contracts shared by the data-update pipeline."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any, Optional


@dataclass
class RawRecord:
    """One un-normalised cell as received from a source (bronze layer)."""
    source: str
    dataset_key: str
    indicator_raw: str
    province_raw: str
    year_raw: Any
    value_raw: Any
    unit_raw: Optional[str] = None
    caliber: str = ""
    source_url: str = ""
    fetched_at: str = ""          # ISO8601 UTC
    content_hash: str = ""
    extra: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class NormalizedRecord:
    """A RawRecord after dictionary/unit normalisation (still source-tagged)."""
    source: str
    dataset_key: str
    province_code: str
    province_name: str
    indicator: str
    year: int
    value: float
    unit: str
    caliber: str
    source_url: str = ""
    fetched_at: str = ""
    content_hash: str = ""


@dataclass
class FetchResult:
    """Outcome of fetching one dataset from one source."""
    source: str
    dataset_key: str
    ok: bool
    records: list[RawRecord] = field(default_factory=list)
    bytes_received: int = 0
    not_modified: bool = False
    etag: str = ""
    last_modified: str = ""
    content_hash: str = ""
    latency_ms: int = 0
    message: str = ""
    source_url: str = ""
    processed_files: list[str] = field(default_factory=list)

    @property
    def row_count(self) -> int:
        return len(self.records)


@dataclass
class DatasetSpec:
    """Static description of a downloadable dataset."""
    source: str
    dataset_key: str
    indicator: str
    update_frequency_days: int
    priority: int
    params: dict = field(default_factory=dict)


@dataclass
class QualityFinding:
    batch_id: str
    source: str
    province_code: Optional[str]
    province_name: str
    indicator: str
    year: Optional[int]
    value: Optional[float]
    rule: str            # missing | out_of_range | yoy_jump | duplicate | cross_check | ml_outlier ...
    severity: str        # info | warning | error
    detail: str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class BatchReport:
    batch_id: str
    started_at: str
    finished_at: str = ""
    status: str = "running"           # running | success | partial | failed
    datasets_total: int = 0
    datasets_ok: int = 0
    datasets_failed: int = 0
    rows_fetched: int = 0
    rows_new: int = 0
    rows_updated: int = 0
    rows_skipped: int = 0
    quality_score: float = 100.0
    message: str = ""
    steps: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)
