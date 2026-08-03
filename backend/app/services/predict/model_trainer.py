import os
import logging
import joblib
import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.linear_model import LassoCV
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import r2_score, mean_absolute_error, mean_squared_error
from .config import CACHE_DIR, ALL_FEATURES, POP_FEATURES, ECON_FEATURES, TARGET_COL
from .schemas import FeatureImportance

logger = logging.getLogger(__name__)
model_cache = {}

def _load_data():
    from .data_loader import load_population_data, load_economy_data, merge_data
    from .feature_engineering import build_features
    pop = load_population_data()
    econ = load_economy_data()
    merged = merge_data(pop, econ)
    return build_features(merged)

_df_all = None

def get_df():
    global _df_all
    if _df_all is None:
        _df_all = _load_data()
    return _df_all

def train_for_location(location: str, target=TARGET_COL, start=1960, end=2020):
    df = get_df()
    loc_df = df[(df['iso_code'] == location) &
                (df['year'] >= start) &
                (df['year'] <= end)].copy()

    logger.info(f"🔍 {location} 原始筛选行数: {len(loc_df)}")

    if len(loc_df) < 3:
        logger.warning(f"{location} 有效样本不足 ({len(loc_df)})，至少需要 3 条")
        return None

    # 筛选可用特征（缺失率 < 50% 的列）
    candidate_feats = [f for f in ALL_FEATURES if f in loc_df.columns]
    if 'year' not in candidate_feats and 'year' in loc_df.columns:
        candidate_feats.append('year')

    valid_feats = []
    for f in candidate_feats:
        if f == 'year' or loc_df[f].notna().mean() >= 0.5:
            valid_feats.append(f)

    core_feats = ['pop_lag1', 'pop_lag2', 'log_pop', 'year_norm', 'year']
    for cf in core_feats:
        if cf in loc_df.columns and cf not in valid_feats:
            valid_feats.append(cf)

    if not valid_feats:
        logger.warning(f"{location} 无可用特征列")
        return None

    # 剔除目标变量缺失的行
    loc_df = loc_df.dropna(subset=[target] + valid_feats).sort_values('year')
    logger.info(f"🔍 {location} 删除缺失值后行数: {len(loc_df)}")

    if len(loc_df) < 3:
        logger.warning(f"{location} 最终样本不足 ({len(loc_df)})")
        return None

    X = loc_df[valid_feats].values
    y = loc_df[target].values
    years = loc_df['year'].astype(int).tolist()

    # 确保验证集至少有 2 条，否则无法计算 R²
    n = len(X)
    split = min(int(n * 0.8), n - 2)   # 训练集最多占 80%，但验证集至少 2 条
    if split < 1 or (n - split) < 2:
        logger.warning(f"{location} 样本不足以切分 (总样本 {n})")
        return None

    X_tr, X_val = X[:split], X[split:]
    y_tr, y_val = y[:split], y[split:]
    logger.info(f"🔍 {location} 训练集: {len(X_tr)} 条, 验证集: {len(X_val)} 条")

    scaler = StandardScaler()
    X_tr_s = scaler.fit_transform(X_tr)
    X_val_s = scaler.transform(X_val)

    best_model = None
    best_score = -np.inf
    best_info = None

    # ---------- XGBoost ----------
    try:
        xgb_model = xgb.XGBRegressor(
            n_estimators=200, max_depth=5, learning_rate=0.05,
            subsample=0.8, colsample_bytree=0.8, random_state=42
        )
        xgb_model.fit(X_tr_s, y_tr)
        y_pred = xgb_model.predict(X_val_s)
        r2 = r2_score(y_val, y_pred)
        logger.info(f"  ✅ XGBoost R² = {r2:.4f}")
        if r2 > best_score:
            best_score = r2
            best_model = ('xgboost', xgb_model)
            best_info = {
                'model_name': 'XGBoost',
                'mae': float(mean_absolute_error(y_val, y_pred)),
                'rmse': float(np.sqrt(mean_squared_error(y_val, y_pred))),
                'r2': float(r2),
                 'feature_importance': [
                    FeatureImportance(feature=f, importance=round(float(imp), 4))
                    for f, imp in zip(valid_feats, xgb_model.feature_importances_)
                ]
            }
    except Exception as e:
        logger.warning(f"  ❌ XGBoost 训练失败: {e}")

    # # ---------- LassoCV ----------
    # try:
    #     lasso = LassoCV(cv=3, random_state=42, max_iter=5000)
    #     lasso.fit(X_tr_s, y_tr)
    #     y_pred_l = lasso.predict(X_val_s)
    #     r2_l = r2_score(y_val, y_pred_l)
    #     logger.info(f"  ✅ LassoCV R² = {r2_l:.4f}")
    #     if r2_l > best_score:
    #         best_score = r2_l
    #         best_model = ('lasso', lasso)
    #         coef = np.abs(lasso.coef_)
    #         best_info = {
    #             'model_name': 'LassoCV',
    #             'mae': float(mean_absolute_error(y_val, y_pred_l)),
    #             'rmse': float(np.sqrt(mean_squared_error(y_val, y_pred_l))),
    #             'r2': float(r2_l),
    #             'feature_importance': [
    #                 FeatureImportance(feature=f, importance=round(float(c), 4))
    #                 for f, c in zip(valid_feats, coef) if c > 1e-6
    #             ]
    #         }
    # except Exception as e:
    #     logger.warning(f"  ❌ LassoCV 训练失败: {e}")

    if best_model is None:
        logger.warning(f"{location} 没有成功训练的模型")
        return None

    year_min = loc_df['year'].min()
    year_max = loc_df['year'].max()

    cache_entry = {
        'model_type': best_model[0],
        'model': best_model[1],
        'scaler': scaler,
        'feature_names': valid_feats,
        'last_year': years[-1],
        'last_features': X[-1].tolist(),
        'metrics': best_info,
        'year_min': year_min,
        'year_max': year_max
    }
    model_cache[location] = cache_entry

    os.makedirs(CACHE_DIR, exist_ok=True)
    joblib.dump(cache_entry, os.path.join(CACHE_DIR, f"{location}.pkl"))
    logger.info(f"🏆 {location} 模型已缓存，最佳: {best_info['model_name']} R²={best_info['r2']:.4f}")
    return cache_entry

def load_model(location: str):
    if location in model_cache:
        return model_cache[location]
    cache_path = os.path.join(CACHE_DIR, f"{location}.pkl")
    if os.path.exists(cache_path):
        entry = joblib.load(cache_path)
        model_cache[location] = entry
        return entry
    return train_for_location(location)