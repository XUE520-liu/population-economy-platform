import pandas as pd
import pycountry
from .config import ECONOMY_FILE, POPULATION_SCALE
from app.services.datasets import load_population_raw

def _get_iso3(name):
    try:
        return pycountry.countries.lookup(name).alpha_3
    except LookupError:
        return None

def load_population_data():
    """加载 WPP 2024 人口数据"""
    df = load_population_raw().copy()
    df = df.rename(columns={
        'Location': 'country_name',
        'Time': 'year',
        'TPopulation1July': 'population',
        'CBR': 'birth_rate',
        'CDR': 'death_rate',
        'LEx': 'life_expectancy',
        'LExMale': 'life_expectancy_male',
        'LExFemale': 'life_expectancy_female',
    })
    # 源 CSV 人口单位为千人，统一乘以 POPULATION_SCALE 转为“人”，
    # 与 routers/population.py、routers/three_d.py 等保持一致。
    df['population'] = df['population'] * POPULATION_SCALE
    df['iso_code'] = df['country_name'].apply(_get_iso3)
    df = df.dropna(subset=['iso_code'])

    keep_cols = ['iso_code', 'country_name', 'year', 'population',
                 'birth_rate', 'death_rate', 'life_expectancy',
                 'life_expectancy_male', 'life_expectancy_female']
    keep_cols = [c for c in keep_cols if c in df.columns]
    return df[keep_cols]

def load_economy_data():
    """加载宽格式经济数据，转为长表"""
    df = pd.read_csv(ECONOMY_FILE)

    # 宽表必须包含 iso_code 和 series 列
    if 'iso_code' not in df.columns or 'series' not in df.columns:
        raise KeyError("经济数据缺少 iso_code 或 series 列")

    # 指标代码映射（来自 wbapi 下载的 series 列）
    indicator_map = {
        'NY.GDP.MKTP.CD': 'GDP_current_USD',
        'NY.GDP.PCAP.CD': 'GDP_per_capita_current_USD',
        'NY.GDP.MKTP.KD.ZG': 'GDP_growth_pct',
    }

    # 只保留我们需要的指标
    df = df[df['series'].isin(indicator_map.keys())]

    # 宽表 → 长表：将 YR1960~YR2023 列转为行
    year_cols = [c for c in df.columns if c.startswith('YR')]
    id_vars = ['iso_code', 'series']
    df_long = pd.melt(df, id_vars=id_vars, value_vars=year_cols,
                      var_name='year_raw', value_name='value')

    # 提取年份数字，如 'YR1960' -> 1960
    df_long['year'] = df_long['year_raw'].str.extract(r'(\d{4})').astype(int)

    # 将 series 代码转为友好名称
    df_long['indicator'] = df_long['series'].map(indicator_map)

    # 透视：每一行是一个国家-年份，列是各个经济指标
    df_pivot = df_long.pivot_table(index=['iso_code', 'year'],
                                   columns='indicator', values='value',
                                   aggfunc='first').reset_index()

    # 确保至少有一个经济列（若某些指标缺失则不报错）
    return df_pivot

def merge_data(pop_df, econ_df):
    """内连接，仅保留共有年份"""
    merged = pop_df.merge(econ_df, on=['iso_code', 'year'], how='inner')
    merged.sort_values(['iso_code', 'year'], inplace=True)
    return merged