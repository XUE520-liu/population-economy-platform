import os
import logging
import numpy as np
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Any

from app.config import MODEL_CACHE_DIR as CACHE_DIR
from app.services.predict.schemas import (
    PredictRequest, PredictResponse, ModelInfo,
    MetricsResponse, SHAPResponse, SHAPContribution, CountryInfo
)
from app.services.predict.model_trainer import train_for_location, load_model
from app.services.predict.shap_analysis import compute_shap
from app.utils.response import success_response

router = APIRouter()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

@router.on_event("startup")
async def startup() -> None:
    os.makedirs(CACHE_DIR, exist_ok=True)
    from app.services.predict.model_trainer import get_df
    df = get_df()
    logger.info(f"人口预测数据加载完成，共 {df['iso_code'].nunique()} 个地点")

@router.get("/countries")
async def list_countries() -> dict[str, Any]:
    from app.services.predict.model_trainer import get_df
    df = get_df()
    countries = (
        df.groupby('iso_code')
          .agg(country_name=('country_name', 'first'),
               data_years=('year', lambda x: sorted(x.unique().tolist())))
          .reset_index()
          .to_dict('records')
    )
    return success_response(data=[CountryInfo(**c) for c in countries])

@router.post("/train")
async def train_model(location: str, train_start: int = 1960, train_end: int = 2020) -> dict[str, Any]:
    entry = train_for_location(location, start=train_start, end=train_end)
    if entry is None:
        raise HTTPException(status_code=400, detail=f"{location} 训练失败，样本不足或特征缺失")
    return success_response(data={"status": "ok", "location": location,
            "model": entry['metrics']['model_name'],
            "r2": entry['metrics']['r2']})

@router.post("/predict")
async def predict_population(req: PredictRequest) -> dict[str, Any]:
    entry = load_model(req.location)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"未找到 {req.location} 的模型")

    feat_names = entry['feature_names']
    scaler = entry['scaler']
    model = entry['model']

    from app.services.predict.model_trainer import get_df
    df = get_df()
    hist = df[(df['iso_code'] == req.location) &
              (df['year'] >= req.train_start) &
              (df['year'] <= req.train_end)].sort_values('year')

    last_rows = df[(df['iso_code'] == req.location) &
                   (df['year'].isin([entry['last_year'], entry['last_year']-1,
                                     entry['last_year']-2, entry['last_year']-4]))].sort_values('year')
    if len(last_rows) < 2:
        raise HTTPException(status_code=500, detail="历史数据不足，无法构造预测起点")

    year_min = entry['year_min']
    year_max = entry['year_max']
    future_years = list(range(entry['last_year'] + 1,
                               entry['last_year'] + 1 + req.prediction_years))
    predictions = []

    last_row = last_rows.iloc[-1]
    exog_vars = ['birth_rate', 'death_rate', 'GDP_per_capita_current_USD']
    exog_vals = {v: last_row[v] for v in exog_vars if v in last_row}
    birth = exog_vals.get('birth_rate', 0)
    death = exog_vals.get('death_rate', 0)
    gdp = exog_vals.get('GDP_per_capita_current_USD', 0)

    pop_history = list(hist['population'].values)

    for step, fy in enumerate(future_years):
        feat = {}
        feat['year'] = fy
        feat['year_norm'] = (fy - year_min) / (year_max - year_min)

        prev_pop = pop_history[-1] if step == 0 else predictions[-1]
        feat['pop_lag1'] = prev_pop

        if 'pop_lag2' in feat_names:
            if step >= 1 and len(predictions) >= 2:
                feat['pop_lag2'] = predictions[-2]
            elif len(pop_history) >= 2:
                feat['pop_lag2'] = pop_history[-2]
            else:
                feat['pop_lag2'] = prev_pop

        if 'pop_lag5' in feat_names:
            if len(predictions) >= 5:
                feat['pop_lag5'] = predictions[-5]
            else:
                idx = -5 + step
                if len(pop_history) >= abs(idx):
                    feat['pop_lag5'] = pop_history[idx]
                else:
                    feat['pop_lag5'] = prev_pop

        if 'pop_roll3' in feat_names:
            recent = [pop_history[-2], pop_history[-1]] if len(pop_history) >= 2 else [prev_pop]
            if step >= 1:
                recent.append(predictions[-1])
            feat['pop_roll3'] = np.mean(recent[-3:])

        if 'pop_roll5' in feat_names:
            recent5 = pop_history[-4:] + predictions[-4:]
            feat['pop_roll5'] = np.mean(recent5[-5:]) if len(recent5) >= 5 else prev_pop

        feat['log_pop'] = np.log(prev_pop) if prev_pop > 0 else 0

        for v in exog_vars:
            feat[v] = exog_vals.get(v, 0)
            if f'{v}_diff' in feat_names:
                feat[f'{v}_diff'] = 0.0

        if 'birth_x_pop_lag1' in feat_names:
            feat['birth_x_pop_lag1'] = birth * prev_pop
        if 'death_x_pop_lag1' in feat_names:
            feat['death_x_pop_lag1'] = death * prev_pop

        feat_array = np.array([feat.get(col, 0.0) for col in feat_names]).reshape(1, -1)
        feat_scaled = scaler.transform(feat_array)
        pred = model.predict(feat_scaled)[0]
        predictions.append(float(pred))

    from app.services.predict.schemas import FeatureImportance
    raw_importance = entry['metrics']['feature_importance']
    feature_importance = []
    for item in raw_importance:
        if isinstance(item, dict):
            feature_importance.append(FeatureImportance(feature=str(item.get('feature', '')), importance=float(item.get('importance', 0))))
        elif hasattr(item, 'feature') and hasattr(item, 'importance'):
            feature_importance.append(FeatureImportance(feature=str(item.feature), importance=float(item.importance)))
        else:
            feature_importance.append(FeatureImportance(feature=str(item[0]), importance=float(item[1])))

    metrics = MetricsResponse(
        model_name=entry['metrics']['model_name'],
        mae=entry['metrics']['mae'],
        rmse=entry['metrics']['rmse'],
        r2=entry['metrics']['r2'],
        feature_importance=feature_importance
    )

    model_info = ModelInfo(
        location=req.location,
        model_type=entry['model_type'],
        model_name=entry['metrics']['model_name'],
        metrics=metrics,
        last_year=entry['last_year'],
        feature_names=entry['feature_names']
    )

    return success_response(data=PredictResponse(
        location=req.location,
        model_info=model_info,
        historical={'years': hist['year'].tolist(), 'population': hist['population'].tolist()},
        forecast={'years': future_years, 'population': predictions}
    ))

@router.get("/shap")
async def get_shap(location: str) -> dict[str, Any]:
    entry = load_model(location)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"未找到 {location} 的模型")
    contributions, base_value = compute_shap(entry)
    if contributions is None:
        raise HTTPException(status_code=400, detail=f"{location} 的模型不支持 SHAP")

    last_feat = np.array(entry['last_features'])
    scaler = entry['scaler']
    feat_s = scaler.transform(last_feat.reshape(1, -1))
    prediction = float(entry['model'].predict(feat_s)[0])

    return success_response(data=SHAPResponse(
        location=location,
        shap_contributions=[SHAPContribution(feature=f, contribution=round(float(c), 6)) for f, c in contributions],
        base_value=round(base_value, 2),
        prediction=round(prediction, 2)
    ))