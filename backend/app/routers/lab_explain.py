# -*- coding: utf-8 -*-
"""City Future Lab -- AI insight endpoints (SHAP driver explanations)."""
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.services.lab import common, explain
from app.utils.response import success_response

router = APIRouter()


class ExplainRequest(BaseModel):
    province: str = Field(..., min_length=6, max_length=6,
                          description="省级行政区划代码")
    target: str = Field(..., description="解释目标指标键")
    top_n: int = Field(8, ge=3, le=15)


@router.post("/province")
def explain_province(req: ExplainRequest) -> dict[str, Any]:
    """Per-province driver breakdown for the latest observed year."""
    if req.target not in common.FORECAST_TARGETS:
        raise HTTPException(status_code=400,
                            detail=f"不支持的指标: {req.target}")
    try:
        data = explain.explain_province(req.province, req.target,
                                        top_n=req.top_n)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return success_response(data=data)


@router.get("/global")
def explain_global(
    target: str = Query(..., description="解释目标指标键"),
    top_n: int = Query(10, ge=3, le=15),
) -> dict[str, Any]:
    """Global mean-|SHAP| importance for one target."""
    if target not in common.FORECAST_TARGETS:
        raise HTTPException(status_code=400,
                            detail=f"不支持的指标: {target}")
    try:
        data = explain.explain_global(target, top_n=top_n)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return success_response(data=data)
