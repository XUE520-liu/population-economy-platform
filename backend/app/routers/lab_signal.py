# -*- coding: utf-8 -*-
"""City Future Lab -- population/economy weather signal endpoints."""
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from app.services.lab import signal
from app.utils.response import success_response

router = APIRouter()


@router.get("/meta")
def get_meta() -> dict[str, Any]:
    """Signal colors, per-indicator rules and caliber notes."""
    return success_response(data=signal.meta())


@router.get("/national")
def get_national(
    year: int | None = Query(None, ge=2000, le=2100,
                             description="判定年份，缺省取最新可得年份"),
) -> dict[str, Any]:
    """31-province aggregate weather for one year plus full history."""
    data = signal.national_weather(year)
    if data is None:
        raise HTTPException(status_code=404, detail="暂无全国数据")
    return success_response(data=data)


@router.get("/province/{province_code}")
def get_province(
    province_code: str,
    year: int | None = Query(None, ge=2000, le=2100),
) -> dict[str, Any]:
    """One province's six indicator lights and history."""
    data = signal.province_weather(province_code, year)
    if data is None:
        raise HTTPException(status_code=404, detail="未找到该省份数据")
    return success_response(data=data)


@router.get("/ranking")
def get_ranking(
    year: int | None = Query(None, ge=2000, le=2100),
) -> dict[str, Any]:
    """All provinces ranked by overall weather score (rainiest first)."""
    data = signal.weather_ranking(year)
    if not data["provinces"]:
        raise HTTPException(status_code=404, detail="暂无省级数据")
    return success_response(data=data)
