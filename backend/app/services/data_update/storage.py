# -*- coding: utf-8 -*-
"""DuckDB-backed storage for the data-update module.

Layered storage (medallion architecture)
----------------------------------------
bronze_raw        append-only, exactly-as-downloaded payloads (auditable)
normalized_data   per-source current values after dictionary/unit normalisation
silver_panel      fused cross-source provincial panel (what models consume)
grid_registry     downloaded gridded archives + content hashes
grid_series       province-level aggregates produced from the grids
source_state      incremental cursors (ETag / Last-Modified / hash / counters)
update_journal    one row per dataset fetch inside a batch (traceability)
batch_report      one row per pipeline batch, full JSON report
quality_findings  every anomaly/missing/inconsistency with severity
revision_log      old/new value whenever the fused panel changes
inbox_state       processed manual Excel drops (dedup by file hash)
scheduler_history feature/outcome samples that train the learned download ranker

DuckDB permits only one connection configuration per file, so every public
helper opens a short-lived read/write connection (the pipeline is sequential).
Parquet snapshots of bronze/silver/feature layers are exported for tools that
prefer file-based access.
"""
from __future__ import annotations

import json
import logging
import os
from typing import Any, Iterable, Optional

import duckdb
import pandas as pd

from . import config
from .models import (
    BatchReport,
    NormalizedRecord,
    QualityFinding,
    RawRecord,
)

logger = logging.getLogger(__name__)

_SCHEMA = """
CREATE SEQUENCE IF NOT EXISTS sched_seq START 1;
CREATE SEQUENCE IF NOT EXISTS finding_seq START 1;
CREATE TABLE IF NOT EXISTS bronze_raw (
    batch_id VARCHAR, source VARCHAR, dataset_key VARCHAR,
    indicator_raw VARCHAR, province_raw VARCHAR, year_str VARCHAR,
    value_str VARCHAR, unit_raw VARCHAR, caliber VARCHAR,
    source_url VARCHAR, fetched_at TIMESTAMP, content_hash VARCHAR
);
CREATE TABLE IF NOT EXISTS normalized_data (
    source VARCHAR, dataset_key VARCHAR, province_code VARCHAR,
    province_name VARCHAR, indicator VARCHAR, year INTEGER,
    value DOUBLE, unit VARCHAR, caliber VARCHAR, source_url VARCHAR,
    fetched_at TIMESTAMP, content_hash VARCHAR, batch_id VARCHAR,
    PRIMARY KEY (source, dataset_key, province_code, indicator, year, caliber)
);
CREATE TABLE IF NOT EXISTS silver_panel (
    province_code VARCHAR, province_name VARCHAR, indicator VARCHAR,
    year INTEGER, caliber VARCHAR, value DOUBLE, unit VARCHAR,
    source VARCHAR, dataset_key VARCHAR, updated_at TIMESTAMP, batch_id VARCHAR,
    PRIMARY KEY (province_code, indicator, year, caliber)
);
CREATE TABLE IF NOT EXISTS grid_registry (
    source VARCHAR, dataset_key VARCHAR, file_path VARCHAR,
    variable VARCHAR, year INTEGER, file_size BIGINT, content_hash VARCHAR,
    etag VARCHAR, last_modified VARCHAR,
    downloaded_at TIMESTAMP, batch_id VARCHAR,
    PRIMARY KEY (source, dataset_key, file_path)
);
CREATE TABLE IF NOT EXISTS grid_series (
    dataset_key VARCHAR, province_code VARCHAR, province_name VARCHAR,
    variable VARCHAR, year INTEGER, value DOUBLE, unit VARCHAR,
    batch_id VARCHAR, updated_at TIMESTAMP,
    PRIMARY KEY (dataset_key, province_code, variable, year)
);
CREATE TABLE IF NOT EXISTS source_state (
    source VARCHAR, dataset_key VARCHAR,
    last_fetch_at TIMESTAMP, last_success_at TIMESTAMP,
    last_etag VARCHAR, last_modified VARCHAR, last_hash VARCHAR,
    status VARCHAR, fail_count INTEGER DEFAULT 0, success_count INTEGER DEFAULT 0,
    avg_latency_ms INTEGER DEFAULT 0, last_rows INTEGER DEFAULT 0,
    last_message VARCHAR,
    PRIMARY KEY (source, dataset_key)
);
CREATE TABLE IF NOT EXISTS update_journal (
    batch_id VARCHAR, source VARCHAR, dataset_key VARCHAR,
    started_at TIMESTAMP, finished_at TIMESTAMP, status VARCHAR,
    rows_fetched INTEGER, rows_new INTEGER, rows_updated INTEGER,
    rows_skipped INTEGER, bytes_received BIGINT, quality_score DOUBLE,
    message VARCHAR
);
CREATE TABLE IF NOT EXISTS batch_report (
    batch_id VARCHAR PRIMARY KEY, started_at TIMESTAMP, finished_at TIMESTAMP,
    status VARCHAR, report_json VARCHAR
);
CREATE TABLE IF NOT EXISTS quality_findings (
    id BIGINT DEFAULT nextval('finding_seq'),
    batch_id VARCHAR, source VARCHAR, province_code VARCHAR, province_name VARCHAR,
    indicator VARCHAR, year INTEGER, value DOUBLE, rule VARCHAR,
    severity VARCHAR, detail VARCHAR, detected_at TIMESTAMP
);
CREATE TABLE IF NOT EXISTS revision_log (
    province_code VARCHAR, indicator VARCHAR, year INTEGER, caliber VARCHAR,
    old_value DOUBLE, new_value DOUBLE, old_source VARCHAR, new_source VARCHAR,
    batch_id VARCHAR, changed_at TIMESTAMP,
    PRIMARY KEY (province_code, indicator, year, caliber, batch_id)
);
CREATE TABLE IF NOT EXISTS inbox_state (
    file_name VARCHAR PRIMARY KEY, content_hash VARCHAR, indicator VARCHAR,
    rows INTEGER, processed_at TIMESTAMP, batch_id VARCHAR
);
CREATE TABLE IF NOT EXISTS scheduler_history (
    id INTEGER PRIMARY KEY DEFAULT (nextval('sched_seq')),
    batch_id VARCHAR, source VARCHAR, dataset_key VARCHAR,
    features_json VARCHAR, success BOOLEAN, latency_ms INTEGER,
    rows_updated INTEGER, utility DOUBLE, created_at TIMESTAMP
);
"""


def connect() -> duckdb.DuckDBPyConnection:
    config.ensure_dirs()
    return duckdb.connect(config.DUCKDB_PATH)


def init_db() -> None:
    con = connect()
    try:
        con.execute(_SCHEMA)
        con.commit()
    finally:
        con.close()


# --------------------------------------------------------------------------- #
# Bronze: append-only raw history
# --------------------------------------------------------------------------- #
def append_bronze(batch_id: str, records: Iterable[RawRecord]) -> int:
    rows = [
        (r.source, r.dataset_key, r.indicator_raw, r.province_raw,
         str(r.year_raw), None if r.value_raw is None else str(r.value_raw),
         r.unit_raw, r.caliber, r.source_url, r.fetched_at, r.content_hash)
        for r in records
    ]
    if not rows:
        return 0
    con = connect()
    try:
        con.executemany(
            """INSERT INTO bronze_raw VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [(batch_id, *r) for r in rows],
        )
        con.commit()
        return len(rows)
    finally:
        con.close()


# --------------------------------------------------------------------------- #
# Normalized per-source layer (idempotent upsert, returns new/updated counts)
# --------------------------------------------------------------------------- #
def upsert_normalized(batch_id: str, records: list[NormalizedRecord]) -> dict:
    """Merge normalized rows; count brand-new keys vs value revisions.

    Rows whose (key, value, source) are unchanged count as skipped -- this is
    the row-level incremental gate that avoids pointless fusion churn.
    """
    if not records:
        return {"new": 0, "updated": 0, "skipped": 0}
    con = connect()
    counts = {"new": 0, "updated": 0, "skipped": 0}
    try:
        for r in records:
            old = con.execute(
                """SELECT value, content_hash FROM normalized_data
                   WHERE source=? AND dataset_key=? AND province_code=?
                     AND indicator=? AND year=? AND caliber=?""",
                [r.source, r.dataset_key, r.province_code, r.indicator,
                 r.year, r.caliber],
            ).fetchone()
            if old is None:
                counts["new"] += 1
            elif abs((old[0] or 0.0) - r.value) < 1e-9 and old[1] == r.content_hash:
                counts["skipped"] += 1
                continue
            else:
                counts["updated"] += 1
            con.execute(
                """INSERT INTO normalized_data VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT (source, dataset_key, province_code, indicator,
                               year, caliber)
                   DO UPDATE SET province_name=excluded.province_name,
                       value=excluded.value, unit=excluded.unit,
                       source_url=excluded.source_url,
                       fetched_at=excluded.fetched_at,
                       content_hash=excluded.content_hash,
                       batch_id=excluded.batch_id""",
                [r.source, r.dataset_key, r.province_code, r.province_name,
                 r.indicator, r.year, r.value, r.unit, r.caliber,
                 r.source_url, r.fetched_at, r.content_hash, batch_id],
            )
        con.commit()
        return counts
    finally:
        con.close()


def read_normalized() -> pd.DataFrame:
    con = connect()
    try:
        return con.execute(
            """SELECT source, dataset_key, province_code, province_name,
                      indicator, year, value, unit, caliber
               FROM normalized_data"""
        ).fetchdf()
    finally:
        con.close()


# --------------------------------------------------------------------------- #
# Silver fused panel
# --------------------------------------------------------------------------- #
def replace_silver(panel: pd.DataFrame, revisions: pd.DataFrame,
                   batch_id: str) -> dict:
    """Upsert the fused panel; append revision rows for every changed value."""
    con = connect()
    try:
        n_up = 0
        for row in panel.itertuples(index=False):
            con.execute(
                """INSERT INTO silver_panel VALUES (?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT (province_code, indicator, year, caliber)
                   DO UPDATE SET province_name=excluded.province_name,
                       value=excluded.value, unit=excluded.unit,
                       source=excluded.source, dataset_key=excluded.dataset_key,
                       updated_at=excluded.updated_at, batch_id=excluded.batch_id""",
                list(row),
            )
            n_up += 1
        for row in revisions.itertuples(index=False):
            con.execute(
                """INSERT OR IGNORE INTO revision_log VALUES (?,?,?,?,?,?,?,?,?,?)""",
                list(row),
            )
        con.commit()
        return {"silver_rows": n_up, "revisions": len(revisions)}
    finally:
        con.close()


def read_silver(indicator: Optional[str] = None,
                year: Optional[int] = None) -> pd.DataFrame:
    sql = "SELECT * FROM silver_panel WHERE 1=1"
    params: list[Any] = []
    if indicator:
        sql += " AND indicator=?"
        params.append(indicator)
    if year:
        sql += " AND year=?"
        params.append(year)
    sql += " ORDER BY indicator, province_code, year"
    con = connect()
    try:
        return con.execute(sql, params).fetchdf()
    finally:
        con.close()


# --------------------------------------------------------------------------- #
# Gridded data
# --------------------------------------------------------------------------- #
def grid_file_state(dataset_key: str, file_path: str) -> Optional[dict]:
    con = connect()
    try:
        row = con.execute(
            "SELECT content_hash, etag, last_modified FROM grid_registry "
            "WHERE dataset_key=? AND file_path=?",
            [dataset_key, file_path],
        ).fetchone()
        if not row:
            return None
        return {"content_hash": row[0], "etag": row[1] or "",
                "last_modified": row[2] or ""}
    finally:
        con.close()


def register_grid_file(batch_id: str, source: str, spec: dict, file_path: str,
                       size: int, content_hash: str, year: Optional[int],
                       downloaded_at: str, etag: str = "",
                       last_modified: str = "") -> None:
    con = connect()
    try:
        con.execute(
            """INSERT INTO grid_registry VALUES (?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT (source, dataset_key, file_path)
               DO UPDATE SET file_size=excluded.file_size,
                   content_hash=excluded.content_hash,
                   etag=excluded.etag, last_modified=excluded.last_modified,
                   downloaded_at=excluded.downloaded_at,
                   batch_id=excluded.batch_id, year=excluded.year""",
            [source, spec["dataset_key"], file_path, spec["variable"],
             year, size, content_hash, etag, last_modified,
             downloaded_at, batch_id],
        )
        con.commit()
    finally:
        con.close()


def upsert_grid_series(batch_id: str, df: pd.DataFrame) -> int:
    if df.empty:
        return 0
    con = connect()
    try:
        for row in df.itertuples(index=False):
            con.execute(
                """INSERT INTO grid_series VALUES (?,?,?,?,?,?,?,?,?)
                   ON CONFLICT (dataset_key, province_code, variable, year)
                   DO UPDATE SET province_name=excluded.province_name,
                       value=excluded.value, unit=excluded.unit,
                       batch_id=excluded.batch_id, updated_at=excluded.updated_at""",
                list(row),
            )
        con.commit()
        return len(df)
    finally:
        con.close()


def grid_registry_df() -> pd.DataFrame:
    con = connect()
    try:
        return con.execute(
            "SELECT dataset_key, file_path, variable, year, file_size, "
            "content_hash, downloaded_at FROM grid_registry ORDER BY downloaded_at DESC"
        ).fetchdf()
    finally:
        con.close()


# --------------------------------------------------------------------------- #
# Source state (incremental cursors)
# --------------------------------------------------------------------------- #
def get_source_state(source: str, dataset_key: str) -> Optional[dict]:
    con = connect()
    try:
        row = con.execute(
            "SELECT * FROM source_state WHERE source=? AND dataset_key=?",
            [source, dataset_key],
        ).fetchone()
        if not row:
            return None
        cols = [d[0] for d in con.description]
        return dict(zip(cols, row))
    finally:
        con.close()


def update_source_state(source: str, dataset_key: str, **fields) -> None:
    state = get_source_state(source, dataset_key)
    con = connect()
    try:
        if state is None:
            con.execute(
                "INSERT INTO source_state (source, dataset_key) VALUES (?, ?)",
                [source, dataset_key],
            )
        sets = ", ".join(f"{k}=?" for k in fields)
        params = list(fields.values()) + [source, dataset_key]
        con.execute(
            f"UPDATE source_state SET {sets} WHERE source=? AND dataset_key=?",
            params,
        )
        con.commit()
    finally:
        con.close()


def all_source_states() -> pd.DataFrame:
    con = connect()
    try:
        return con.execute(
            "SELECT source, dataset_key, last_fetch_at, last_success_at, "
            "status, fail_count, success_count, avg_latency_ms, last_rows, "
            "last_message FROM source_state"
        ).fetchdf()
    finally:
        con.close()


# --------------------------------------------------------------------------- #
# Journal / batch reports / findings / inbox / scheduler history
# --------------------------------------------------------------------------- #
def append_journal(batch_id: str, source: str, dataset_key: str,
                   started_at: str, finished_at: str, status: str,
                   rows_fetched: int, rows_new: int, rows_updated: int,
                   rows_skipped: int, bytes_received: int,
                   quality_score: float, message: str) -> None:
    con = connect()
    try:
        con.execute(
            "INSERT INTO update_journal VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [batch_id, source, dataset_key, started_at, finished_at, status,
             rows_fetched, rows_new, rows_updated, rows_skipped,
             bytes_received, quality_score, message[:500]],
        )
        con.commit()
    finally:
        con.close()


def save_batch_report(report: BatchReport) -> None:
    con = connect()
    try:
        con.execute(
            """INSERT INTO batch_report VALUES (?,?,?,?,?)
               ON CONFLICT (batch_id) DO UPDATE SET
                 finished_at=excluded.finished_at, status=excluded.status,
                 report_json=excluded.report_json""",
            [report.batch_id, report.started_at,
             report.finished_at or None,
             report.status, json.dumps(report.to_dict(), ensure_ascii=False,
                                       default=str)],
        )
        con.commit()
    finally:
        con.close()


def latest_batch_report() -> Optional[dict]:
    con = connect()
    try:
        row = con.execute(
            "SELECT report_json FROM batch_report ORDER BY started_at DESC LIMIT 1"
        ).fetchone()
        return json.loads(row[0]) if row else None
    finally:
        con.close()


def recent_journal(limit: int = 50, source: Optional[str] = None) -> pd.DataFrame:
    sql = "SELECT * FROM update_journal"
    params: list[Any] = []
    if source:
        sql += " WHERE source=?"
        params.append(source)
    sql += " ORDER BY started_at DESC LIMIT ?"
    params.append(limit)
    con = connect()
    try:
        return con.execute(sql, params).fetchdf()
    finally:
        con.close()


def insert_findings(findings: list[QualityFinding]) -> int:
    if not findings:
        return 0
    con = connect()
    try:
        con.executemany(
            """INSERT INTO quality_findings
               (batch_id, source, province_code, province_name, indicator,
                year, value, rule, severity, detail, detected_at)
               VALUES (?,?,?,?,?,?,?,?,?,?, CURRENT_TIMESTAMP)""",
            [(f.batch_id, f.source, f.province_code, f.province_name,
              f.indicator, f.year, f.value, f.rule, f.severity, f.detail)
             for f in findings],
        )
        con.commit()
        return len(findings)
    finally:
        con.close()


def latest_findings(limit: int = 200) -> pd.DataFrame:
    con = connect()
    try:
        return con.execute(
            "SELECT batch_id, source, province_name, indicator, year, value, "
            "rule, severity, detail, detected_at FROM quality_findings "
            "ORDER BY detected_at DESC LIMIT ?", [limit]
        ).fetchdf()
    finally:
        con.close()


def set_inbox_batch(file_name: str, batch_id: str) -> None:
    con = connect()
    try:
        con.execute("UPDATE inbox_state SET batch_id=? WHERE file_name=?",
                    [batch_id, file_name])
        con.commit()
    finally:
        con.close()


def get_inbox_state(file_name: str) -> Optional[dict]:
    con = connect()
    try:
        row = con.execute(
            "SELECT file_name, content_hash, indicator, rows, processed_at "
            "FROM inbox_state WHERE file_name=?", [file_name]
        ).fetchone()
        if not row:
            return None
        return dict(zip(["file_name", "content_hash", "indicator", "rows",
                         "processed_at"], row))
    finally:
        con.close()


def mark_inbox(batch_id: str, file_name: str, content_hash: str,
               indicator: str, rows: int, processed_at: str) -> None:
    con = connect()
    try:
        con.execute(
            """INSERT INTO inbox_state VALUES (?,?,?,?,?,?)
               ON CONFLICT (file_name) DO UPDATE SET
                 content_hash=excluded.content_hash, indicator=excluded.indicator,
                 rows=excluded.rows, processed_at=excluded.processed_at,
                 batch_id=excluded.batch_id""",
            [file_name, content_hash, indicator, rows, processed_at, batch_id],
        )
        con.commit()
    finally:
        con.close()


def record_scheduler_sample(batch_id: str, source: str, dataset_key: str,
                            features: dict, success: bool, latency_ms: int,
                            rows_updated: int, utility: float) -> None:
    con = connect()
    try:
        con.execute(
            """INSERT INTO scheduler_history
               (batch_id, source, dataset_key, features_json, success,
                latency_ms, rows_updated, utility, created_at)
               VALUES (?,?,?,?,?,?,?,?, CURRENT_TIMESTAMP)""",
            [batch_id, source, dataset_key,
             json.dumps(features, ensure_ascii=False, default=str),
             success, latency_ms, rows_updated, utility],
        )
        con.commit()
    finally:
        con.close()


def scheduler_history_df() -> pd.DataFrame:
    con = connect()
    try:
        return con.execute(
            "SELECT features_json, success, latency_ms, rows_updated, utility "
            "FROM scheduler_history ORDER BY id"
        ).fetchdf()
    finally:
        con.close()


# --------------------------------------------------------------------------- #
# Parquet snapshots
# --------------------------------------------------------------------------- #
def export_parquet(df: pd.DataFrame, directory: str,
                   partition_by: Optional[list[str]] = None) -> str:
    """Write a Parquet snapshot (optionally partitioned) and return its dir."""
    os.makedirs(directory, exist_ok=True)
    if df.empty:
        return directory
    con = connect()
    try:
        con.register("_export_view", df)
        if partition_by:
            cols = ", ".join(partition_by)
            # Clear the old snapshot first so removed partitions never linger,
            # then write a fresh Hive-partitioned Parquet tree.
            import shutil
            shutil.rmtree(directory, ignore_errors=True)
            os.makedirs(directory, exist_ok=True)
            con.execute(
                f"COPY (SELECT * FROM _export_view) TO ? "
                f"(FORMAT PARQUET, PARTITION_BY ({cols}), OVERWRITE_OR_IGNORE 1)",
                [directory.replace("\\", "/") + "/"],
            )
        else:
            out = os.path.join(directory, "data.parquet").replace("\\", "/")
            if os.path.exists(out):
                os.remove(out)
            con.execute(
                "COPY (SELECT * FROM _export_view) TO ? (FORMAT PARQUET)", [out]
            )
        con.unregister("_export_view")
        return directory
    finally:
        con.close()
