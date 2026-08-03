import pandas as pd
import numpy as np

def build_features(df):
    df = df.copy()
    df['year'] = df['year'].astype(float)
    
    year_min = df['year'].min()
    year_max = df['year'].max()
    year_range = year_max - year_min
    if year_range == 0:
        year_range = 1
    
    df['year_norm'] = (df['year'] - year_min) / year_range
    
    df['pop_lag1'] = df.groupby('iso_code')['population'].shift(1)
    df['pop_lag2'] = df.groupby('iso_code')['population'].shift(2)
    df['pop_lag5'] = df.groupby('iso_code')['population'].shift(5)
    
    df['pop_diff1'] = df.groupby('iso_code')['population'].diff(1)
    df['pop_diff2'] = df.groupby('iso_code')['population'].diff(2)
    
    df['pop_roll3'] = df.groupby('iso_code')['population'].rolling(3, min_periods=1).mean().reset_index(0, drop=True)
    df['pop_roll5'] = df.groupby('iso_code')['population'].rolling(5, min_periods=1).mean().reset_index(0, drop=True)
    
    df['log_pop'] = np.log(df['population'])
    
    if 'birth_rate' in df.columns:
        df['birth_rate_lag1'] = df.groupby('iso_code')['birth_rate'].shift(1)
        df['birth_rate_diff'] = df.groupby('iso_code')['birth_rate'].diff(1)
        df['birth_x_pop_lag1'] = df['birth_rate'] * df['pop_lag1']
    
    if 'death_rate' in df.columns:
        df['death_rate_lag1'] = df.groupby('iso_code')['death_rate'].shift(1)
        df['death_rate_diff'] = df.groupby('iso_code')['death_rate'].diff(1)
        df['death_x_pop_lag1'] = df['death_rate'] * df['pop_lag1']
    
    if 'GDP_per_capita_current_USD' in df.columns:
        df['GDP_lag1'] = df.groupby('iso_code')['GDP_per_capita_current_USD'].shift(1)
        df['GDP_diff'] = df.groupby('iso_code')['GDP_per_capita_current_USD'].diff(1)
    
    df = df.dropna()
    return df