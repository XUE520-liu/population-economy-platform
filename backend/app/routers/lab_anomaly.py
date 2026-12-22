# -*- coding: utf-8 -*-
"""City Future Lab -- population contraction ("消失的县城") endpoints."""
from fastapi import APIRouter, HTTPException, Query

from app.services.lab import anomaly
from app.utils.response import success_response

router = APIRouter()


@router.get("/meta")
def get_meta():
    """Status definitions, caliber note (province-only granularity)."""
    return success_response(data=anomaly.meta())


@router.get("/ranking")
def get_ranking(
    year: int | None = Query(
        None, ge=2000, le=2100,
        description="截面年份，缺省取各省最新可得年份"),
):
    """Provinces ranked by population YoY, with contraction summary."""
    try:
        data = anomaly.contraction_ranking(year)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"查询失败: {exc}")
    if not data["provinces"]:
        raise HTTPException(status_code=404, detail="暂无常住人口数据")
    return success_response(data=data)


@router.get("/province/{province_code}")
def get_province(province_code: str):
    """One province's population trajectory with peak/decline signals."""
    data = anomaly.province_detail(province_code)
    if data is None:
        raise HTTPException(status_code=404, detail="未找到该省份的常住人口数据")
    return success_response(data=data)


@router.get("/national")
def get_national():
    """31-province aggregate trajectory with the national turning point."""
    data = anomaly.national_aggregate()
    if not data["series"]:
        raise HTTPException(status_code=404, detail="暂无常住人口数据")
    return success_response(data=data)
