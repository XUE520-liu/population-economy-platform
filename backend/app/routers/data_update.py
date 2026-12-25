# -*- coding: utf-8 -*-
"""Admin API for the automatic data download & update module.

All endpoints require the admin role. Heavy batch execution runs in a worker
thread (single batch at a time via the pipeline RunManager lock).

Endpoints
---------
GET  /api/v1/data-update/sources          source catalogue + incremental state
POST /api/v1/data-update/run              trigger a batch (force/dry_run)
GET  /api/v1/data-update/status           current/latest batch report
GET  /api/v1/data-update/journal          per-dataset update logs
GET  /api/v1/data-update/quality/latest   newest quality report + findings
GET  /api/v1/data-update/panel            browse the fused silver panel
GET  /api/v1/data-update/grid             registered gridded archives
GET  /api/v1/data-update/tree             browse a source metadata tree (NBS)
"""
from __future__ import annotations

import json
import logging
from typing import Any, Optional

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from app.dependencies import get_admin_user
from app.models.auth import User
from app.services.data_update import config as du_config
from app.services.data_update import pipeline, storage
from app.services.data_update.sources import available_names, get_source
from app.utils.response import success_response

logger = logging.getLogger(__name__)
router = APIRouter()
ADMIN = Depends(get_admin_user)


class RunRequest(BaseModel):
    sources: Optional[list[str]] = Field(
        default=None,
        description="限定数据源(nbs/pinggu/jiang_grid);省略表示全部")
    force: bool = Field(default=False, description="忽略增量与周期门禁强制执行")
    dry_run: bool = Field(default=False, description="只生成下载计划,不真正下载")


def _df_json(df: pd.DataFrame, limit: Optional[int] = None) -> list[dict]:
    if df is None or df.empty:
        return []
    if limit:
        df = df.head(limit)
    return json.loads(df.where(pd.notna(df), None).to_json(
        orient="records", force_ascii=False, date_format="iso"))


@router.get("/data-update/sources")
async def list_sources(_admin: User = ADMIN) -> dict[str, Any]:
    catalogue = []
    for name in available_names():
        src = get_source(name)
        try:
            specs = src.list_datasets()
        except Exception as exc:
            specs = []
            logger.warning("list datasets for %s failed: %s", name, exc)
        catalogue.append({
            "name": name,
            "label": src.label,
            "datasets": [
                {"dataset_key": s.dataset_key, "indicator": s.indicator,
                 "priority": s.priority,
                 "update_frequency_days": s.update_frequency_days}
                for s in specs
            ],
        })
    states = _df_json(storage.all_source_states())
    return success_response(msg="ok", data={"sources": catalogue,
                                            "states": states})


@router.post("/data-update/run")
async def run_pipeline(req: RunRequest, _admin: User = ADMIN) -> dict[str, Any]:
    if pipeline.manager.running:
        raise HTTPException(status_code=409, detail="已有数据更新任务正在执行")
    if req.sources:
        unknown = sorted(set(req.sources) - set(available_names()))
        if unknown:
            raise HTTPException(
                status_code=400,
                detail=f"未知数据源: {unknown}; 可选: {available_names()}")
    report = await run_in_threadpool(
        pipeline.manager.run, source_names=req.sources,
        force=req.force, dry_run=req.dry_run)
    return success_response(msg="批次已完成", data=report.to_dict())


@router.get("/data-update/status")
async def get_status(_admin: User = ADMIN) -> dict[str, Any]:
    return success_response(msg="ok", data=pipeline.pipeline_status())


@router.get("/data-update/journal")
async def get_journal(
    limit: int = Query(50, ge=1, le=500),
    source: Optional[str] = None,
    _admin: User = ADMIN,
) -> dict[str, Any]:
    return success_response(msg="ok",
                            data={"entries": _df_json(
                                storage.recent_journal(limit, source))})


@router.get("/data-update/quality/latest")
async def latest_quality(
    findings_limit: int = Query(100, ge=1, le=500),
    _admin: User = ADMIN,
) -> dict[str, Any]:
    latest = storage.latest_batch_report()
    report = None
    if latest and latest.get("batch_id"):
        path = f"{du_config.REPORT_DIR}/quality_{latest['batch_id']}.json"
        import os
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                report = json.load(f)
    data = {
        "report": report,
        "findings": _df_json(storage.latest_findings(findings_limit)),
    }
    return success_response(msg="ok", data=data)


@router.get("/data-update/panel")
async def get_panel(
    indicator: Optional[str] = None,
    year: Optional[int] = Query(None, ge=1949, le=2100),
    limit: int = Query(200, ge=1, le=5000),
    _admin: User = ADMIN,
) -> dict[str, Any]:
    df = storage.read_silver(indicator=indicator, year=year)
    return success_response(
        msg="ok",
        data={"total": int(len(df)), "rows": _df_json(df, limit)})


@router.get("/data-update/grid")
async def get_grid(_admin: User = ADMIN) -> dict[str, Any]:
    return success_response(
        msg="ok", data={"files": _df_json(storage.grid_registry_df())})


@router.get("/data-update/tree")
async def browse_tree(
    source: str = "nbs",
    dbcode: str = "fsnd",
    wdcode: str = "zb",
    node: str = "zb",
    recursive: bool = False,
    _admin: User = ADMIN,
) -> dict[str, Any]:
    try:
        src = get_source(source)
        nodes = await run_in_threadpool(
            src.tree, dbcode=dbcode, wdcode=wdcode, node_id=node,
            recursive=recursive)
    except NotImplementedError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception:
        logger.exception("upstream tree browse failed (source=%s)", source)
        raise HTTPException(status_code=502, detail="上游数据源访问失败，请稍后重试")
    return success_response(msg="ok", data={"nodes": nodes})
