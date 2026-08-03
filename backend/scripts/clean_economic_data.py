import pandas as pd
import os, shutil

# 找到下载的原始 CSV
kaggle_dir = os.path.expanduser(r"~\.cache\kagglehub\datasets\tanishksharma9905\global-economic-indicators-20102025\versions\1")
csv_file = None
for f in os.listdir(kaggle_dir):
    if f.endswith('.csv'):
        csv_file = os.path.join(kaggle_dir, f)
        break
if not csv_file:
    raise FileNotFoundError("未找到 kaggle CSV 文件，请检查下载目录")

raw = pd.read_csv(csv_file)
print("原始列名:", raw.columns.tolist())

rename_map = {
    'country_name': 'Location',
    'year': 'Time',
    'GDP (Current USD)': 'GDP',
    'GDP per Capita (Current USD)': 'GDP_per_capita',
    'GDP Growth (% Annual)': 'GDP_growth',
    'Unemployment Rate (%)': 'Unemployment'
}

raw.rename(columns=rename_map, inplace=True)
required = ['Location', 'Time', 'GDP', 'GDP_per_capita', 'GDP_growth', 'Unemployment']
missing = [c for c in required if c not in raw.columns]
if missing:
    print("缺失列:", missing)
    exit(1)

df = raw[required].copy()
df['Time'] = pd.to_numeric(df['Time'], errors='coerce')
df.dropna(subset=['Time'], inplace=True)
df['Time'] = df['Time'].astype(int)
df.sort_values(['Location', 'Time'], inplace=True)

# 保存到 backend/data/
os.makedirs('backend/data', exist_ok=True)
out_path = 'backend/data/economic.csv'
df.to_csv(out_path, index=False)
print(f"清洗完成，{len(df)} 行已保存至 {out_path}")