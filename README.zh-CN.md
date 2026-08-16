# 🌍 人口与经济数据分析平台 · 中文说明

> **[English version](README.md)** · 中文释义版 — 详细说明接口字段、功能模块、数据约定与启动步骤。

基于 FastAPI 的一体化数据平台,将「联合国世界人口展望」数据与「世界银行」经济指标整合到
同一套后端 + 前端静态页面中,提供交互式可视化、多模型人口预测、基于 SHAP 的因子可解释性分析、
3-D 趋势曲面、人口密度 COG 栅格地图、账号体系、社区讨论与后台管理——**全部运行在同一个 8000 端口**。

前端由一组纯静态 HTML / JS / CSS 页面组成,由 FastAPI 直接从根路径 `/` 下发,
前后端同源,无需单独配置跨域。

---

## ✨ 功能一览

| 模块 | 说明 |
|------|------|
| **人口趋势** | 多国对比、峰谷检测、快速排名、多指标表格,并内置 3-D 地球总览页。 |
| **人口预测** | 二次 / 三次多项式 + 指数模型的多模型竞争竞价,自动选取拟合最佳模型并报告验证集指标。 |
| **经济预测** | 按国家分别训练 XGBoost 回归模型并缓存;推理速度快,并集成 SHAP 特征贡献分析。 |
| **3-D 趋势曲面** | 基于 ECharts-GL,呈现 GDP × 人口 × 年份三维曲面,含二次拟合线与 10 年预测延伸。 |
| **人口密度地图** | 使用 `rio-tiler` 把 COG(云优化 GeoTIFF)栅格切片为 PNG,叠加于高德底图。 |
| **账号体系** | JWT 鉴权、图形/邮箱验证码、注册 / 登录 / 改密、管理员升级。 |
| **社区** | 发帖 / 评论 / 点赞 / 收藏 / 举报 / 陪审团 / 声誉日志 / 拉黑。 |
| **后台管理** | 用户列表 / 积分调整 / 封禁 / 状态切换、社区审查、系统配置、审计日志。 |

---

## 🏗️ 项目结构

```
population_economy_platform/
├── backend/
│   ├── app/                      # Python 业务包(单一事实源)
│   │   ├── config.py             # 统一配置:路径、常量、机器学习特征列表
│   │   ├── main.py               # FastAPI 入口:挂载全部路由 + 初始化数据库 + 静态文件
│   │   ├── routers/              # 按领域拆分的 API 路由
│   │   │   ├── population.py     # /api/population、/api/locations、/api/ranking …
│   │   │   ├── predict.py        # /api/countries、/api/train、/api/predict、/api/shap
│   │   │   ├── economy.py        # /api/economy/*
│   │   │   ├── three_d.py        # /api/3d/data
│   │   │   ├── tiles.py          # /tiles/cog/tiles/{z}/{x}/{y}
│   │   │   ├── auth.py           # 注册/登录/验证码/重置密码/令牌刷新
│   │   │   ├── user_predict.py   # 用户自定义特征的预测 UI
│   │   │   ├── community.py      # 发帖/评论/点赞/收藏/举报/陪审团等社区功能
│   │   │   ├── admin.py          # 用户管理(信用/封禁/状态)
│   │   │   ├── admin_community.py # 社区审查(举报、删帖、声誉、陪审团审核)
│   │   │   └── analytics.py      # 访问/行为统计
│   │   ├── services/             # 领域逻辑(与 HTTP 解耦)
│   │   │   ├── predict/          # data_loader、feature_engineering、model_trainer、shap
│   │   │   ├── economy/          # data_loader、forecast
│   │   │   ├── auth_service.py   # JWT/验证码/邮件/登录失败限流
│   │   │   └── community/        # 内容发布、声誉、举报、陪审团投票
│   │   ├── models/               # SQLAlchemy ORM 模型(auth、community)
│   │   ├── schemas/              # Pydantic 请求/响应 schema
│   │   ├── database.py           # SQLAlchemy 引擎 / Session
│   │   ├── access_log.py         # 请求审计日志(SQLite)
│   │   ├── dependencies.py       # FastAPI 依赖项(鉴权、限流、分页)
│   │   └── utils/                # 响应结构、异常、安全工具(令牌校验)
│   ├── data/                     # 数据集(见下方「数据来源与完整性」)
│   ├── model_cache/              # 训练好的 XGBoost 模型(可再生,gitignore)
│   ├── outputs/                  # 预测产物(可再生,gitignore)
│   ├── test_results/             # 性能测试报告(可再生,gitignore)
│   ├── logs/                     # 运行日志(gitignore)
│   └── scripts/                  # 数据准备 / 性能测试脚本
│       ├── download_economy.py
│       ├── clean_economic_data.py
│       ├── prepare_three_d_data.py
│       ├── generate_performance_chart.py
│       └── run_performance_tests.py
├── frontend/
│   ├── index.html                # 人口趋势看板
│   ├── prediction.html           # 多模型人口预测页
│   ├── economic_prediction.html  # XGBoost 经济预测 + SHAP
│   ├── user_prediction.html      # 用户自定义特征预测 UI
│   ├── population_density_map.html
│   ├── three_d_trend.html        # 三维曲面可视化
│   ├── global_comparison.html    # 全球数据对比
│   ├── hub.html                  # 已登录用户主页(最近帖子 / 我的记录)
│   ├── login.html / register.html / profile.html # 账号体系页面
│   ├── css/  js/  img/           # 静态资源
│   └── js/
│       ├── config.js             # 统一 API.BASE 配置(禁止硬编码主机)
│       ├── utils.js              # 共享工具函数(matchLocation / polyfit / formatNumber…)
│       └── lib/                  # 第三方:plotly、axios、globe.gl、leaflet
├── LICENSE                       # MIT License(GitHub 初始化模板)
├── requirements.txt              # Python 依赖
├── start-tunnel.bat / .ps1       # 启动 cloudflared 隧道
├── 启动服务.bat                   # 一键启动后端(Windows 右键管理员运行)
├── .env.example                  # 环境变量模板(复制为 .env 后填入真实值)
└── .gitignore
```

### 设计原则

- **单端口 / 同源** — FastAPI 同时提供 API 与前端静态文件,从根本上消除跨域问题。
- **统一配置** — 任何路径、常量、特征定义都集中在 [`backend/app/config.py`](backend/app/config.py)。
  老模块通过同文件中的别名导出即可使用,不做重复定义。
- **规范的 Python 包** — 使用 `__init__.py` 和绝对 `app.*` 导入,替代历史上的 `sys.path` 技巧。
- **前端共享工具** — `polyfit`、`expFit`、`evaluateModel`、`matchLocation`、`formatNumber`、
  `COLUMN_LABEL_MAP` 全部放在 [`frontend/js/utils.js`](frontend/js/utils.js),各页面直接 import 式引用。
- **密钥 / 凭据零入库** — `JWT_SECRET_KEY`、SMTP 账号、管理员邮箱密码等敏感值必须写入
  **本地 `.env` 文件(gitignore)**,config.py 通过 `python-dotenv` + `os.environ.get()` 读取,
  真实凭据绝不进入 git 提交。

---

## 🚀 快速上手

### 1. 创建虚拟环境并安装依赖

```powershell
cd population_economy_platform
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. 配置本地密钥与凭据

```powershell
copy .env.example .env
# 编辑 .env,至少填入:
#   JWT_SECRET_KEY  (推荐 python -c "import secrets; print(secrets.token_urlsafe(48))")
#   ADMIN_EMAIL / ADMIN_PASSWORD  (首次 init_db 会自动预置管理员账号)
#   SMTP_USER / SMTP_PASSWORD     (如需发送邮件验证码)
```

> `.env` 文件被 `.gitignore` 忽略,不会上传到 GitHub。项目根 `.env` 会在
> [`backend/app/config.py`](backend/app/config.py) 中通过 `python-dotenv` 自动加载。

### 3. 获取人口密度 COG 栅格(可选,仅使用密度地图时需要)

~270 MB 的云优化 GeoTIFF 已被 gitignore。未放置时,地图页面仍可加载,仅瓦片为透明。
按 [`backend/app/config.py`](backend/app/config.py) 中 `TIF_FILES` 定义命名,放在:

```
backend/data/population_map/
├── chn_pd_2020_1km.tif
├── usa_pd_2020_1km.tif
├── rus_pd_2020_1km.tif
├── gbr_pd_2020_1km.tif
└── fra_pd_2020_1km.tif
```

### 4. 启动服务

```powershell
cd backend
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

打开 <http://127.0.0.1:8000/> 即可看到人口趋势看板(首页 `frontend/index.html`)。

> Windows 用户可直接双击根目录的 **`启动服务.bat`**(推荐以管理员身份运行)一键拉起 Uvicorn。

---

## 📡 API 总览

| 方法 | 路径 | 说明 |
|------|------|------|
| GET  | `/api/locations`               | 所有人口位置列表(国家 + 聚合地区) |
| GET  | `/api/population`              | 指定位置的人口时间序列 |
| GET  | `/api/ranking`                 | 指定年份的人口排名 |
| GET  | `/api/attribute-series`        | 通用指标时间序列(例:`TPopulation1July`) |
| GET  | `/api/indicators`              | 人口指标(CBR、CDR、TFR、LEx 等) |
| GET  | `/api/globe-data`              | 3-D 地球视图的聚合数据 |
| GET  | `/api/countries`               | 机器学习预测可用国家 |
| POST | `/api/train`                   | 为指定位置训练 XGBoost 模型 |
| POST | `/api/predict`                 | 使用缓存模型做人口预测 |
| GET  | `/api/shap`                    | SHAP 特征贡献分析 |
| GET  | `/api/economy/countries`       | 有经济数据的国家 |
| GET  | `/api/economy/country-indicators` | 国家经济指标时间序列 |
| GET  | `/api/economy/trend`           | 经济趋势聚合数据 |
| GET  | `/api/economy/summary`         | 经济摘要统计 |
| GET  | `/api/economy/forecast`        | 经济预测 |
| GET  | `/api/3d/data`                 | 3-D 曲面(GDP × 人口 × 年份)数据集 |
| GET  | `/tiles/cog/tiles/{z}/{x}/{y}` | 人口密度栅格瓦片(PNG) |
| GET  | `/download/{filename}`         | 下载生成的测试产物 |
| POST | `/api/v1/auth/register`        | 注册(含验证码) |
| POST | `/api/v1/auth/login`           | 登录(JWT) |
| POST | `/api/v1/auth/reset-password`  | 重置密码(邮箱验证码) |
| GET  | `/api/v1/auth/me`              | 当前登录用户信息 |
| GET  | `/api/v1/admin/user/list`      | 管理员:用户列表 |
| GET  | `/api/v1/community/posts`      | 社区帖子列表 / 发帖 |
| GET  | `/`                            | 前端首页(`index.html`) |

> 全部 URL 的前缀由 [`frontend/js/config.js`](frontend/js/config.js) 中的 `API.BASE` 统一控制(默认空字符串即同源)。

---

## 📊 数据来源与完整性

| 文件 | 来源 | 备注 |
|------|------|------|
| `population_medium.csv` | UN 世界人口展望(中方案) | 核心数据,**原始值单位为千** |
| `economic.csv`          | 世界银行(`wbgapi`) | 宽表,供预测服务使用 |
| `economy.csv`           | 世界银行              | 长表,供经济路由使用 |
| `economy_raw.csv`       | 世界银行              | 清洗前的原始表 |
| `economic_data.csv`     | 世界银行              | 预测服务备用中间表 |
| `three_d.json`          | 由 `scripts/prepare_three_d_data.py` 生成 | 三维曲面可视化数据集 |

### ⚠️ 人口规模常数

UN CSV 以「千」为单位存储人口。为了让 API 返回值、模型训练、预测推理全部使用「真实人口数」,
所有消费者都必须乘以 `POPULATION_SCALE = 1000`(定义在
[`backend/app/config.py`](backend/app/config.py))。这个缩放约定在所有模块中保持一致,
并已通过单元级路径保证。

---

## 🛠️ 常用脚本

```powershell
# 从世界银行 API 拉取最新经济数据
python backend/scripts/download_economy.py

# 清洗 / 归一化原始经济 CSV
python backend/scripts/clean_economic_data.py

# 重新生成 3-D 曲面 JSON 数据集
python backend/scripts/prepare_three_d_data.py

# 跑完整的 API 性能测试(需要服务器已经启动)
python backend/scripts/run_performance_tests.py

# 根据测试结果生成性能图表
python backend/scripts/generate_performance_chart.py
```

---

## 🧱 技术栈

| 层 | 技术 |
|----|------|
| 后端 | FastAPI、Uvicorn、Pydantic、pandas、NumPy、SciPy |
| 机器学习 | XGBoost、scikit-learn、SHAP、joblib |
| 地理栅格 | rio-tiler、Pillow、pycountry |
| 数据库 | SQLAlchemy(默认 SQLite:auth.db、access_log.db) |
| 鉴权安全 | `python-jose`(JWT)、bcrypt、passlib、aiosmtplib(邮件验证码)、python-dotenv(.env) |
| 前端 | 原生 JS + Plotly.js + ECharts-GL + globe.gl + Axios + Leaflet |
| 数据 | UN 世界人口展望、世界银行 API(`wbgapi`) |

---

## 🔒 安全说明(公开仓库必读)

1. 真实凭据(JWT、SMTP、管理员账号密码等)只存在于你本地被 `.gitignore` 忽略的 `.env` 文件中,
   **绝不应该出现在 git 提交里**。
2. `backend/data/*.db`(用户库 `auth.db`、访问日志 `access_log.db`)也被 gitignore 忽略,
   不会上传到 GitHub。如要迁移部署,请按 `.env` 示例重新初始化数据库。
3. 若 PAT 令牌不再使用,到 <https://github.com/settings/tokens> 手动撤销,更稳妥。

---

## 📝 License

MIT License — 详见仓库根目录 [LICENSE](LICENSE)。

> 数据版权归原发布机构(联合国、世界银行)所有,本项目仅用于数据分析/可视化学习与科研演示。
