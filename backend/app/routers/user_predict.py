"""用户自定义多因素人口预测路由。

前缀 ``/api/user-predict``，提供：
- GET  /locations        可选地区列表
- GET  /targets          可选预测目标
- GET  /indicators       某地区指标历史序列（已缩放）
- POST /train            训练 6 种模型，返回指标 + 基线预测
- POST /forecast         基于指标覆盖的自定义预测
- POST /sensitivity       单指标敏感度扫描
"""

import logging
from typing import Dict, List, Optional, Union

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from app.services.user_predict import (
    INDICATOR_FEATURES,
    TARGETS,
    get_locations,
    get_indicators,
    train_and_cache,
    forecast_with_overrides,
    sensitivity_sweep,
    get_cache_entry,
)
from app.services.user_predict.service import _serialize_entry
from app.utils.response import success_response

router = APIRouter()
logger = logging.getLogger(__name__)


# --------------------------------------------------------------------------- #
# 请求模型
# --------------------------------------------------------------------------- #
class TrainRequest(BaseModel):
    location: str = "World"
    target: str = "TPopulation1July"
    train_start: Optional[int] = None
    train_end: Optional[int] = None
    forecast_years: int = 25
    extrap_method: str = "linear"  # last | linear | average5


class ForecastRequest(BaseModel):
    location: str = "World"
    target: str = "TPopulation1July"
    model_name: str = "linear"
    overrides: Optional[Dict[str, Union[float, List[float]]]] = None


class SensitivityRequest(BaseModel):
    location: str = "World"
    target: str = "TPopulation1July"
    model_name: str = "linear"
    indicator: str = "CBR"
    sweep_min: Optional[float] = None
    sweep_max: Optional[float] = None
    num_points: int = 30


# --------------------------------------------------------------------------- #
# 辅助：自动训练（缓存未命中时）
# --------------------------------------------------------------------------- #
def _ensure_entry(location: str, target: str) -> dict:
    entry = get_cache_entry(location, target)
    if entry is not None:
        return entry
    try:
        return train_and_cache(location, target, None, None, 25, "linear")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# --------------------------------------------------------------------------- #
# 端点
# --------------------------------------------------------------------------- #
@router.get("/locations")
def list_locations():
    return success_response(data={"locations": get_locations()})


@router.get("/targets")
def list_targets():
    return success_response(data={
        "targets": [{"key": k, "label": v} for k, v in TARGETS.items()],
        "indicators": [{"key": k, "label": _indicator_label(k)} for k in INDICATOR_FEATURES],
    })


@router.get("/indicators")
def indicators_endpoint(
    location: str = Query("World"),
    start_year: Optional[int] = Query(None),
    end_year: Optional[int] = Query(None),
):
    try:
        return success_response(data=get_indicators(
            location, start_year, end_year, INDICATOR_FEATURES + list(TARGETS.keys())
        ))
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/train")
def train(req: TrainRequest):
    try:
        entry = train_and_cache(
            req.location, req.target, req.train_start, req.train_end,
            req.forecast_years, req.extrap_method,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    data = _serialize_entry(entry)
    return success_response(data={
        "location": data["location"],
        "target": data["target"],
        "target_label": TARGETS.get(data["target"], data["target"]),
        "feature_names": data["feature_names"],
        "feature_cols": data["feature_cols"],
        "historical": {"years": data["years"], "values": data["historical"]},
        "indicators": {"time": data["indicators_time"], "columns": data["indicators_columns"]},
        "future_years": data["future_years"],
        "future_indicators": data["future_indicators"],
        "models": data["models"],
        "best_model": data["best_model"],
        "last_year": data["last_year"],
        "extrap_method": req.extrap_method,
    })


@router.post("/forecast")
def forecast(req: ForecastRequest):
    entry = _ensure_entry(req.location, req.target)
    try:
        result = forecast_with_overrides(entry, req.model_name, req.overrides)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return success_response(data=result)


@router.post("/sensitivity")
def sensitivity(req: SensitivityRequest):
    entry = _ensure_entry(req.location, req.target)
    try:
        result = sensitivity_sweep(
            entry, req.model_name, req.indicator,
            req.sweep_min, req.sweep_max, req.num_points,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return success_response(data=result)


def _indicator_label(key: str) -> str:
    labels = {
        "CBR": "粗出生率 (‰)",
        "CDR": "粗死亡率 (‰)",
        "TFR": "总和生育率",
        "LEx": "预期寿命 (岁)",
        "IMR": "婴儿死亡率 (‰)",
        "NetMigrations": "净迁移人数",
    }
    return labels.get(key, key)
