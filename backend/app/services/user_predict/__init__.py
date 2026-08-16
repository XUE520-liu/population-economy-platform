"""用户自定义多因素人口预测服务。

在历史指标（出生率/死亡率/生育率/预期寿命/婴儿死亡率/净迁移）与人口目标之间
训练多种回归模型，量化各指标对人口变化的影响，并支持对未来指标值的自定义调整
与单指标敏感度分析。
"""

from .service import (
    INDICATOR_FEATURES,
    TARGETS,
    get_locations,
    get_indicators,
    train_and_cache,
    forecast_with_overrides,
    sensitivity_sweep,
    get_cache_entry,
)

__all__ = [
    "INDICATOR_FEATURES",
    "TARGETS",
    "get_locations",
    "get_indicators",
    "train_and_cache",
    "forecast_with_overrides",
    "sensitivity_sweep",
    "get_cache_entry",
]
