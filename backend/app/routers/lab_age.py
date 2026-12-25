# -*- coding: utf-8 -*-
"""City Future Lab -- age-structure time machine endpoints."""
import logging
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from app.services.lab import age
from app.utils.response import success_response

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/meta")
def get_meta() -> dict[str, Any]:
    """Stage thresholds, band/ratio metadata, caliber note, year coverage."""
    return success_response(data=age.meta())


@router.get("/series")
def get_series(
    province: str = Query(..., min_length=6, max_length=6,
                          description="省级行政区划代码，如 110000"),
    start: int | None = Query(None, ge=2000, le=2100),
    end: int | None = Query(None, ge=2000, le=2100),
) -> dict[str, Any]:
    """Age-band shares + dependency ratios trajectory for one province."""
    try:
        data = age.age_series(province, start, end)
    except Exception:
        logger.exception("age_series failed (province=%s)", province)
        raise HTTPException(status_code=500, detail="数据查询失败，请稍后重试")
    if data is None:
        raise HTTPException(status_code=404, detail="未找到该省份的年龄结构数据")
    return success_response(data=data)


@router.get("/snapshot")
def get_snapshot(year: int = Query(..., ge=2000, le=2100)) -> dict[str, Any]:
    """One-year 31-province cross section ranked by 65+ share.

    Census years (2010/2020) have no routine sample survey; they are served
    from the frozen census-yearbook overlay and tagged ``data_basis=census``.
    If that overlay is unavailable they degrade to 200 plus a ``gap`` flag so
    the client renders an explicit census-year placeholder, never a 404.
    """
    data = age.age_snapshot(year)
    if data.get("gap"):
        return success_response(data=data)
    if not data["provinces"]:
        raise HTTPException(status_code=404, detail=f"{year} 年无年龄结构数据")
    return success_response(data=data)
