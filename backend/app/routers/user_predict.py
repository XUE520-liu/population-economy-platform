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
from typing import Any, Dict, List, Optional, Union

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from app.dependencies import rate_limit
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
from app.services.user_predict.service import _serialize_entry, sanitize_columns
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
    # 训练参数：用于精确定位同一组模型（缺省则与 /train 时的默认参数对应）
    train_start: Optional[int] = None
    train_end: Optional[int] = None
    forecast_years: int = 25
    extrap_method: str = "linear"
    overrides: Optional[Dict[str, Union[float, List[float]]]] = None


class SensitivityRequest(BaseModel):
    location: str = "World"
    target: str = "TPopulation1July"
    model_name: str = "linear"
    indicator: str = "CBR"
    # 训练参数：与 /train 保持一致才能命中对应模型
    train_start: Optional[int] = None
    train_end: Optional[int] = None
    forecast_years: int = 25
    extrap_method: str = "linear"
    sweep_min: Optional[float] = None
    sweep_max: Optional[float] = None
    num_points: int = 30


# --------------------------------------------------------------------------- #
# 辅助：精确查找已训练模型（不再自动训练，杜绝借预测请求触发重训的 DoS）
# --------------------------------------------------------------------------- #
def _get_entry(req: Union[ForecastRequest, SensitivityRequest]) -> dict:
    entry = get_cache_entry(
        req.location, req.target,
        req.train_start, req.train_end, req.forecast_years, req.extrap_method,
    )
    if entry is None:
        raise HTTPException(
            status_code=404,
            detail="尚未按该参数训练模型，请先调用 /api/user-predict/train",
        )
    return entry


# --------------------------------------------------------------------------- #
# 端点
# --------------------------------------------------------------------------- #
@router.get("/locations")
def list_locations() -> dict[str, Any]:
    return success_response(data={"locations": get_locations()})


@router.get("/targets")
def list_targets() -> dict[str, Any]:
    return success_response(data={
        "targets": [{"key": k, "label": v} for k, v in TARGETS.items()],
        "indicators": [{"key": k, "label": _indicator_label(k)} for k in INDICATOR_FEATURES],
    })


@router.get("/indicators")
def indicators_endpoint(
    location: str = Query("World"),
    start_year: Optional[int] = Query(None),
    end_year: Optional[int] = Query(None),
) -> dict[str, Any]:
    try:
        data = get_indicators(
            location, start_year, end_year, INDICATOR_FEATURES + list(TARGETS.keys())
        )
        data["columns"] = sanitize_columns(data.get("columns", {}))
        return success_response(data=data)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/train")
def train(req: TrainRequest, _: Any = Depends(rate_limit)) -> dict[str, Any]:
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
        "growth_bounds": data["growth_bounds"],
        "demographic_baseline": data["demographic_baseline"],
        # 回显实际生效的训练参数，供前端在 /forecast、/sensitivity 时精确复用
        "train_start": data["train_start"],
        "train_end": data["train_end"],
        "forecast_years": data["forecast_years"],
        "extrap_method": data["extrap_method"],
    })


@router.post("/forecast")
def forecast(req: ForecastRequest) -> dict[str, Any]:
    entry = _get_entry(req)
    try:
        result = forecast_with_overrides(entry, req.model_name, req.overrides)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return success_response(data=result)


@router.post("/sensitivity")
def sensitivity(req: SensitivityRequest) -> dict[str, Any]:
    entry = _get_entry(req)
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
