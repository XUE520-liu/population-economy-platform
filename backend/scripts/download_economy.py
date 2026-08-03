import wbgapi as wb
import pandas as pd
import os

os.makedirs('data', exist_ok=True)

indicator_codes = ['NY.GDP.MKTP.CD', 'NY.GDP.PCAP.CD', 'NY.GDP.MKTP.KD.ZG']
indicator_names = {
    'NY.GDP.MKTP.CD': 'GDP_current_USD',
    'NY.GDP.PCAP.CD': 'GDP_per_capita_current_USD',
    'NY.GDP.MKTP.KD.ZG': 'GDP_growth_pct',
}

print("📥 正在从世界银行下载经济数据 (1960-2023)...")

# 下载宽格式数据
df_wide = wb.data.DataFrame(
    indicator_codes,
    economy='all',
    time=range(1960, 2024),
    db=2,
    skipBlanks=False
).reset_index()

# 转换为长格式
df_long = df_wide.melt(
    id_vars=['economy', 'series'],
    var_name='year_code',
    value_name='value'
)
df_long['year'] = df_long['year_code'].str.replace('YR', '').astype(int)
df_long.drop(columns=['year_code'], inplace=True)

df_long['indicator'] = df_long['series'].map(indicator_names)
df_long = df_long.dropna(subset=['indicator'])

df_pivot = df_long.pivot_table(
    index=['economy', 'year'],
    columns='indicator',
    values='value',
    aggfunc='first'
).reset_index()
df_pivot.columns.name = None
df_pivot = df_pivot.sort_values(['economy', 'year'])

df_pivot.to_csv('data/economy.csv', index=False)

print(f"✅ 数据已保存至 data/economy.csv，共 {len(df_pivot)} 条记录")
print(f"   列名: {df_pivot.columns.tolist()}")
print(f"   国家数: {df_pivot['economy'].nunique()}")
print(f"   年份范围: {df_pivot['year'].min()} - {df_pivot['year'].max()}")