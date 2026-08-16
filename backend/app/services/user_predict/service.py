"""用户自定义多因素人口预测核心服务。

设计要点
--------
1. **规律发现**：以 6 项人口指标（CBR/CDR/TFR/LEx/IMR/NetMigrations）+ 年份归一化
   作为特征，人口目标（总人口/男/女/密度）作为标签，训练多种回归模型，并用
   排列重要性 (permutation importance) 量化每个指标对人口变化的影响。
2. **多模型内置**：线性 / Ridge / Lasso / 二次多项式 / 随机森林 / 梯度提升，
   供前端自主挑选，并返回各自的 R²/MAE/RMSE 与拟合曲线。
3. **自定义指标**：支持对未来年份的任一指标覆盖（绝对值数组），实时对比
   基线预测与调整后预测。
4. **敏感度分析**：对单一指标在 ±50% 区间扫描，输出响应曲线。
"""

import os
import logging
from typing import Dict, List, Optional, Tuple, Union

import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression, Ridge, LassoCV
from sklearn.preprocessing import StandardScaler, PolynomialFeatures
from sklearn.ensemble import RandomForestRegressor, GradientBoostingRegressor
from sklearn.pipeline import Pipeline
from sklearn.metrics import r2_score, mean_absolute_error, mean_squared_error
from sklearn.inspection import permutation_importance

from app.config import POPULATION_FILE, POPULATION_SCALE

logger = logging.getLogger(__name__)

# 参与训练的 6 项人口指标（顺序固定，前端依赖）
INDICATOR_FEATURES: List[str] = ["CBR", "CDR", "TFR", "LEx", "IMR", "NetMigrations"]

# 可选预测目标 (key -> 中文标签)
TARGETS: Dict[str, str] = {
    "TPopulation1July": "总人口 (人)",
    "TPopulationMale1July": "男性人口 (人)",
    "TPopulationFemale1July": "女性人口 (人)",
    "PopDensity": "人口密度 (人/平方公里)",
}

# 源 CSV 中以“千人”为单位的列，需统一乘以 POPULATION_SCALE 转为“人”
_SCALED_COLS = [
    "TPopulation1July", "TPopulationMale1July", "TPopulationFemale1July",
    "Births", "Deaths", "NetMigrations",
]

_VALID_EXTRAP = {"last", "linear", "average5"}

# --------------------------------------------------------------------------- #
# 数据加载（模块级，仅载入一次；Medium 变体，与 routers/population.py 一致）
# --------------------------------------------------------------------------- #
if not os.path.exists(POPULATION_FILE):
    raise FileNotFoundError(f"数据文件不存在：{POPULATION_FILE}")

_df = pd.read_csv(POPULATION_FILE, encoding="utf-8", low_memory=False)
_df = _df[_df["Variant"] == "Medium"].copy()
_df["Time"] = pd.to_numeric(_df["Time"], errors="coerce")
_needed_cols = INDICATOR_FEATURES + list(TARGETS.keys())
for col in _needed_cols:
    if col in _df.columns:
        _df[col] = pd.to_numeric(_df[col], errors="coerce")
        if col in _SCALED_COLS:
            _df[col] = _df[col] * POPULATION_SCALE
_df = _df.dropna(subset=["Time"]).sort_values(["Location", "Time"]).reset_index(drop=True)


def get_locations() -> List[str]:
    """返回所有可选地区（按字母序）。"""
    return sorted(_df["Location"].dropna().unique().tolist())


def get_indicators(
    location: str,
    start_year: Optional[int] = None,
    end_year: Optional[int] = None,
    columns: Optional[List[str]] = None,
) -> dict:
    """取某地区的指标时间序列（已按 POPULATION_SCALE 缩放）。"""
    df_loc = _df[_df["Location"] == location].copy()
    if df_loc.empty:
        raise ValueError(f"未找到地区: {location}")
    req_cols = columns if columns else (INDICATOR_FEATURES + list(TARGETS.keys()))
    req_cols = [c for c in req_cols if c in _df.columns]
    df_loc = df_loc[["Time"] + req_cols].sort_values("Time").drop_duplicates(subset=["Time"])
    if start_year is not None:
        df_loc = df_loc[df_loc["Time"] >= start_year]
    if end_year is not None:
        df_loc = df_loc[df_loc["Time"] <= end_year]
    df_loc = df_loc.dropna(subset=["Time"]).reset_index(drop=True)
    return {
        "location": location,
        "time": df_loc["Time"].astype(int).tolist(),
        "columns": {col: df_loc[col].tolist() for col in req_cols},
    }


# --------------------------------------------------------------------------- #
# 模型训练
# --------------------------------------------------------------------------- #
def _build_pipelines() -> Dict[str, object]:
    """构造 6 种内置模型 Pipeline（前 4 个含 StandardScaler）。"""
    return {
        "linear": Pipeline([
            ("scaler", StandardScaler()),
            ("model", LinearRegression()),
        ]),
        "ridge": Pipeline([
            ("scaler", StandardScaler()),
            ("model", Ridge(alpha=1.0)),
        ]),
        "lasso": Pipeline([
            ("scaler", StandardScaler()),
            ("model", LassoCV(cv=4, max_iter=20000, random_state=42)),
        ]),
        "poly2": Pipeline([
            ("poly", PolynomialFeatures(degree=2, include_bias=False)),
            ("scaler", StandardScaler()),
            ("model", Ridge(alpha=1.0)),
        ]),
        "rf": RandomForestRegressor(
            n_estimators=300, max_depth=8, min_samples_leaf=2, random_state=42
        ),
        "gbr": GradientBoostingRegressor(
            n_estimators=300, max_depth=4, learning_rate=0.05, random_state=42
        ),
    }


_MODEL_LABELS = {
    "linear": "线性回归",
    "ridge": "岭回归 (Ridge)",
    "lasso": "Lasso 回归",
    "poly2": "二次多项式回归",
    "rf": "随机森林",
    "gbr": "梯度提升 (GBR)",
}


def _extrapolate(series: List[float], years: List[int],
                 future_years: List[int], method: str) -> List[float]:
    """对未来指标值进行外推：last / linear / average5。"""
    n = len(series)
    if n == 0:
        return [0.0] * len(future_years)
    if method == "last":
        return [float(series[-1])] * len(future_years)
    if method == "average5":
        recent = series[-5:] if n >= 5 else series
        return [float(np.mean(recent))] * len(future_years)
    # linear
    x = np.asarray(years, dtype=float)
    y = np.asarray(series, dtype=float)
    mask = ~(np.isnan(x) | np.isnan(y))
    x, y = x[mask], y[mask]
    if len(x) < 2:
        return [float(series[-1])] * len(future_years)
    slope, intercept = np.polyfit(x, y, 1)
    return [float(intercept + slope * fy) for fy in future_years]


def _importance_from_pipeline(pipe, X_val, y_val, feature_names) -> List[dict]:
    """用排列重要性统一量化各特征影响（验证集上，MAE 评分，对负 R² 模型也稳健）。"""
    if len(X_val) < 2:
        return [{"feature": f, "importance": 0.0, "pct": 0.0} for f in feature_names]
    try:
        pi = permutation_importance(
            pipe, X_val, y_val, n_repeats=10, random_state=42,
            scoring="neg_mean_absolute_error",
        )
        # neg_MAE：打乱后 MAE 升高 ⇒ 数值更负 ⇒ importances_mean 为负；
        # 取绝对值并截断到 >= 0，表示“打乱带来的误差增量”。
        raw = np.clip(-pi.importances_mean, 0.0, None)
    except Exception:
        raw = np.zeros(len(feature_names))
    total = max(raw.sum(), 1e-12)
    pct = raw / total * 100
    return [
        {"feature": f, "importance": float(iv), "pct": float(ip)}
        for f, iv, ip in zip(feature_names, raw, pct)
    ]


# --------------------------------------------------------------------------- #
# 增长率建模：树模型（随机森林 / GBR）无法外推绝对人口（验证集与未来年份的人口
# 均超出训练范围，导致预测被截断在训练最大值 → R² 极负）。改为预测逐年对数增长率
# log(pop_t) - log(pop_{t-1})，再从已知人口累乘重构绝对值。增长率近似平稳、落在
# 训练分布内，树模型即可外推；线性族模型同样适用。指标 → 增长率 → 累积人口 的
# 链路保留了“改指标看响应”的设计目标。
# --------------------------------------------------------------------------- #
def _reconstruct_multistep(start_value: float, log_growth_preds) -> List[float]:
    """从起点人口出发，按逐年对数增长率累乘得到绝对人口序列（多步外推）。"""
    out = []
    cur = float(start_value)
    for d in log_growth_preds:
        cur = cur * float(np.exp(d))
        out.append(cur)
    return out


def _reconstruct_onestep(prev_values, log_growth_preds) -> List[float]:
    """单步重构：每一步用真实上一年人口 × exp(预测增长率)，用于训练期拟合曲线。"""
    return [float(pv) * float(np.exp(d)) for pv, d in zip(prev_values, log_growth_preds)]


def _importance_reconstructed(pipe, X_delta, prev_y, y_abs, feature_names, n_repeats: int = 10) -> List[dict]:
    """在重构的绝对人口（单步）上计算排列重要性。

    直接对逐年对数增长率做排列重要性，会被增长率的小量纲 + 指标共线性压成近乎全 0；
    改为对"上一年真实人口 × exp(预测增长率)"的重构绝对人口评估 MAE 增量，量纲放大
    到人口尺度，各指标贡献即可显现（线性族用全部指标 → 非零；树模型按其分裂的指标
    显现）。
    """
    X = np.asarray(X_delta, dtype=float)
    prev = np.asarray(prev_y, dtype=float)
    yb = np.asarray(y_abs, dtype=float)
    if len(X) < 2:
        return [{"feature": f, "importance": 0.0, "pct": 0.0} for f in feature_names]
    base_pred = prev * np.exp(pipe.predict(X))
    base_mae = float(mean_absolute_error(yb, base_pred))
    rng = np.random.RandomState(42)
    raw = []
    for j in range(X.shape[1]):
        diffs = []
        for _ in range(n_repeats):
            Xp = X.copy()
            rng.shuffle(Xp[:, j])
            pred = prev * np.exp(pipe.predict(Xp))
            diffs.append(float(mean_absolute_error(yb, pred)))
        raw.append(max(0.0, float(np.mean(diffs)) - base_mae))
    total = max(sum(raw), 1e-12)
    return [
        {"feature": f, "importance": float(iv), "pct": float(iv / total * 100)}
        for f, iv in zip(feature_names, raw)
    ]


# --------------------------------------------------------------------------- #
# 训练缓存：(location, target) -> entry
# --------------------------------------------------------------------------- #
_cache: Dict[Tuple[str, str], dict] = {}


def get_cache_entry(location: str, target: str) -> Optional[dict]:
    return _cache.get((location, target))


def train_and_cache(
    location: str,
    target: str,
    train_start: Optional[int],
    train_end: Optional[int],
    forecast_years: int = 25,
    extrap_method: str = "linear",
) -> dict:
    """训练 6 种模型并缓存 Pipeline，返回可序列化的训练结果。"""
    if target not in TARGETS:
        raise ValueError(f"未知目标: {target}")
    if extrap_method not in _VALID_EXTRAP:
        raise ValueError(f"未知外推方法: {extrap_method}")
    forecast_years = max(1, min(int(forecast_years), 100))

    indicators = get_indicators(
        location, train_start, train_end, INDICATOR_FEATURES + [target]
    )
    time_list = indicators["time"]
    columns = indicators["columns"]

    # 构造训练样本（剔除任一指标或目标缺失的年份）
    rows = []
    for i, yr in enumerate(time_list):
        yv = columns[target][i]
        if yv is None or (isinstance(yv, float) and np.isnan(yv)):
            continue
        x_row, valid = [], True
        for fc in INDICATOR_FEATURES:
            v = columns[fc][i]
            if v is None or (isinstance(v, float) and np.isnan(v)):
                valid = False
                break
            x_row.append(float(v))
        if valid:
            rows.append((int(yr), x_row, float(yv)))

    if len(rows) < 6:
        raise ValueError(f"有效训练样本不足 ({len(rows)})，至少需要 6 条完整年份")

    years = np.array([r[0] for r in rows], dtype=float)
    X = np.array([r[1] for r in rows], dtype=float)
    y = np.array([r[2] for r in rows], dtype=float)
    n = len(X)

    # 注意：刻意不把 year_norm 作为特征。指标驱动响应的设计目标不变；
    # 为解决树模型（随机森林 / GBR）无法外推绝对人口的问题，改为预测逐年对数
    # 增长率 log(pop_t)-log(pop_{t-1})，再从已知人口累乘重构绝对值。增长率近似
    # 平稳、落在训练分布内，树模型即可外推；线性族模型同样适用。
    feature_names = list(INDICATOR_FEATURES)

    # 目标变换：逐年对数增长率。delta 样本对应原序列索引 1..n-1
    # （特征取该年指标，预测该年相对上一年的增长率）
    if np.any(y <= 0):
        raise ValueError("目标存在非正值，无法做对数增长率建模")
    log_y = np.log(y)
    y_delta = np.diff(log_y)          # 长度 n-1
    X_delta = X[1:]                   # 与 y_delta 对齐
    n_delta = len(y_delta)
    if n_delta < 5:
        raise ValueError(f"有效差分样本不足 ({n_delta})")

    # 按时间顺序 80/20 切分（验证集至少 2 条）
    split_d = max(1, min(int(n_delta * 0.8), n_delta - 2))
    X_tr, X_val = X_delta[:split_d], X_delta[split_d:]
    y_tr, y_val = y_delta[:split_d], y_delta[split_d:]

    # 验证集多步重构起点 = 原序列索引 split_d 处的真实人口（训练期已知）
    val_start = float(y[split_d])
    # 验证集真实目标 = 原序列索引 split_d+1 .. n-1
    y_val_abs = y[split_d + 1:]

    pipelines = _build_pipelines()
    serial_models = []
    fitted_pipelines: Dict[str, object] = {}

    for name, pipe in pipelines.items():
        try:
            pipe.fit(X_tr, y_tr)
            # 验证：多步累乘重构（从 val_start 出发，使用预测增长率），诚实评估
            val_delta_pred = pipe.predict(X_val)
            val_recon = _reconstruct_multistep(val_start, val_delta_pred)
            r2 = float(r2_score(y_val_abs, val_recon)) if len(y_val_abs) >= 2 else float("nan")
            mae = float(mean_absolute_error(y_val_abs, val_recon))
            rmse = float(np.sqrt(mean_squared_error(y_val_abs, val_recon)))
            # 拟合曲线：单步重构（用真实上一年人口），便于可视化叠在历史曲线上
            fit_delta_pred = pipe.predict(X_delta)
            fitted = [float(y[0])] + _reconstruct_onestep(y[:-1], fit_delta_pred)
            # 排列重要性在重构的绝对人口（单步）上计算，量纲放大到人口尺度，
            # 避免增长率小量纲 + 指标共线性把重要性压成全 0。
            importance = _importance_reconstructed(
                pipe, X_delta, y[:-1], y[1:], feature_names
            )
            serial_models.append({
                "name": name,
                "label": _MODEL_LABELS.get(name, name),
                "r2": r2,
                "mae": mae,
                "rmse": rmse,
                "feature_importance": importance,
                "fitted": fitted,
            })
            fitted_pipelines[name] = pipe
        except Exception as e:
            logger.warning("模型 %s 训练失败: %s", name, e)

    if not serial_models:
        raise ValueError("所有模型训练失败，请检查数据")

    # 基线未来指标外推
    last_year = int(years[-1])
    future_years_list = list(range(last_year + 1, last_year + 1 + forecast_years))
    future_indicators: Dict[str, List[float]] = {}
    for fc in INDICATOR_FEATURES:
        future_indicators[fc] = _extrapolate(
            columns[fc], time_list, future_years_list, extrap_method
        )

    # 每个模型的基线未来预测：多步累乘，从末年真实人口出发（仅用 6 项指标）
    future_X_rows = []
    for i, _fy in enumerate(future_years_list):
        future_X_rows.append([future_indicators[fc][i] for fc in INDICATOR_FEATURES])
    future_X = np.array(future_X_rows, dtype=float)
    last_value = float(y[-1])

    for m in serial_models:
        pipe = fitted_pipelines[m["name"]]
        m["baseline_forecast"] = _reconstruct_multistep(
            last_value, pipe.predict(future_X)
        )

    # 默认模型选择：在 R² > 0 的模型中，优先选“对多指标有响应”的，
    # 避免默认选到一个忽略大部分指标的稀疏模型（如 Lasso 把系数归零）。
    def _responsive_count(m):
        imps = [i["pct"] for i in m["feature_importance"]]
        return sum(1 for p in imps if p > 1.0)

    positive = [m for m in serial_models if not np.isnan(m["r2"]) and m["r2"] > 0]
    pool = positive if positive else serial_models
    # 先按响应指标数降序，再按 R² 降序
    best_name = max(pool, key=lambda m: (_responsive_count(m), m["r2"] if not np.isnan(m["r2"]) else -1e18))["name"]

    entry = {
        "location": location,
        "target": target,
        "feature_cols": INDICATOR_FEATURES,
        "feature_names": feature_names,
        "last_year": last_year,
        "last_value": last_value,
        "years": [int(v) for v in years],
        "historical": y.tolist(),
        "indicators_time": time_list,
        "indicators_columns": columns,
        "future_years": future_years_list,
        "future_indicators": future_indicators,
        "models": serial_models,
        "best_model": best_name,
        "pipelines": fitted_pipelines,
    }
    _cache[(location, target)] = entry
    logger.info(
        "user_predict 训练完成: %s/%s, %d 样本, 最佳模型=%s",
        location, target, n, best_name,
    )
    return entry


def _serialize_entry(entry: dict) -> dict:
    """去掉 Pipeline 等不可序列化字段，返回可给前端的 dict。"""
    return {k: v for k, v in entry.items() if k != "pipelines"}


def forecast_with_overrides(
    entry: dict,
    model_name: str,
    overrides: Optional[Dict[str, Union[float, List[float]]]] = None,
) -> dict:
    """基于已训练模型，对覆盖后的未来指标做预测。

    overrides 中每个值可为标量（应用于全部未来年份）或数组（逐年份，长度需匹配）。
    """
    pipe = entry["pipelines"].get(model_name)
    if pipe is None:
        raise ValueError(f"未找到模型 {model_name}，请先训练")

    feature_cols = entry["feature_cols"]
    future_years = entry["future_years"]
    future_indicators: Dict[str, List[float]] = {
        k: list(v) for k, v in entry["future_indicators"].items()
    }

    for ind, vals in (overrides or {}).items():
        if ind not in future_indicators:
            continue
        if isinstance(vals, list):
            if len(vals) != len(future_years):
                raise ValueError(
                    f"指标 {ind} 的覆盖数组长度 {len(vals)} 与预测年数 {len(future_years)} 不符"
                )
            future_indicators[ind] = [float(v) for v in vals]
        else:
            future_indicators[ind] = [float(vals)] * len(future_years)

    start_value = float(entry["last_value"])

    future_X_rows = []
    for i, _fy in enumerate(future_years):
        future_X_rows.append([future_indicators[fc][i] for fc in feature_cols])
    # 模型输出为逐年对数增长率，需从末年真实人口累乘重构为绝对人口
    modified_forecast = _reconstruct_multistep(
        start_value, pipe.predict(np.array(future_X_rows, dtype=float))
    )

    # 基线（未覆盖）预测，便于前端对比
    base_rows = []
    for i, _fy in enumerate(future_years):
        base_rows.append([entry["future_indicators"][fc][i] for fc in feature_cols])
    baseline_forecast = _reconstruct_multistep(
        start_value, pipe.predict(np.array(base_rows, dtype=float))
    )

    return {
        "model_name": model_name,
        "future_years": future_years,
        "baseline_forecast": baseline_forecast,
        "modified_forecast": modified_forecast,
        "future_indicators": future_indicators,
        "overrides_applied": list((overrides or {}).keys()),
    }


def sensitivity_sweep(
    entry: dict,
    model_name: str,
    indicator: str,
    sweep_min: Optional[float] = None,
    sweep_max: Optional[float] = None,
    num_points: int = 30,
) -> dict:
    """对单一指标在给定区间扫描，返回人口响应曲线。"""
    pipe = entry["pipelines"].get(model_name)
    if pipe is None:
        raise ValueError(f"未找到模型 {model_name}，请先训练")
    if indicator not in entry["feature_cols"]:
        raise ValueError(f"未知指标 {indicator}")

    feature_cols = entry["feature_cols"]
    columns = entry["indicators_columns"]
    # 基线 = 各指标最近一年的值
    baseline = {}
    for fc in feature_cols:
        series = columns[fc]
        baseline[fc] = float(series[-1]) if series else 0.0

    base_val = baseline[indicator]
    if sweep_min is None:
        sweep_min = base_val * 0.5 if base_val > 0 else base_val - 1.0
    if sweep_max is None:
        sweep_max = base_val * 1.5 if base_val > 0 else base_val + 1.0
    if sweep_min > sweep_max:
        sweep_min, sweep_max = sweep_max, sweep_min

    num_points = max(3, min(int(num_points), 100))
    sweep_values = list(np.linspace(sweep_min, sweep_max, num_points))

    start_value = float(entry["last_value"])

    X_rows = []
    for sv in sweep_values:
        row = [baseline[fc] for fc in feature_cols]
        row[feature_cols.index(indicator)] = float(sv)
        X_rows.append(row)
    # 模型输出对数增长率；单步重构为"下一年人口"，展示指标→人口响应
    delta_preds = pipe.predict(np.array(X_rows, dtype=float))
    preds = [start_value * float(np.exp(d)) for d in delta_preds]

    # 基线预测（指标取 base_val）
    base_row = [baseline[fc] for fc in feature_cols]
    base_delta = float(pipe.predict([base_row])[0])
    base_pred = start_value * float(np.exp(base_delta))

    return {
        "model_name": model_name,
        "indicator": indicator,
        "sweep_values": [float(v) for v in sweep_values],
        "predictions": preds,
        "baseline_value": base_val,
        "baseline_prediction": base_pred,
        "sweep_min": float(sweep_min),
        "sweep_max": float(sweep_max),
    }
