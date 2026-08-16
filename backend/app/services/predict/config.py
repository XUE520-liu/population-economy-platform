"""Prediction service configuration shim.

Re-exports the centralized values from :mod:`app.config` so the prediction
service modules (``data_loader``, ``model_trainer``, ...) keep their existing
``from .config import ...`` imports unchanged.

Note: this service consumes the *wide-format* economy file (``economic.csv``),
which is exposed as ``PREDICT_ECON_FILE`` in the central config. It is aliased
back to the name ``ECONOMY_FILE`` here because that is what the service code
expects.
"""

from app.config import (
    MODEL_CACHE_DIR as CACHE_DIR,
    POPULATION_FILE,
    PREDICT_ECON_FILE as ECONOMY_FILE,
    TARGET_COL,
    POP_FEATURES,
    ECON_FEATURES,
    BASE_FEATURES,
    ALL_FEATURES,
    POPULATION_SCALE,
)

__all__ = [
    "CACHE_DIR",
    "POPULATION_FILE",
    "ECONOMY_FILE",
    "TARGET_COL",
    "POP_FEATURES",
    "ECON_FEATURES",
    "BASE_FEATURES",
    "ALL_FEATURES",
    "POPULATION_SCALE",
]
