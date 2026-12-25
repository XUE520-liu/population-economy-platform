from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel
import pandas as pd
from scipy.signal import find_peaks
from typing import Any, List, Optional
import numpy as np

from app.config import POPULATION_SCALE
from app.services.datasets import load_population_raw
from app.utils.response import success_response

router = APIRouter()

AGGREGATE_REGIONS = {
    'World', 'Africa', 'Asia', 'Europe',
    'Latin America and the Caribbean', 'Northern America', 'Oceania'
}

DEFAULT_INDICATOR_COLS = [
    'TPopulation1July', 'TPopulationMale1July', 'TPopulationFemale1July',
    'PopDensity', 'PopSexRatio', 'MedianAgePop',
    'Births', 'Deaths', 'CBR', 'CDR', 'TFR',
    'LEx', 'LExMale', 'LExFemale',
    'IMR', 'Q5', 'NetMigrations'
]

_raw_df = load_population_raw()
df = _raw_df[_raw_df['Variant'] == 'Medium'].copy()
df['Time'] = pd.to_numeric(df['Time'], errors='coerce')
df['TPopulation1July'] = pd.to_numeric(df['TPopulation1July'], errors='coerce') * POPULATION_SCALE
for col in DEFAULT_INDICATOR_COLS:
    if col in df.columns:
        df[col] = pd.to_numeric(df[col], errors='coerce')
        if col in ['TPopulationMale1July', 'TPopulationFemale1July', 'Births', 'Deaths', 'NetMigrations']:
            df[col] = df[col] * POPULATION_SCALE

BASE_YEAR = 2000
TARGET_YEAR = 2026

df_target = df[df['Time'] == TARGET_YEAR][['Location', 'TPopulation1July']].dropna()
df_base = df[df['Time'] == BASE_YEAR][['Location', 'TPopulation1July']].dropna()
merged = df_base.merge(df_target, on='Location', suffixes=('_base', '_target'))
merged = merged[~merged['Location'].isin(AGGREGATE_REGIONS)]

country_stats = {}
for _, row in merged.iterrows():
    loc = row['Location']
    pop_base = row['TPopulation1July_base']
    pop_target = row['TPopulation1July_target']
    if pop_base == 0:
        continue
    growth_rate = ((pop_target - pop_base) / pop_base) * 100
    country_stats[loc] = {
        'latest_population': int(pop_target),
        'growth_rate_percent': round(growth_rate, 2)
    }

class PopResponse(BaseModel):
    time: List[int]
    population: List[int]
    peaks: List[int]
    troughs: List[int]
    unit: str = "人"

class CountryRanking(BaseModel):
    location: str
    latest_population: int
    growth_rate_percent: float

class RankingResponse(BaseModel):
    ranking: List[CountryRanking]

class AttributeSeriesResponse(BaseModel):
    location: str
    attribute: str
    time: List[int]
    values: List[float]
    peaks: List[int]
    troughs: List[int]
    unit: str = "单位"

def clean_and_filter(
    df_loc: pd.DataFrame,
    start_year: Optional[int],
    end_year: Optional[int],
    method: str,
) -> pd.DataFrame:
    df_loc = df_loc.copy()
    df_loc['Time'] = pd.to_numeric(df_loc['Time'], errors='coerce')
    df_loc['TPopulation1July'] = pd.to_numeric(df_loc['TPopulation1July'], errors='coerce')
    df_loc = df_loc.sort_values('Time')
    if df_loc['Time'].duplicated().any():
        df_loc = df_loc.groupby('Time', as_index=False)['TPopulation1July'].mean()
    if start_year is not None:
        df_loc = df_loc[df_loc['Time'] >= start_year]
    if end_year is not None:
        df_loc = df_loc[df_loc['Time'] <= end_year]
    if method in ("none", "drop"):
        df_loc = df_loc.dropna(subset=['Time', 'TPopulation1July'])
    elif method == "interpolate":
        df_loc['TPopulation1July'] = df_loc['TPopulation1July'].interpolate(method='linear', limit_direction='both')
        df_loc = df_loc.dropna(subset=['Time', 'TPopulation1July'])
    else:
        raise HTTPException(status_code=400, detail=f"不支持的缺失值处理方式: {method}")
    return df_loc

def clean_and_filter_column(
    df_loc: pd.DataFrame,
    value_col: str,
    start_year: Optional[int],
    end_year: Optional[int],
    method: str,
) -> pd.DataFrame:
    df_loc = df_loc.copy()
    df_loc['Time'] = pd.to_numeric(df_loc['Time'], errors='coerce')
    df_loc[value_col] = pd.to_numeric(df_loc[value_col], errors='coerce')
    df_loc = df_loc.sort_values('Time')
    if df_loc['Time'].duplicated().any():
        df_loc = df_loc.groupby('Time', as_index=False)[value_col].mean()
    if start_year is not None:
        df_loc = df_loc[df_loc['Time'] >= start_year]
    if end_year is not None:
        df_loc = df_loc[df_loc['Time'] <= end_year]
    if method in ("none", "drop"):
        df_loc = df_loc.dropna(subset=['Time', value_col])
    elif method == "interpolate":
        df_loc[value_col] = df_loc[value_col].interpolate(method='linear', limit_direction='both')
        df_loc = df_loc.dropna(subset=['Time', value_col])
    else:
        raise HTTPException(status_code=400, detail=f"不支持的缺失值处理方式: {method}")
    return df_loc

@router.get("/population", response_model=PopResponse)
def get_population(location: str = Query("World"), start_year: Optional[int] = Query(None),
                   end_year: Optional[int] = Query(None), method: str = Query("none")) -> PopResponse:
    df_loc = df[df['Location'] == location].copy()
    if df_loc.empty:
        raise HTTPException(status_code=404, detail=f"未找到地区: {location}")
    df_loc = clean_and_filter(df_loc, start_year, end_year, method)
    if df_loc.empty:
        raise HTTPException(status_code=404, detail=f"地区 {location} 在给定条件下无数据")
    years = df_loc['Time'].astype(int).tolist()
    pop = df_loc['TPopulation1July'].astype(int).to_numpy()
    peak_inds, _ = find_peaks(pop)
    trough_inds, _ = find_peaks(-pop)
    return PopResponse(time=years, population=pop.tolist(),
                       peaks=[years[i] for i in peak_inds],
                       troughs=[years[i] for i in trough_inds])

@router.get("/locations")
def get_locations() -> dict[str, Any]:
    locations = df['Location'].dropna().unique().tolist()
    return success_response(data={"locations": sorted(locations)})

@router.get("/ranking", response_model=RankingResponse)
def get_ranking() -> RankingResponse:
    ranking = [
        CountryRanking(location=loc, latest_population=info['latest_population'],
                       growth_rate_percent=info['growth_rate_percent'])
        for loc, info in country_stats.items()
    ]
    ranking.sort(key=lambda x: x.latest_population, reverse=True)
    return RankingResponse(ranking=ranking)

@router.get("/attribute-series", response_model=AttributeSeriesResponse)
def get_attribute_series(location: str = Query(...), attribute: str = Query(...),
                         start_year: Optional[int] = Query(None), end_year: Optional[int] = Query(None),
                         method: str = Query("none")) -> AttributeSeriesResponse:
    if attribute not in df.columns:
        raise HTTPException(status_code=400, detail=f"指标 '{attribute}' 不存在")
    df_loc = df[df['Location'] == location].copy()
    if df_loc.empty:
        raise HTTPException(status_code=404, detail=f"未找到地区: {location}")
    df_loc = clean_and_filter_column(df_loc, attribute, start_year, end_year, method)
    if df_loc.empty:
        raise HTTPException(status_code=404, detail=f"地区 {location} 在给定条件下无 {attribute} 数据")
    years = df_loc['Time'].astype(int).tolist()
    values = df_loc[attribute].tolist()
    clean_years, clean_values = zip(*[(y, v) for y, v in zip(years, values) if not pd.isna(v)])
    clean_years, clean_values = list(clean_years), list(clean_values)
    if len(clean_years) < 2:
        raise HTTPException(status_code=404, detail="数据点不足")
    peak_inds, _ = find_peaks(clean_values)
    trough_inds, _ = find_peaks([-v for v in clean_values])
    unit_map = {
        'TPopulation1July': '人', 'TPopulationMale1July': '人', 'TPopulationFemale1July': '人',
        'PopDensity': '人/平方公里', 'PopSexRatio': '男/100女', 'MedianAgePop': '岁',
        'Births': '人', 'Deaths': '人', 'CBR': '每千人', 'CDR': '每千人',
        'TFR': '每位妇女生育数', 'LEx': '岁', 'LExMale': '岁', 'LExFemale': '岁',
        'IMR': '每千活产死亡数', 'Q5': '每千活产死亡数', 'NetMigrations': '人'
    }
    return AttributeSeriesResponse(
        location=location, attribute=attribute, time=clean_years, values=clean_values,
        peaks=[clean_years[i] for i in peak_inds], troughs=[clean_years[i] for i in trough_inds],
        unit=unit_map.get(attribute, '单位')
    )

@router.get("/indicators")
def get_indicators(location: str = Query(...), start_year: Optional[int] = Query(None),
                   end_year: Optional[int] = Query(None), columns: Optional[str] = Query(None)) -> dict[str, Any]:
    df_loc = df[df['Location'] == location].copy()
    if df_loc.empty:
        raise HTTPException(status_code=404, detail=f"未找到地区: {location}")
    if columns:
        req_cols = [c.strip() for c in columns.split(',') if c.strip() in df.columns]
        if not req_cols:
            raise HTTPException(status_code=400, detail="请求的列名均不存在")
    else:
        req_cols = [c for c in DEFAULT_INDICATOR_COLS if c in df.columns]
    df_loc['Time'] = pd.to_numeric(df_loc['Time'], errors='coerce')
    df_loc = df_loc[['Time'] + req_cols]
    if start_year is not None:
        df_loc = df_loc[df_loc['Time'] >= start_year]
    if end_year is not None:
        df_loc = df_loc[df_loc['Time'] <= end_year]
    df_loc = df_loc.sort_values('Time').drop_duplicates(subset=['Time'])
    df_loc = df_loc.dropna(subset=['Time']).reset_index(drop=True)
    return success_response(data={
        "location": location,
        "time": df_loc['Time'].astype(int).tolist(),
        "columns": {col: df_loc[col].tolist() for col in req_cols}
    })

@router.get("/globe-data")
def get_globe_data() -> dict[str, Any]:
    globe_countries = [
        {"name": "China", "display_name": "中国", "iso": "CHN", "lat": 35.8617, "lon": 104.1954, "color": "#e74c3c"},
        {"name": "India", "display_name": "印度", "iso": "IND", "lat": 20.5937, "lon": 78.9629, "color": "#3498db"},
        {"name": "United States of America", "display_name": "美国", "iso": "USA", "lat": 37.0902, "lon": -95.7129, "color": "#2ecc71"},
        {"name": "Indonesia", "display_name": "印尼", "iso": "IDN", "lat": -0.7893, "lon": 113.9213, "color": "#f39c12"},
        {"name": "Pakistan", "display_name": "巴基斯坦", "iso": "PAK", "lat": 30.3753, "lon": 69.3451, "color": "#9b59b6"},
        {"name": "Nigeria", "display_name": "尼日利亚", "iso": "NGA", "lat": 9.0820, "lon": 8.6753, "color": "#1abc9c"},
        {"name": "Brazil", "display_name": "巴西", "iso": "BRA", "lat": -14.2350, "lon": -51.9253, "color": "#e91e63"}
    ]
    result = []
    for gc in globe_countries:
        df_loc = df[df['Location'] == gc['name']]
        if df_loc.empty:
            df_loc = df[df['Location'].str.contains(gc['name'], na=False, case=False)]
        population = 0
        if not df_loc.empty:
            pop_2026 = df_loc[df_loc['Time'] == 2026]['TPopulation1July'].values
            population = int(pop_2026[0]) if len(pop_2026) > 0 else 0
        result.append({
            "name": gc['display_name'],
            "iso": gc['iso'],
            "lat": gc['lat'],
            "lon": gc['lon'],
            "population_2026": population,
            "population_billion": round(population / 1e8, 2),
            "color": gc['color']
        })
    return success_response(data={"countries": result})