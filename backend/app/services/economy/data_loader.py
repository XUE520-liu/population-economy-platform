import logging

import pandas as pd
import pycountry
from app.services.datasets import load_economy_raw

logger = logging.getLogger(__name__)

_economy_df = None
_country_cache = None

def get_country_name(iso_code):
    try:
        country = pycountry.countries.get(alpha_3=iso_code)
        return country.name if country else iso_code
    except Exception as exc:
        # 非法/未知 ISO 码：第三方库可能抛任意异常，降级为原始值
        logger.debug("ISO 码 %s 解析国家名失败: %s", iso_code, exc)
        return iso_code

def load_economy_data():
    global _economy_df
    if _economy_df is not None:
        return _economy_df
    df = load_economy_raw().copy()
    df['country_name'] = df['iso_code'].apply(get_country_name)
    df = df.sort_values(['country_name', 'year'])
    _economy_df = df
    return df

def get_countries():
    global _country_cache
    if _country_cache is not None:
        return _country_cache
    df = load_economy_data()
    countries = sorted(df['country_name'].dropna().unique().tolist())
    _country_cache = countries
    return countries

def get_indicator_data(country_name, indicator_col):
    df = load_economy_data()
    country_df = df[df['country_name'] == country_name].copy()
    if country_df.empty:
        return [], []
    country_df = country_df.sort_values('year')
    # 过滤 NaN
    clean = country_df[['year', indicator_col]].dropna()
    if clean.empty:
        return [], []
    years = clean['year'].astype(int).tolist()
    values = clean[indicator_col].tolist()
    return years, values

def get_summary_stats(country_name, indicator_col):
    df = load_economy_data()
    country_df = df[df['country_name'] == country_name]
    if country_df.empty:
        return {}
    series = country_df[indicator_col].dropna()
    if len(series) == 0:
        return {}
    return {
        'mean': series.mean(),
        'min': series.min(),
        'max': series.max(),
        'std': series.std(),
        'count': len(series),
        'latest': series.iloc[-1],
        'latest_year': int(country_df[country_df[indicator_col].notna()]['year'].iloc[-1]),
    }