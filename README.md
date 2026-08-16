# 🌍 人口与经济数据分析平台 (Population & Economic Data Analysis Platform)

> **[中文说明 · 点击跳转](README.zh-CN.md)**

A unified FastAPI platform that integrates UN World Population Prospects data with
World Bank economic indicators, offering interactive visualization, multi-model
population forecasting, SHAP-based factor analysis, 3-D trend surfaces, and a
population-density raster map — all served from a **single port (8000)**.

The frontend is a set of static HTML/JS/CSS pages served directly by the backend,
so the entire stack runs on one origin with no CORS configuration required.

---

## ✨ Features

| Module | Description |
|--------|-------------|
| **Population trends** | Multi-country comparison, peak/valley detection, quick rankings, multi-indicator tables, and a 3-D globe overview. |
| **Population prediction** | Multi-model competitive bidding (quadratic / cubic polynomial, exponential) with automatic best-fit selection and validation-set metrics. |
| **Economic prediction** | XGBoost regression with SHAP explainability, trained per country and cached for fast inference. |
| **3-D trend surface** | ECharts-GL surface visualization of GDP × Population × Year with quadratic fit & 10-year forecast. |
| **Density map** | Cloud-Optimized GeoTIFF (COG) raster tiling via `rio-tiler`, rendered on an AMap base layer. |

---

## 🏗️ Architecture

```
population_economy_platform/
├── backend/
│   ├── app/                      # Python package (single source of truth)
│   │   ├── config.py             # Unified config: paths, constants, ML features
│   │   ├── main.py               # FastAPI entry point — wires all routers
│   │   ├── routers/              # API endpoints grouped by domain
│   │   │   ├── population.py     # /api/population, /api/locations, /api/ranking …
│   │   │   ├── predict.py        # /api/countries, /api/train, /api/predict, /api/shap
│   │   │   ├── economy.py        # /api/economy/*
│   │   │   ├── three_d.py        # /api/3d/data
│   │   │   └── tiles.py          # /tiles/cog/tiles/{z}/{x}/{y}
│   │   └── services/             # Domain logic (no HTTP concerns)
│   │       ├── predict/          # data_loader, feature_engineering, model_trainer, shap
│   │       └── economy/          # data_loader, forecast
│   ├── data/                     # Consolidated datasets (see Data Sources)
│   ├── model_cache/              # Trained XGBoost models (regenerable, gitignored)
│   ├── outputs/                  # Generated forecast artifacts (gitignored)
│   ├── test_results/             # Performance-test reports (gitignored)
│   └── scripts/                  # Data prep & testing utilities
│       ├── download_economy.py
│       ├── clean_economic_data.py
│       ├── prepare_three_d_data.py
│       ├── generate_performance_chart.py
│       └── run_performance_tests.py
├── frontend/
│   ├── index.html                # Population trends dashboard
│   ├── prediction.html           # Multi-model population forecasting
│   ├── economic_prediction.html  # XGBoost economic prediction + SHAP
│   ├── user_prediction.html      # User-driven prediction UI
│   ├── population_density_map.html
│   ├── three_d_trend.html        # 3-D surface visualization
│   ├── css/  js/  img/           # Static assets
│   └── js/
│       ├── config.js             # Unified API.BASE URL config (no hardcoded hosts)
│       ├── utils.js              # Shared helpers (matchLocation, polyfit, formatNumber…)
│       └── lib/                  # Vendored plotly, axios, globe.gl
└── requirements.txt
```

### Design principles

- **Single port / single origin** — the FastAPI app serves both the API and the
  frontend static files, eliminating CORS issues.
- **Unified configuration** — every path, constant, and feature definition lives
  in [`backend/app/config.py`](backend/app/config.py). Service-level config files
  are thin shims that re-export from it, so legacy modules work unchanged.
- **Proper package structure** — `__init__.py` files and absolute `app.*` imports
  replace the old `sys.path` hacks.
- **Shared frontend utilities** — `polyfit`, `expFit`, `evaluateModel`,
  `matchLocation`, `formatNumber`, and `COLUMN_LABEL_MAP` live in
  [`frontend/js/utils.js`](frontend/js/utils.js) and are reused across pages.

---

## 🚀 Quick start

### 1. Create a virtual environment & install dependencies

```powershell
cd population_economy_platform
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. Obtain the large raster data (optional — only for the density map)

The Cloud-Optimized GeoTIFF rasters (~270 MB) are gitignored. Without them the
map page still loads but tiles render as transparent. Place country rasters in
`backend/data/population_map/` named as defined in `config.py` (`TIF_FILES`):

```
backend/data/population_map/
├── chn_pd_2020_1km.tif
├── usa_pd_2020_1km.tif
├── rus_pd_2020_1km.tif
├── gbr_pd_2020_1km.tif
└── fra_pd_2020_1km.tif
```

### 3. Run the server

```powershell
cd backend
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

Open <http://127.0.0.1:8000/> for the dashboard.

---

## 📡 API reference

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/locations` | List all population locations (countries + regions) |
| GET | `/api/population` | Population time series for a location |
| GET | `/api/ranking` | Population ranking for a given year |
| GET | `/api/attribute-series` | Generic attribute time series (e.g. `TPopulation1July`) |
| GET | `/api/indicators` | Demographic indicators (CBR, CDR, TFR, LEx…) |
| GET | `/api/globe-data` | Aggregated data for the 3-D globe view |
| GET | `/api/countries` | Countries available for ML prediction |
| POST | `/api/train` | Train an XGBoost model for a location |
| POST | `/api/predict` | Predict population using a cached model |
| GET | `/api/shap` | SHAP feature-contribution analysis |
| GET | `/api/economy/countries` | Countries with economic data |
| GET | `/api/economy/country-indicators` | Economic indicator series |
| GET | `/api/economy/trend` | Economic trend data |
| GET | `/api/economy/summary` | Economic summary statistics |
| GET | `/api/economy/forecast` | Economic forecast |
| GET | `/api/3d/data` | 3-D surface dataset (GDP × Population × Year) |
| GET | `/tiles/cog/tiles/{z}/{x}/{y}` | Raster map tile (PNG) |
| GET | `/download/{filename}` | Download generated test artifacts |
| GET | `/` | Frontend dashboard (index.html) |

---

## 📊 Data sources & integrity

| File | Source | Notes |
|------|--------|-------|
| `population_medium.csv` | UN World Population Prospects (medium variant) | Core file; values are in **thousands** |
| `economic.csv` | World Bank (via `wbgapi`) | Wide format — used by the prediction service |
| `economy.csv` | World Bank | Long format — used by the economy service |
| `three_d.json` | Generated by `scripts/prepare_three_d_data.py` | 3-D visualization dataset |

### ⚠️ Population scale constant

The UN CSV stores population in thousands. To keep values in actual people
everywhere (API responses, model training, predictions), every consumer must
multiply by `POPULATION_SCALE = 1000` (defined in `config.py`). This is applied
consistently across all modules.

---

## 🛠️ Scripts

```powershell
# Download fresh economic data from the World Bank API
python backend/scripts/download_economy.py

# Clean / normalize raw economic CSVs
python backend/scripts/clean_economic_data.py

# Regenerate the 3-D visualization dataset
python backend/scripts/prepare_three_d_data.py

# Run the full API performance test suite (requires a running server)
python backend/scripts/run_performance_tests.py

# Generate a performance chart from test results
python backend/scripts/generate_performance_chart.py
```

---

## 🧱 Tech stack

- **Backend:** FastAPI, Uvicorn, Pydantic, pandas, NumPy, SciPy
- **ML:** XGBoost, scikit-learn, SHAP, joblib
- **Geospatial:** rio-tiler, Pillow, pycountry
- **Frontend:** Vanilla JS, Plotly.js, ECharts-GL, globe.gl, Axios
- **Data:** UN WPP, World Bank (wbgapi)
