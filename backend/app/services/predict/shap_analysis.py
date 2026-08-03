import shap
import numpy as np

def compute_shap(model_entry):
    """
    基于缓存的最新样本计算 SHAP 值。
    返回 (shap_values_list, base_value)。
    仅支持 XGBoost。
    """
    if model_entry['model_type'] != 'xgboost':
        return None, None

    model = model_entry['model']
    X_single = np.array(model_entry['last_features']).reshape(1, -1)
    X_single_s = model_entry['scaler'].transform(X_single)

    explainer = shap.TreeExplainer(model)
    shap_values = explainer.shap_values(X_single_s)
    base_value = float(explainer.expected_value)

    contributions = list(zip(model_entry['feature_names'],
                              shap_values[0].tolist()))
    return contributions, base_value