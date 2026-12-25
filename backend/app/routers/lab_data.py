# -*- coding: utf-8 -*-
"""City Future Lab -- panel data endpoints (time machine / snapshot / id card)."""
import logging
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from app.services.lab import common
from app.utils.response import success_response

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/provinces")
def get_provinces() -> dict[str, Any]:
    """Province list with per-province data coverage."""
    return success_response(data={"provinces": common.list_provinces()})


@router.get("/indicators")
def get_indicators() -> dict[str, Any]:
    """Indicator metadata actually present in the panel (drives the UI)."""
    return success_response(data={
        "indicators": common.available_indicators(),
        "disclaimer_forecast": common.DISCLAIMER_FORECAST,
        "disclaimer_causal": common.DISCLAIMER_CAUSAL,
    })


@router.get("/timemachine")
def time_machine(
    province: str = Query(..., min_length=6, max_length=6,
                          description="省级行政区划代码，如 110000"),
    indicators: str | None = Query(
        None, description="逗号分隔指标键，缺省返回全部可用指标"),
    start: int | None = Query(None, ge=1990, le=2100),
    end: int | None = Query(None, ge=1990, le=2100),
) -> dict[str, Any]:
    """Yearly series for one province -- the time machine backbone."""
    inds = [i.strip() for i in indicators.split(",")] if indicators else None
    try:
        series = common.province_series(province, inds, start, end)
    except Exception:
        logger.exception("province_series failed (province=%s)", province)
        raise HTTPException(status_code=500, detail="数据查询失败，请稍后重试")
    if not series:
        raise HTTPException(status_code=404, detail="未找到该省份的数据")
    return success_response(data={
        "province_code": province, "series": series})


@router.get("/snapshot")
def snapshot(year: int = Query(..., ge=1990, le=2100)) -> dict[str, Any]:
    """Single-year national cross section with YoY, for replay frames."""
    data = common.snapshot(year)
    if not data["provinces"]:
        raise HTTPException(status_code=404, detail=f"{year} 年无数据")
    return success_response(data=data)


@router.get("/profile/{province_code}")
def profile(province_code: str) -> dict[str, Any]:
    """Identity-card aggregate: latest values, 5y means, ranks, radar."""
    data = common.profile(province_code)
    if data is None:
        raise HTTPException(status_code=404, detail="未找到该省份")
    return success_response(data=data)
