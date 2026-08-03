# prepare_data.py (多国版)
import pandas as pd
import json

# 配置参数
ECONOMIC_SERIES = "NY.GDP.MKTP.CD"   # GDP
POP_VARIANT = "Medium"
POP_COLUMN = "TPopulation1July"

# 读取数据
df_eco = pd.read_csv(r"..\data\economic.csv")
df_pop = pd.read_csv(r"..\data\population_medium.csv", low_memory=False)

# 筛选指定经济指标
df_eco = df_eco[df_eco["series"] == ECONOMIC_SERIES]
# 宽转长
id_vars = ["iso_code", "series"]
year_cols = [c for c in df_eco.columns if c.startswith("YR")]
df_eco_long = df_eco.melt(id_vars=id_vars, value_vars=year_cols,
                          var_name="Year", value_name="GDP")
df_eco_long["Year"] = df_eco_long["Year"].str.replace("YR", "").astype(int)

# 筛选人口中方案
df_pop = df_pop[df_pop["Variant"] == POP_VARIANT][["ISO3_code", "Time", POP_COLUMN]]
df_pop.rename(columns={"ISO3_code": "iso_code", "Time": "Year", POP_COLUMN: "Population"}, inplace=True)

# 按国家代码和年份合并
merged = pd.merge(df_eco_long, df_pop, on=["iso_code", "Year"], how="inner")
merged.dropna(subset=["GDP", "Population"], inplace=True)

# 输出为前端友好结构
result = {}
for country, group in merged.groupby("iso_code"):
    result[country] = group[["Year", "GDP", "Population"]].to_dict(orient="records")

with open("data.json", "w", encoding="utf-8") as f:
    json.dump(result, f, ensure_ascii=False)

print(f"已生成 {len(result)} 个国家的数据，保存至 data.json")