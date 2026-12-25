import logging

from fastapi import APIRouter, Query
from typing import Any
import pycountry

from app.services.economy.config import INDICATOR_MAP, INDICATOR_UNITS
from app.services.economy.data_loader import (
    load_economy_data, get_countries, get_indicator_data, get_summary_stats
)
from app.services.economy.forecast import smart_forecast, mean_forecast
from app.utils.response import success_response

logger = logging.getLogger(__name__)

router = APIRouter()

def get_country_name_from_iso(iso_code: str) -> str:
    try:
        country = pycountry.countries.get(alpha_3=iso_code)
        return country.name if country else iso_code
    except Exception as exc:
        # 非法/未知 ISO 码：第三方库可能抛任意异常，降级为原始值
        logger.debug("ISO 码 %s 解析国家名失败: %s", iso_code, exc)
        return iso_code

RATIO_INDICATORS_DISPLAY = {"GDP 年增长率 (%)"}
DISPLAY_TO_COLUMN = {v: k for k, v in INDICATOR_MAP.items()}
COLUMN_TO_DISPLAY = INDICATOR_MAP

def get_column_name(indicator: str) -> str:
    if indicator in INDICATOR_MAP.values():
        return indicator
    return DISPLAY_TO_COLUMN.get(indicator, indicator)

def get_display_name(indicator: str) -> str:
    if indicator in COLUMN_TO_DISPLAY:
        return COLUMN_TO_DISPLAY[indicator]
    return DISPLAY_TO_COLUMN.get(indicator, indicator)

@router.on_event("startup")
async def startup() -> None:
    print("加载经济数据...")
    df = load_economy_data()
    print(f"经济数据加载完成，共 {len(df)} 条记录，{len(get_countries())} 个国家")

@router.get("/countries")
async def api_countries() -> dict[str, Any]:
    return success_response(data={"countries": get_countries()})

@router.get("/indicators")
async def api_indicators() -> dict[str, Any]:
    return success_response(data=[{"key": k, "label": v, "unit": INDICATOR_UNITS.get(k, "")} for k, v in INDICATOR_MAP.items()])

@router.get("/country-indicators")
async def api_country_indicators(country: str = Query(...), 
                                  start_year: int = Query(2000), 
                                  end_year: int = Query(2023)) -> dict[str, Any]:
    country_name = get_country_name_from_iso(country)
    columns = {}
    years = []
    for display_name, column_name in INDICATOR_MAP.items():
        indicator_years, values = get_indicator_data(country_name, column_name)
        filtered_years = []
        filtered_values = []
        for i, year in enumerate(indicator_years):
            if start_year <= year <= end_year:
                filtered_years.append(year)
                filtered_values.append(values[i])
        if len(filtered_years) > 0:
            years = filtered_years
            columns[column_name] = filtered_values
    return success_response(data={"location": country, "years": years, "columns": columns})

@router.get("/trend")
async def api_trend(country: str = Query(...), indicator: str = Query(...)) -> dict[str, Any]:
    column_name = get_column_name(indicator)
    years, values = get_indicator_data(country, column_name)
    return success_response(data={"country": country, "years": years, "values": values,
            "indicator_label": get_display_name(indicator), "unit": INDICATOR_UNITS.get(column_name, "")})

@router.get("/summary")
async def api_summary(country: str = Query(...), indicator: str = Query(...)) -> dict[str, Any]:
    column_name = get_column_name(indicator)
    stats = get_summary_stats(country, column_name)
    return success_response(data={"country": country, "indicator_label": get_display_name(indicator), **stats})

@router.get("/forecast")
async def api_forecast(country: str = Query(...), indicator: str = Query(...),
                       steps: int = Query(5, ge=1, le=20),
                       method: str = Query('auto', pattern='^(simple|weighted|linear|poly|zero|recent|reversion|hybrid|optimized_recent|auto)$'),
                       window: int = Query(5, ge=2, le=20)) -> dict[str, Any]:
    column_name = get_column_name(indicator)
    years, values = get_indicator_data(country, column_name)

    if len(years) < 3:
        return success_response(data={"country": country, "indicator": indicator, "forecast_years": [],
                "forecast_values": [], "error": "数据不足（少于3年有效数据），无法预测"})

    if indicator in RATIO_INDICATORS_DISPLAY or column_name == "GDP_growth_pct":
        future_years, preds = mean_forecast(years, values, steps, window)
        return success_response(data={"country": country, "indicator": indicator, "forecast_years": future_years,
                "forecast_values": preds, "method": "mean", "window": window})

    user_method = method if method != 'auto' else None
    future_years, preds = smart_forecast(years, values, steps, window, user_method)

    return success_response(data={"country": country, "indicator": indicator, "forecast_years": future_years,
            "forecast_values": preds, "method": method if method != 'auto' else 'automatic', "window": window})
