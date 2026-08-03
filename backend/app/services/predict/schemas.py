from pydantic import BaseModel
from typing import List, Dict, Optional, Any

class PredictRequest(BaseModel):
    location: str
    prediction_years: int = 10
    train_start: int = 1990
    train_end: int = 2020
    override_factors: Optional[Dict[str, float]] = None

class FeatureImportance(BaseModel):
    feature: str
    importance: float

class MetricsResponse(BaseModel):
    model_name: str
    mae: float
    rmse: float
    r2: float
    feature_importance: List[FeatureImportance]

class ModelInfo(BaseModel):
    location: str
    model_type: str
    model_name: str
    metrics: MetricsResponse
    last_year: int
    feature_names: List[str]

class PredictResponse(BaseModel):
    location: str
    model_info: ModelInfo
    historical: Dict[str, List[float]]
    forecast: Dict[str, List[float]]

class SHAPContribution(BaseModel):
    feature: str
    contribution: float

class SHAPResponse(BaseModel):
    location: str
    shap_contributions: List[SHAPContribution]
    base_value: float
    prediction: float

class CountryInfo(BaseModel):
    iso_code: str
    country_name: str
    data_years: List[int]