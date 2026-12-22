# -*- coding: utf-8 -*-
"""Weather router — 代理和风天气请求。

用户不会直接访问和风天气 API，所有请求都经由后端代理，仅开放：
  - 空气质量 (air quality)
  - 天气预报 (weather forecast)
  - 天气预警 (weather warnings)
  - 天气指数 (life indices)
  - 天文 (astronomy: sun & moon)

JWT 签名、请求合并与 15 分钟缓存由 ``app.services.weather_client`` 统一实现。
"""
from typing import Any

from fastapi import APIRouter, HTTPException

from app.services.weather_client import fetch_weather_all, is_configured
from app.utils.response import success_response

router = APIRouter()


@router.get("/all", summary="获取当前位置天气数据")
async def get_weather_all(lat: float, lon: float) -> dict[str, Any]:
    """Return combined weather data for a coordinate.

    Includes: city name, current weather, 3-day forecast, warnings,
    air quality, life indices, and astronomy (sun & moon).
    """
    if not is_configured():
        raise HTTPException(
            status_code=503,
            detail="和风天气未配置，请在 .env 中设置 QWEATHER_ISS 和 QWEATHER_SUB",
        )
    return success_response(data=await fetch_weather_all(lat, lon))
