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
│   │   ├── main.py               # FastAPI entry — routers, exception handlers, static files, OpenAPI envelope
│   │   ├── routers/              # API endpoints grouped by domain
│   │   │   ├── population.py     # /api/population, /api/locations, /api/ranking …
│   │   │   ├── predict.py        # /api/countries, /api/train, /api/predict, /api/shap
│   │   │   ├── user_predict.py   # /api/user-predict/*
│   │   │   ├── economy.py        # /api/economy/*
│   │   │   ├── three_d.py        # /api/3d/data
│   │   │   ├── tiles.py          # /tiles/cog/tiles/{z}/{x}/{y}
│   │   │   ├── weather.py        # /api/weather/* (QWeather proxy)
│   │   │   ├── geo.py            # /api/geo/* (reverse geocode, cities, weather)
│   │   │   ├── auth.py           # register/login/captcha/refresh
│   │   │   ├── community.py      # posts/comments/likes/reports/jury …
│   │   │   ├── ai_agent.py       # /api/v1/ai/* (Qwen population/economy Q&A)
│   │   │   ├── download.py       # /api/v1/download/* (image/PDF + audit log)
│   │   │   ├── admin.py          # user management
│   │   │   ├── admin_community.py# community moderation
│   │   │   └── analytics.py      # access analytics
│   │   ├── schemas/common.py     # ApiResponse/ErrorResponse envelope models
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
│   ├── hub.html                  # Landing hub: nav / feature cards / carousel / weather / news
│   ├── index.html                # Population trends dashboard
│   ├── prediction.html           # Multi-model population forecasting
│   ├── economic_prediction.html  # XGBoost economic prediction + SHAP
│   ├── user_prediction.html      # User-driven prediction UI
│   ├── population_density_map.html
│   ├── three_d_trend.html        # 3-D surface visualization
│   ├── global_comparison.html    # Global comparison
│   ├── login.html / register.html / reset-password.html / profile.html
│   ├── css/  img/  vendor/       # Styles / images / vendored assets
│   └── js/
│       ├── config.js             # Single API path registry (no hardcoded /api in pages)
│       ├── utils.js              # Shared helpers + auth state (getAuth/setAuth/logoutLocal)
│       ├── ai_widget.js          # Global floating AI assistant
│       ├── download.js           # Image/PDF download wrapper
│       └── lib/                  # Vendored plotly, axios, globe.gl
├── docs/
│   └── API_RESPONSE_FORMAT.md    # Unified {code, msg, data} response contract
└── requirements.txt
```

### Design principles

- **Single port / single origin** — the FastAPI app serves both the API and the
  frontend static files, eliminating CORS issues.
- **Unified configuration** — every path, constant, and feature definition lives
  in [`backend/app/config.py`](backend/app/config.py). Service-level config files
  are thin shims that re-export from it, so legacy modules work unchanged.
- **Unified response envelope** — every JSON endpoint returns
  `{code, msg, data}`, built by `success_response/error_response` in
  [`app/utils/response.py`](backend/app/utils/response.py); business errors raise
  `AuthException`/`HTTPException` and are converted by global handlers. See
  [`docs/API_RESPONSE_FORMAT.md`](docs/API_RESPONSE_FORMAT.md) for the full
  contract, error-code table, and the short list of unwrapped exceptions.
- **OpenAPI as documentation** — `custom_openapi` in
  [`app/main.py`](backend/app/main.py) wraps each JSON 200 response in the
  envelope and tags 401/403/429/500 from each route's real dependencies, so
  `/docs` shows the exact contract with an Authorize (JWT) button. Runtime
  serialization is untouched.
- **Proper package structure** — `__init__.py` files and absolute `app.*` imports
  replace the old `sys.path` hacks.
- **Single frontend API registry** — all endpoint paths live in the `API` object
  in [`frontend/js/config.js`](frontend/js/config.js); pages must not hardcode
  `/api/...`.
- **Shared frontend utilities & auth state** — `polyfit`, `expFit`,
  `evaluateModel`, `matchLocation`, `formatNumber`, `COLUMN_LABEL_MAP` plus
  `getAuth/setAuth/logoutLocal` live in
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

Open <http://127.0.0.1:8000/> — the landing hub (`frontend/hub.html`);
feature cards link to every page (the population trends dashboard is `index.html`).

---

## 📡 API reference

> **Unified envelope:** every JSON endpoint returns
> `{"code": 200, "msg": "success", "data": ...}` except endpoints marked ⚙️
> (legacy Pydantic `response_model`) and 🧊 (binary streams). Full contract and
> error-code table: [`docs/API_RESPONSE_FORMAT.md`](docs/API_RESPONSE_FORMAT.md).
> Interactive docs: `/docs` (Swagger UI) and `/redoc`.

**Population & prediction**

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/locations` | List all population locations (countries + regions) |
| GET | `/api/population` ⚙️ | Population time series (legacy Pydantic contract) |
| GET | `/api/ranking` ⚙️ | Population ranking for a given year |
| GET | `/api/attribute-series` ⚙️ | Generic attribute series (e.g. `TPopulation1July`) |
| GET | `/api/indicators` | Demographic indicators (CBR, CDR, TFR, LEx…) |
| GET | `/api/globe-data` | Aggregated data for the 3-D globe view |
| GET | `/api/countries` | Countries available for ML prediction |
| POST | `/api/train` | Train an XGBoost model for a location |
| POST | `/api/predict` | Predict population using a cached model |
| GET | `/api/shap` | SHAP feature-contribution analysis |
| GET/POST | `/api/user-predict/{locations,targets,indicators,train,forecast,sensitivity}` | Custom-feature prediction |
| GET | `/api/economy/{countries,indicators,country-indicators,trend,summary,forecast}` | Economic indicators & forecast |
| GET | `/api/3d/data` | 3-D surface dataset (GDP × Population × Year) |

**Weather & geo**

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/weather/all` | Aggregated weather (AQI/forecast/alerts/indices/astronomy), proxied |
| GET | `/api/geo/reverse-geocode` | Reverse geocoding by coordinates |
| GET | `/api/geo/ip-locate` | IP-based location |
| GET | `/api/geo/{countries,country-cities,city-weather,country-weather}` | Country/city data and weather |

**Auth / community / admin** (`/api/v1`)

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/v1/auth/{register,login,logout,token/refresh}` | Register / login / logout / refresh |
| GET | `/api/v1/auth/me` | Current user profile |
| POST | `/api/v1/auth/{register/captcha,reset-password/captcha,reset-password,change-password,upgrade-admin}` | Captchas / password change / admin upgrade |
| GET/POST | `/api/v1/community/posts`, `/api/v1/community/posts/my` | List / create / my posts |
| GET/POST | `/api/v1/community/posts/{id}`, `/api/v1/community/comments`, `/api/v1/community/comments/{postId}` | Post detail & comments |
| POST | `/api/v1/community/{like,bookmark,reports,upload-image,users/block,jury/apply}` | Interactions / report / upload / block / jury |
| GET | `/api/v1/community/{bookmarks,notifications,users/me,users/me/reputation-log,users/me/blocked,jury/applications/me}` | Bookmarks / notifications / profile / reputation |
| PUT | `/api/v1/community/notifications/{id}/read`, `/api/v1/community/notifications/read-all` | Mark notifications read |
| POST | `/api/v1/community/reports/{reportId}/vote` | Jury vote |
| GET/POST/PUT/DELETE | `/api/v1/admin/community/*` | Moderation / removal / reputation / jury review / config / audit |
| GET | `/api/v1/admin/user/list`, `/api/v1/admin/downloads`, `/api/v1/admin/downloads/stats` | Users / download logs / download stats |
| POST | `/api/v1/admin/{user/credit,user/status}` | Credit adjust / ban toggle |
| GET | `/api/v1/analytics/*` | Access analytics (PV/UV/top pages) |
| POST | `/api/v1/ai/{chat,history}`, GET `/api/v1/ai/{config,health}` | AI Q&A (Qwen, population/economy only) |
| POST | `/api/v1/download/image` 🧊 | Image download stream (auth, audited) |
| POST | `/api/v1/download/pdf` 🧊 | PDF report download stream (auth, audited) |

**Static & raster**

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/tiles/cog/tiles/{z}/{x}/{y}` 🧊 | Density raster tile (image/png) |
| GET | `/download/{filename}` | Download performance-test artifacts |
| GET | `/` | Landing hub (`hub.html`) |

> ⚙️ = legacy Pydantic `response_model` endpoints return raw business fields (no
> envelope); 🧊 = binary streams, no envelope.
>
> All URLs are registered in the `API` object in
> [`frontend/js/config.js`](frontend/js/config.js), with a shared `API.BASE`
> prefix (empty string = same origin); pages never hardcode `/api/...`.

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
# The last section measures the ADR-001 capacity baseline (20/100 concurrency + SQLite writes)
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
