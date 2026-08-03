import numpy as np
from sklearn.linear_model import LinearRegression
from sklearn.preprocessing import PolynomialFeatures

# ---------- 基础预测函数 ----------
def growth_rate_forecast(years, values, forecast_steps=5, window=5):
    #加权增长率预测法。
    if len(years) < 3:
        return [], []
    n = min(window, len(years) - 1)
    if n < 1:
        return [], []
    recent_values = values[-n-1:]
    growth_rates = []
    for i in range(1, len(recent_values)):
        if recent_values[i-1] and recent_values[i] and recent_values[i-1] != 0:
            if recent_values[i-1] is not None and recent_values[i] is not None:
                rate = (recent_values[i] / recent_values[i-1]) - 1
                growth_rates.append(rate)
    if not growth_rates:
        return [], []
    avg_growth = np.mean(growth_rates)
    last_year = years[-1]
    last_value = values[-1]
    future_years = list(range(last_year + 1, last_year + forecast_steps + 1))
    preds = []
    val = last_value
    for _ in range(forecast_steps):
        val = val * (1 + avg_growth)
        preds.append(val)
    return future_years, preds

def weighted_growth_forecast(years, values, forecast_steps=5, window=5):
    #加权增长率预测法。
    if len(years) < 3:
        return [], []
    n = min(window, len(years) - 1)
    if n < 1:
        return [], []
    recent_values = values[-n-1:]
    growth_rates = []
    for i in range(1, len(recent_values)):
        if recent_values[i-1] and recent_values[i] and recent_values[i-1] != 0:
            if recent_values[i-1] is not None and recent_values[i] is not None:
                rate = (recent_values[i] / recent_values[i-1]) - 1
                growth_rates.append(rate)
    if not growth_rates:
        return [], []
    weights = np.arange(1, len(growth_rates) + 1)
    weighted_avg = np.average(growth_rates, weights=weights)
    last_year = years[-1]
    last_value = values[-1]
    future_years = list(range(last_year + 1, last_year + forecast_steps + 1))
    preds = []
    val = last_value
    for _ in range(forecast_steps):
        val = val * (1 + weighted_avg)
        preds.append(val)
    return future_years, preds

def linear_forecast_window(years, values, forecast_steps=5, window=5):
    #线性回归预测法（基于最近 window 个数据点）
    if len(years) < 3:
        return [], []
    n = min(window, len(years))
    recent_years = years[-n:]
    recent_values = values[-n:]
    valid = [(y, v) for y, v in zip(recent_years, recent_values) if v is not None]
    if len(valid) < 2:
        return [], []
    x_clean = np.array([v[0] for v in valid]).reshape(-1, 1)
    y_clean = np.array([v[1] for v in valid])
    model = LinearRegression()
    model.fit(x_clean, y_clean)
    last_year = years[-1]
    future_years = list(range(last_year + 1, last_year + forecast_steps + 1))
    future_X = np.array(future_years).reshape(-1, 1)
    preds = model.predict(future_X)
    return future_years, preds.tolist()

def poly_forecast(years, values, forecast_steps=5, window=5, degree=2):
    #多项式回归预测法。
    if len(years) < 3:
        return [], []
    n = min(window, len(years))
    recent_years = years[-n:]
    recent_values = values[-n:]
    valid = [(y, v) for y, v in zip(recent_years, recent_values) if v is not None]
    if len(valid) < degree + 1:
        return linear_forecast_window(years, values, forecast_steps, window)
    x_clean = np.array([v[0] for v in valid]).reshape(-1, 1)
    y_clean = np.array([v[1] for v in valid])
    poly = PolynomialFeatures(degree=degree)
    X_poly = poly.fit_transform(x_clean)
    model = LinearRegression()
    model.fit(X_poly, y_clean)
    last_year = years[-1]
    future_years = list(range(last_year + 1, last_year + forecast_steps + 1))
    future_X = np.array(future_years).reshape(-1, 1)
    future_X_poly = poly.transform(future_X)
    preds = model.predict(future_X_poly)
    return future_years, preds.tolist()

def mean_forecast(years, values, forecast_steps=5, window=5):
    #均值预测法
    if len(years) < 2:
        return [], []
    n = min(window, len(years))
    valid_vals = [v for v in values[-n:] if v is not None]
    if not valid_vals:
        return [], []
    avg = np.mean(valid_vals)
    last_year = years[-1]
    future_years = list(range(last_year + 1, last_year + forecast_steps + 1))
    preds = [avg] * forecast_steps
    return future_years, preds

def zero_growth_forecast(years, values, forecast_steps=5):

    if len(years) < 1:
        return [], []
    last_year = years[-1]
    last_value = values[-1]
    future_years = list(range(last_year + 1, last_year + forecast_steps + 1))
    preds = [last_value] * forecast_steps
    return future_years, preds

def recent_trend_forecast(years, values, forecast_steps=5):
    #近期趋势外推法
    if len(years) < 2:
        return [], []
    v1 = values[-2]
    v2 = values[-1]
    if v1 is None or v2 is None or v1 == 0:
        return zero_growth_forecast(years, values, forecast_steps)
    rate = (v2 / v1) - 1
    last_year = years[-1]
    last_value = values[-1]
    future_years = list(range(last_year + 1, last_year + forecast_steps + 1))
    preds = []
    val = last_value
    for _ in range(forecast_steps):
        val = val * (1 + rate)
        preds.append(val)
    return future_years, preds

def optimized_recent_forecast(years, values, forecast_steps=5,
                               long_growth=0.02, decay_factor=0.8):
    #优化的近期趋势预测法
    if len(years) < 2:
        return [], []
    v1 = values[-2]
    v2 = values[-1]
    if v1 is None or v2 is None or v1 == 0:
        g_recent = 0.0
    else:
        g_recent = (v2 / v1) - 1.0
    last_year = years[-1]
    last_value = values[-1]
    future_years = list(range(last_year + 1, last_year + forecast_steps + 1))
    preds = []
    val = last_value
    for t in range(1, forecast_steps + 1):
        weight = decay_factor ** (t - 1)
        g = g_recent * weight + long_growth * (1 - weight)
        val = val * (1 + g)
        preds.append(val)
    return future_years, preds

def mean_reversion_forecast(years, values, forecast_steps=5, reversion_speed=0.5):
    #均值回归预测法
    if len(years) < 4:
        return weighted_growth_forecast(years, values, forecast_steps, window=5)
    valid = [(y, v) for y, v in zip(years, values) if v is not None and v > 0]
    if len(valid) < 4:
        return weighted_growth_forecast(years, values, forecast_steps, window=5)
    x_all = np.array([v[0] for v in valid]).reshape(-1, 1)
    y_all = np.array([v[1] for v in valid])
    log_model = LinearRegression()
    log_model.fit(x_all, np.log(y_all))
    g_long = log_model.coef_[0]
    v1 = values[-2]
    v2 = values[-1]
    if v1 and v2 and v1 != 0:
        g_recent = (v2 / v1) - 1
    else:
        g_recent = g_long
    last_year = years[-1]
    last_value = values[-1]
    future_years = list(range(last_year + 1, last_year + forecast_steps + 1))
    preds = []
    val = last_value
    for t in range(1, forecast_steps+1):
        g_t = g_long + (g_recent - g_long) * np.exp(-reversion_speed * t)
        val = val * (1 + g_t)
        preds.append(val)
    return future_years, preds

def hybrid_forecast(years, values, forecast_steps=5,
                    recent_years=2, transition=3,
                    long_window_start=2000, long_window_end=2023,
                    max_long_growth=0.05):
    #混合预测法
    if len(years) < 4:
        return weighted_growth_forecast(years, values, forecast_steps, window=5)
    v1 = values[-2]
    v2 = values[-1]
    if v1 and v2 and v1 != 0:
        g_recent = (v2 / v1) - 1
    else:
        g_recent = 0
    long_vals = [v for y, v in zip(years, values)
                 if long_window_start <= y <= long_window_end and v is not None and v > 0]
    if len(long_vals) < 2:
        return weighted_growth_forecast(years, values, forecast_steps, window=5)
    first_val = long_vals[0]
    last_val = long_vals[-1]
    n = len(long_vals) - 1
    cagr = (last_val / first_val) ** (1.0 / n) - 1
    g_long = min(cagr, max_long_growth)

    future_growth = []
    for t in range(1, forecast_steps + 1):
        if t <= recent_years:
            g = g_recent
        elif t <= recent_years + transition:
            frac = (t - recent_years) / transition
            g = g_recent * (1 - frac) + g_long * frac
        else:
            g = g_long
        future_growth.append(g)

    last_year = years[-1]
    last_value = values[-1]
    future_years = list(range(last_year + 1, last_year + forecast_steps + 1))
    preds = []
    val = last_value
    for g in future_growth:
        val = val * (1 + g)
        preds.append(val)
    return future_years, preds

# ---------- 智能自动选择 ----------
def smart_forecast(years, values, forecast_steps=5, window=5, user_method=None):
    if len(years) < 3:
        return [], []

    # 用户手动指定
    if user_method == 'simple':
        return growth_rate_forecast(years, values, forecast_steps, window)
    elif user_method == 'weighted':
        return weighted_growth_forecast(years, values, forecast_steps, window)
    elif user_method == 'linear':
        return linear_forecast_window(years, values, forecast_steps, window)
    elif user_method == 'poly':
        return poly_forecast(years, values, forecast_steps, window)
    elif user_method == 'zero':
        return zero_growth_forecast(years, values, forecast_steps)
    elif user_method == 'recent':
        return recent_trend_forecast(years, values, forecast_steps)
    elif user_method == 'reversion':
        return mean_reversion_forecast(years, values, forecast_steps)
    elif user_method == 'hybrid':
        return hybrid_forecast(years, values, forecast_steps)
    elif user_method == 'optimized_recent':
        return optimized_recent_forecast(years, values, forecast_steps)

    # ---- 自动模式 ----
    # 判断近期趋势方向
    recent_declining = False
    recent_growing = False
    if len(years) >= 2:
        v1 = values[-2]
        v2 = values[-1]
        if v1 and v2 and v1 != 0:
            change = (v2 / v1) - 1
            if change < -0.03:      # 下降超过3%视为明显下降
                recent_declining = True
            elif change > 0.03:
                recent_growing = True

    # 近期明显下降时，直接采用优化的近期趋势外推（无需评估）
    if recent_declining:
        print("[AUTO] 近期下降趋势显著，直接采用 optimized_recent")
        return optimized_recent_forecast(years, values, forecast_steps)

    # 近期明显上升时，也可考虑直接采用加权增长率（反映整体趋势）
    if recent_growing:
        print("[AUTO] 近期上升趋势显著，采用加权增长率（稳健）")
        return weighted_growth_forecast(years, values, forecast_steps, window)

    # 若无明显方向，进行误差评估（加入趋势惩罚）
    candidates = {
        'weighted': lambda y, v: weighted_growth_forecast(y, v, 1, window),
        'linear': lambda y, v: linear_forecast_window(y, v, 1, window),
        'optimized_recent': lambda y, v: optimized_recent_forecast(y, v, 1),
    }
    test_win = min(5, len(years)-2)
    best_name = None
    best_score = float('inf')

    for name, func in candidates.items():
        try:
            train_y = years[-(test_win+1):-1]
            train_v = values[-(test_win+1):-1]
            true_val = values[-1]
            if true_val is None:
                continue
            _, fv = func(train_y, train_v)
            if not fv:
                continue
            ape = abs((true_val - fv[0]) / true_val)

            # 趋势惩罚：若预测方向与近期实际方向相反，增加惩罚
            trend_penalty = 0
            if (recent_declining and fv[0] > true_val) or (recent_growing and fv[0] < true_val):
                trend_penalty = 0.2   # 增加20%误差

            score = ape + trend_penalty
            print(f"[AUTO] {name} 误差: {ape:.4f}, 趋势惩罚: {trend_penalty:.2f}, 得分: {score:.4f}")
            if score < best_score:
                best_score = score
                best_name = name
        except Exception as e:
            print(f"[AUTO] {name} 评估失败: {e}")

    if best_name:
        print(f"[AUTO] 选择 {best_name} (得分 {best_score:.4f})")
        if best_name == 'weighted':
            return weighted_growth_forecast(years, values, forecast_steps, window)
        elif best_name == 'linear':
            return linear_forecast_window(years, values, forecast_steps, window)
        elif best_name == 'optimized_recent':
            return optimized_recent_forecast(years, values, forecast_steps)

    # 最终回退
    print("[AUTO] 回退到加权增长率")
    return weighted_growth_forecast(years, values, forecast_steps, window)