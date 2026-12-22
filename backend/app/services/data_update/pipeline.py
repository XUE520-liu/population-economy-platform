# -*- coding: utf-8 -*-
"""End-to-end automated data pipeline orchestration.

Sequence per batch::

    network probe -> learned schedule -> fetch (incremental gates)
    -> bronze audit -> normalise -> multi-source fusion (silver panel)
    -> quality check (rules + IsolationForest + autoencoder)
    -> feature engineering (Parquet) -> journal + scheduler self-learning

One source failing (WAF block, unpublished year, corrupt workbook) never
aborts the batch -- the batch is marked "partial" and remaining sources run.
"""
from __future__ import annotations

import logging
import math
import os
import threading
import uuid
from datetime import datetime, timezone
from typing import Optional

import pandas as pd

from . import config, features as feature_eng, fusion, quality, scheduler, storage
from .journal import append_log, utc_now_iso
from .models import BatchReport
from .sources import all_sources, available_names

logger = logging.getLogger(__name__)


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


class DataUpdatePipeline:
    def __init__(self, http=None):
        self.http = http

    # ------------------------------------------------------------------ #
    def run(self, source_names: Optional[list[str]] = None, *,
            force: bool = False, dry_run: bool = False) -> BatchReport:
        config.ensure_dirs()
        storage.init_db()
        batch_id = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S") + \
            "-" + uuid.uuid4().hex[:8]
        report = BatchReport(batch_id=batch_id, started_at=_now(),
                             status="running")
        storage.save_batch_report(report)

        try:
            return self._run(report, source_names, force, dry_run)
        except Exception as exc:
            logger.exception("data update batch failed")
            report.status = "failed"
            report.message = f"fatal: {exc}"
            report.finished_at = _now()
            storage.save_batch_report(report)
            append_log({"event": "batch_finished", "batch_id": batch_id,
                        "status": "failed", "error": str(exc)})
            return report

    # ------------------------------------------------------------------ #
    def _run(self, report: BatchReport, source_names, force, dry_run) -> BatchReport:
        sources = all_sources(source_names, http=self.http)
        specs = []
        for src in sources:
            try:
                specs.extend(src.list_datasets())
            except Exception as exc:
                logger.warning("source %s discovery failed: %s", src.name, exc)
        report.datasets_total = len(specs)

        network = {"reachable": True, "blocked": False, "rtt_ms": 0,
                   "error": 0}
        if not dry_run and sources:
            network = sources[0].http.probe()

        states = {}
        for spec in specs:
            states[(spec.source, spec.dataset_key)] = storage.get_source_state(
                spec.source, spec.dataset_key)

        plans = scheduler.plan(specs, states, network, force=force)
        plan_preview = [
            {"source": p["spec"].source, "dataset": p["spec"].dataset_key,
             "score": p["score"], "fetch": p["fetch"], "reason": p["reason"],
             "blocked": p["blocked"]}
            for p in plans
        ]
        report.steps.append({"step": "schedule", "network": network,
                             "plan": plan_preview})
        append_log({"event": "batch_started", "batch_id": report.batch_id,
                    "datasets": len(specs), "force": force,
                    "network": network})

        if dry_run:
            report.status = "success"
            report.message = "dry-run: schedule only, no downloads"
            report.finished_at = _now()
            storage.save_batch_report(report)
            return report

        specs_by_key = {
            (s.source, s.dataset_key): s for s in specs
        }
        indicator_hint = {
            s.dataset_key: s.indicator
            for s in specs
        }
        transforms = {
            s.dataset_key: (s.params or {}).get("transform", "")
            for s in specs
        }
        source_by_name = {s.name: s for s in sources}

        all_findings = []
        for p in plans:
            spec = p["spec"]
            source = source_by_name[spec.source]
            state = states.get((spec.source, spec.dataset_key))
            started = _now()

            if not p["fetch"]:
                self._journal(report, spec, started, "skipped", 0, 0, 0, 0, 0,
                              100.0, p["reason"])
                report.steps.append({"step": "skip", "source": spec.source,
                                     "dataset": spec.dataset_key,
                                     "reason": p["reason"]})
                continue

            result = source.fetch(spec, state, force=force)
            finished = _now()

            # --- bronze ---
            storage.append_bronze(report.batch_id, result.records)
            # --- normalise ---
            normalized, norm_findings = fusion.normalize_records(
                report.batch_id, result.records, indicator_hint, transforms)
            counts = storage.upsert_normalized(report.batch_id, normalized)
            all_findings.extend(norm_findings)

            status = "success" if result.ok else "failed"
            if result.ok:
                report.datasets_ok += 1
                self._on_success_state(spec, result, started, counts)
            else:
                report.datasets_failed += 1
                self._on_failure_state(spec, result, started)

            for fn in result.processed_files:
                storage.set_inbox_batch(fn, report.batch_id)

            report.rows_fetched += result.row_count
            report.rows_new += counts["new"]
            report.rows_updated += counts["updated"]
            report.rows_skipped += counts["skipped"]

            self._journal(report, spec, started, status,
                          result.row_count, counts["new"], counts["updated"],
                          counts["skipped"], result.bytes_received,
                          100.0, result.message, finished)
            self._record_utility(report, spec, p["features"], result, counts)
            report.steps.append({
                "step": "fetch", "source": spec.source,
                "dataset": spec.dataset_key, "status": status,
                "rows": result.row_count, "new": counts["new"],
                "updated": counts["updated"], "skipped": counts["skipped"],
                "not_modified": result.not_modified,
                "latency_ms": result.latency_ms, "message": result.message,
            })
            append_log({"event": "fetch", "batch_id": report.batch_id,
                        "source": spec.source, "dataset": spec.dataset_key,
                        "status": status, "rows": result.row_count,
                        "new": counts["new"], "updated": counts["updated"],
                        "bytes": result.bytes_received,
                        "message": result.message})

        # --- fusion (silver panel + revisions) ---
        panel, revisions, fusion_findings, fuse_stats = fusion.fuse(
            report.batch_id)
        all_findings.extend(fusion_findings)
        report.steps.append({"step": "fusion", **fuse_stats})
        append_log({"event": "fusion", "batch_id": report.batch_id,
                    **{k: int(v) for k, v in fuse_stats.items()
                       if isinstance(v, (int, float))}})

        # --- Parquet snapshots ---
        self._export_snapshots(panel)

        # --- quality ---
        qreport = quality.run_quality_check(report.batch_id, panel)
        all_findings.extend(qreport["_findings"])
        report.quality_score = qreport["score"]
        storage.insert_findings(all_findings)
        qreport_clean = {k: v for k, v in qreport.items() if k != "_findings"}
        report.steps.append({"step": "quality", **qreport_clean})
        append_log({"event": "quality", "batch_id": report.batch_id,
                    "score": qreport["score"], "counts": qreport["counts"],
                    "by_rule": qreport["by_rule"]})

        # --- feature engineering for stage-2 training ---
        try:
            feat_df, feat_dir = feature_eng.build_feature_store(panel)
            report.steps.append({"step": "features",
                                 "feature_rows": int(len(feat_df)),
                                 "feature_columns": int(len(feat_df.columns)),
                                 "path": feat_dir})
        except Exception as exc:
            logger.warning("feature engineering failed: %s", exc)
            report.steps.append({"step": "features", "error": str(exc)})

        # --- scheduler self-improvement ---
        try:
            trained = scheduler.LearnedRanker().train()
            report.steps.append({"step": "ranker_train", **trained})
        except Exception as exc:
            logger.warning("ranker training failed: %s", exc)

        report.status = "partial" if report.datasets_failed else "success"
        if report.datasets_total == 0:
            report.message = "no datasets available (inbox empty / sources not configured)"
        report.finished_at = _now()
        storage.save_batch_report(report)
        append_log({"event": "batch_finished", "batch_id": report.batch_id,
                    "status": report.status,
                    "rows_fetched": report.rows_fetched,
                    "rows_new": report.rows_new,
                    "rows_updated": report.rows_updated,
                    "quality_score": report.quality_score})
        return report

    # ------------------------------------------------------------------ #
    @staticmethod
    def _on_success_state(spec, result, started, counts) -> None:
        state = storage.get_source_state(spec.source, spec.dataset_key) or {}
        prev_avg = float(state.get("avg_latency_ms") or 0)
        prev_n = float(state.get("success_count") or 0)
        latency = result.latency_ms or 0
        avg = int((prev_avg * prev_n + latency) / (prev_n + 1))
        storage.update_source_state(
            spec.source, spec.dataset_key,
            last_fetch_at=started, last_success_at=started,
            last_etag=result.etag, last_modified=result.last_modified,
            last_hash=result.content_hash, status="success",
            success_count=int(state.get("success_count") or 0) + 1,
            avg_latency_ms=avg,
            last_rows=result.row_count,
            last_message=result.message[:300],
        )

    @staticmethod
    def _on_failure_state(spec, result, started) -> None:
        state = storage.get_source_state(spec.source, spec.dataset_key) or {}
        storage.update_source_state(
            spec.source, spec.dataset_key,
            last_fetch_at=started, status="failed",
            fail_count=int(state.get("fail_count") or 0) + 1,
            last_message=result.message[:300],
        )

    @staticmethod
    def _journal(report, spec, started, status, rows, new, updated, skipped,
                 bytes_recv, score, message, finished=None) -> None:
        storage.append_journal(
            report.batch_id, spec.source, spec.dataset_key, started,
            finished or _now(), status, rows, new, updated, skipped,
            bytes_recv, score, message)

    @staticmethod
    def _record_utility(report, spec, feats, result, counts) -> None:
        if result.ok:
            gain = counts["new"] + counts["updated"]
            utility = 0.2 + min(1.0, gain / 50.0) \
                + 0.1 * (1 if counts["new"] else 0)
            if result.not_modified:
                utility = 0.05          # 304s are cheap but add little value
        else:
            utility = -0.5
        utility -= min(0.3, math.log1p(result.latency_ms) / 100.0)
        storage.record_scheduler_sample(
            report.batch_id, spec.source, spec.dataset_key, feats,
            success=bool(result.ok), latency_ms=result.latency_ms,
            rows_updated=counts["updated"], utility=round(utility, 4))

    @staticmethod
    def _export_snapshots(panel: pd.DataFrame) -> None:
        con = storage.connect()
        try:
            bronze = con.execute("SELECT * FROM bronze_raw").fetchdf()
            normalized = con.execute("SELECT * FROM normalized_data").fetchdf()
        finally:
            con.close()
        storage.export_parquet(bronze, config.BRONZE_PARQUET_DIR,
                               partition_by=["source"])
        storage.export_parquet(normalized,
                               os.path.join(config.PARQUET_DIR, "normalized"),
                               partition_by=["indicator"])
        storage.export_parquet(panel, config.SILVER_PARQUET_DIR,
                               partition_by=["indicator"])


# --------------------------------------------------------------------------- #
# Singleton runner with a process-wide lock (admin API trigger)
# --------------------------------------------------------------------------- #
class RunManager:
    def __init__(self):
        self._lock = threading.Lock()
        self._last_report: Optional[BatchReport] = None

    def run(self, **kwargs) -> BatchReport:
        if not self._lock.acquire(blocking=False):
            raise RuntimeError("another data-update batch is already running")
        try:
            report = DataUpdatePipeline().run(**kwargs)
            self._last_report = report
            return report
        finally:
            self._lock.release()

    @property
    def running(self) -> bool:
        return self._lock.locked()

    @property
    def last_report(self) -> Optional[BatchReport]:
        if self._last_report is not None:
            return self._last_report
        data = storage.latest_batch_report()
        return _hydrate(data) if data else None


def _hydrate(data: dict) -> BatchReport:
    return BatchReport(
        batch_id=data["batch_id"], started_at=data["started_at"],
        finished_at=data.get("finished_at", ""), status=data.get("status", ""),
        datasets_total=data.get("datasets_total", 0),
        datasets_ok=data.get("datasets_ok", 0),
        datasets_failed=data.get("datasets_failed", 0),
        rows_fetched=data.get("rows_fetched", 0),
        rows_new=data.get("rows_new", 0),
        rows_updated=data.get("rows_updated", 0),
        rows_skipped=data.get("rows_skipped", 0),
        quality_score=data.get("quality_score", 0.0),
        message=data.get("message", ""), steps=data.get("steps", []),
    )


manager = RunManager()
