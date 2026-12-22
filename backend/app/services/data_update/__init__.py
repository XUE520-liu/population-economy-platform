# -*- coding: utf-8 -*-
"""Deep-learning-driven automatic data download & update module.

Public facade::

    from app.services.data_update import run_pipeline
    report = run_pipeline(force=True)

Layers
------
sources/      NBS easyquery, 经管之家 Excel inbox, Jiang Tong gridded archives
scheduler     learned download ranker (heuristic / GBDT / MLP)
incremental   cadence + ETag/304 + payload hash + row-level gates
fusion        province/indicator/unit/caliber normalisation, source priority
quality       rules + IsolationForest + deep autoencoder, quality reports
features      stage-2 model training feature store (Parquet)
storage       DuckDB medallion store + Parquet snapshots
"""
from __future__ import annotations

from .pipeline import DataUpdatePipeline, manager
from . import storage


def run_pipeline(source_names=None, *, force: bool = False,
                 dry_run: bool = False):
    """Execute one full update batch (process-wide singleton lock)."""
    return manager.run(source_names=source_names, force=force,
                       dry_run=dry_run)


def pipeline_status() -> dict:
    report = manager.last_report
    return {
        "running": manager.running,
        "last_batch": report.to_dict() if report else None,
    }


def init() -> None:
    """Create directories and DuckDB tables (idempotent)."""
    storage.init_db()


__all__ = ["run_pipeline", "pipeline_status", "init", "DataUpdatePipeline"]
