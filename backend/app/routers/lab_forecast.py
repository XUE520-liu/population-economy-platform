# -*- coding: utf-8 -*-
"""City Future Lab -- future simulator endpoints (quantile scenario forecast)."""
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.services.lab import common, quant_forecast
from app.utils.response import success_response

router = APIRouter()


class ForecastRequest(BaseModel):
    province: str = Field(..., min_length=6, max_length=6,
                          description="省级行政区划代码")
    target: str = Field(..., description="预测目标指标键")
    horizon: int = Field(5, ge=1, le=quant_forecast.HORIZON_MAX,
                         description="预测年数 1-10")
    scenario: dict[str, float] | None = Field(
        None, description="情景参数 {indicator: delta}，率类为水平偏移，"
                          "存量类为年增速偏移(百分点)")
    model: str = Field("xgb_quantile", description="模型注册名")


@router.get("/params")
def forecast_params() -> dict[str, Any]:
    """Adjustable parameter metadata for the simulator UI."""
    adjustable = []
    for key in common.LAB_INDICATORS:
        meta = common.INDICATOR_META[key]
        adjustable.append({
            "key": key, "label": meta["label"], "short": meta["short"],
            "unit": meta["unit"],
            "kind": "rate" if key in common.RATE_INDICATORS else "stock",
            "delta_range": [-5.0, 5.0], "step": 0.5,
            "delta_meaning": (
                "每年水平偏移 " + meta["unit"]
                if key in common.RATE_INDICATORS
                else "年增速偏移（百分点）"),
        })
    return success_response(data={
        "targets": [t for t in common.FORECAST_TARGETS
                    if t in {i["key"] for i in common.available_indicators()}],
        "adjustable": adjustable,
        "model": quant_forecast.registry.get("xgb_quantile").name,
        "horizon_max": quant_forecast.HORIZON_MAX,
        "disclaimer": common.DISCLAIMER_FORECAST,
    })


@router.get("/presets")
def forecast_presets() -> dict[str, Any]:
    """Named scenario presets shown as quick buttons in the simulator."""
    presets = [
        {"key": "baseline", "name": "基准延续",
         "description": "各项指标按近期惯性自然外推",
         "scenario": {}},
        {"key": "economy_boom", "name": "经济提速",
         "description": "GDP 与人均 GDP 年增速各上调 1 个百分点",
         "scenario": {"gdp": 1.0, "gdp_per_capita": 1.0}},
        {"key": "baby_boom", "name": "生育提振",
         "description": "出生率每年抬高 2 个千分点",
         "scenario": {"birth_rate": 2.0}},
        {"key": "urban_speed", "name": "城镇化加速",
         "description": "城镇人口年增速上调 1 个百分点",
         "scenario": {"pop_urban_stock": 1.0}},
        {"key": "dual_pressure", "name": "双重压力",
         "description": "出生率下调 1 个千分点且 GDP 增速下调 1 个百分点",
         "scenario": {"birth_rate": -1.0, "gdp": -1.0}},
    ]
    return success_response(data={"presets": presets})


@router.post("/run")
def run_forecast(req: ForecastRequest) -> dict[str, Any]:
    """Quantile scenario forecast for one province and target."""
    if req.target not in common.FORECAST_TARGETS:
        raise HTTPException(status_code=400,
                            detail=f"不支持的预测目标: {req.target}")
    if req.model not in quant_forecast.registry:
        raise HTTPException(status_code=400,
                            detail=f"未知模型: {req.model}")
    unknown = set(req.scenario or {}) - set(common.LAB_INDICATORS)
    if unknown:
        raise HTTPException(status_code=400,
                            detail=f"未知情景参数: {sorted(unknown)}")
    try:
        data = quant_forecast.run_forecast(
            req.province, req.target, req.horizon, req.scenario, req.model)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return success_response(data=data)


@router.get("/validate")
def validate_model(
    target: str = Query(..., description="预测目标指标键"),
    province: str | None = Query(None, description="可选：只看某省误差"),
) -> dict[str, Any]:
    """Backtest quality of the P50 model (walk-forward, last 3 years)."""
    if target not in common.FORECAST_TARGETS:
        raise HTTPException(status_code=400,
                            detail=f"不支持的预测目标: {target}")
    try:
        arts = quant_forecast.get_artifacts(target)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return success_response(data={
        "target": target, "backtest": arts.backtest,
        "model_version": "xgb_quantile_v1",
        "disclaimer": common.DISCLAIMER_FORECAST})
