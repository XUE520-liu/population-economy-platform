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
│   │   ├── main.py               # FastAPI 入口:挂载全部路由 + 全局异常处理 + 静态文件 + OpenAPI 信封定制
│   │   ├── routers/              # 按领域拆分的 API 路由
│   │   │   ├── population.py     # /api/population、/api/locations、/api/ranking …
│   │   │   ├── predict.py        # /api/countries、/api/train、/api/predict、/api/shap
│   │   │   ├── user_predict.py   # /api/user-predict/*(自定义特征预测)
│   │   │   ├── economy.py        # /api/economy/*
│   │   │   ├── three_d.py        # /api/3d/data
│   │   │   ├── tiles.py          # /tiles/cog/tiles/{z}/{x}/{y}
│   │   │   ├── weather.py        # /api/weather/*(和风天气代理)
│   │   │   ├── geo.py            # /api/geo/*(逆地理、国家城市、天气查询)
│   │   │   ├── auth.py           # 注册/登录/验证码/重置密码/令牌刷新
│   │   │   ├── community.py      # 发帖/评论/点赞/收藏/举报/陪审团等社区功能
│   │   │   ├── ai_agent.py       # /api/v1/ai/*(通义千问人口经济问答)
│   │   │   ├── download.py       # /api/v1/download/*(图片/PDF 下载 + 审计日志)
│   │   │   ├── admin.py          # 用户管理(信用/封禁/状态)
│   │   │   ├── admin_community.py # 社区审查(举报、删帖、声誉、陪审团审核)
│   │   │   └── analytics.py      # 访问/行为统计
│   │   ├── services/             # 领域逻辑(与 HTTP 解耦)
│   │   │   ├── predict/          # data_loader、feature_engineering、model_trainer、shap
│   │   │   ├── economy/          # data_loader、forecast
│   │   │   ├── auth_service.py   # JWT/验证码/邮件/登录失败限流
│   │   │   └── community/        # 内容发布、声誉、举报、陪审团投票
│   │   ├── models/               # SQLAlchemy ORM 模型(auth、community、download)
│   │   ├── schemas/              # Pydantic 请求 schema;common.py 为统一响应信封模型
│   │   ├── database.py           # SQLAlchemy 引擎 / Session
│   │   ├── access_log.py         # 请求审计日志(SQLite)
│   │   ├── dependencies.py       # FastAPI 依赖项(鉴权、限流、分页)
│   │   └── utils/                # response(统一信封)、exceptions、security、sensitive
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
│   ├── hub.html                  # 主页面(总控中心):导航 / 功能卡片 / 轮播 / 天气 / 资讯
│   ├── index.html                # 人口趋势看板
│   ├── prediction.html           # 多模型人口预测页
│   ├── economic_prediction.html  # XGBoost 经济预测 + SHAP
│   ├── user_prediction.html      # 用户自定义特征预测 UI
│   ├── population_density_map.html
│   ├── three_d_trend.html        # 三维曲面可视化
│   ├── global_comparison.html    # 全球数据对比
│   ├── community*.html           # 社区论坛(列表 / 帖子 / 编辑)
│   ├── ai_assistant.html         # AI 智能助手
│   ├── analytics.html            # 访问统计(管理员)
│   ├── admin_*.html              # 下载日志 / 举报工单管理(管理员)
│   ├── login.html / register.html / reset-password.html / profile.html # 账号体系页面
│   ├── css/  img/  vendor/       # 样式 / 图片 / 第三方静态资源
│   └── js/
│       ├── config.js             # 统一 API 路径配置(唯一事实源,禁止页面硬编码 /api)
│       ├── utils.js              # 共享工具 + 共享登录态(getAuth/setAuth/logoutLocal)
│       ├── ai_widget.js          # 全局 AI 悬浮助手
│       ├── download.js           # 图片 / PDF 下载封装
│       └── lib/                  # 第三方:plotly、axios、globe.gl、leaflet
├── LICENSE                       # MIT License(GitHub 初始化模板)
├── requirements.txt              # Python 依赖
├── start-tunnel.bat / .ps1       # 启动 cloudflared 隧道
├── 启动服务.bat                   # 一键启动后端(Windows 右键管理员运行)
├── .env.example                  # 环境变量模板(复制为 .env 后填入真实值)
├── docs/
│   ├── API_RESPONSE_FORMAT.md    # API 统一响应信封规范(开发者必读)
│   └── 功能使用说明/              # 21 篇功能级使用文档(00 总览 ~ 20 API 文档)
└── .gitignore
```

### 设计原则

- **单端口 / 同源** — FastAPI 同时提供 API 与前端静态文件,从根本上消除跨域问题。
- **统一配置** — 任何路径、常量、特征定义都集中在 [`backend/app/config.py`](backend/app/config.py)。
  老模块通过同文件中的别名导出即可使用,不做重复定义。
- **统一响应信封** — 所有 JSON 接口返回 `{code, msg, data}`,由
  [`app/utils/response.py`](backend/app/utils/response.py) 的 `success_response/error_response`
  构造,业务错误统一抛 `AuthException` / `HTTPException` 交由全局处理器转换;
  规范、错误码全表与例外清单见 [`docs/API_RESPONSE_FORMAT.md`](docs/API_RESPONSE_FORMAT.md)。
- **OpenAPI 即文档** — [`app/main.py`](backend/app/main.py) 的 `custom_openapi` 把每个
  JSON 端点的 200 响应包装为信封、按真实依赖标注 401/403/429/500,`/docs` 中可直接
  通过 Authorize 填入 JWT 调试;运行时序列化不受影响。
- **规范的 Python 包** — 使用 `__init__.py` 和绝对 `app.*` 导入,替代历史上的 `sys.path` 技巧。
- **前端单一 API 配置** — 所有接口路径集中在 [`frontend/js/config.js`](frontend/js/config.js)
  的 `API` 对象,页面禁止硬编码 `/api/...`。
- **前端共享工具与登录态** — `polyfit`、`expFit`、`evaluateModel`、`matchLocation`、
  `formatNumber`、`COLUMN_LABEL_MAP` 以及 `getAuth/setAuth/logoutLocal` 登录态函数
  全部放在 [`frontend/js/utils.js`](frontend/js/utils.js),各页面直接引用,不重复定义。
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

打开 <http://127.0.0.1:8000/> 即可看到主页面(总控中心,`frontend/hub.html`),
从功能卡片或顶部导航进入各功能页(人口趋势看板为 `index.html`)。

> Windows 用户可直接双击根目录的 **`启动服务.bat`**(推荐以管理员身份运行)一键拉起 Uvicorn。

---

## 📡 API 总览

> **统一响应信封**:除标注 ⚙️ 的端点外,所有 JSON 接口均返回
> `{"code": 200, "msg": "success", "data": ...}`,错误时 `code` 为对应 HTTP 状态码。
> 完整规范、错误码全表与例外说明见 [`docs/API_RESPONSE_FORMAT.md`](docs/API_RESPONSE_FORMAT.md);
> 交互式文档见 `/docs`(Swagger UI)与 `/redoc`。

**人口与预测**

| 方法 | 路径 | 说明 |
|------|------|------|
| GET  | `/api/locations`               | 所有人口位置列表(国家 + 聚合地区) |
| GET  | `/api/population` ⚙️          | 指定位置的人口时间序列(遗留 Pydantic 契约) |
| GET  | `/api/ranking` ⚙️             | 指定年份的人口排名(遗留 Pydantic 契约) |
| GET  | `/api/attribute-series` ⚙️    | 通用指标时间序列(遗留 Pydantic 契约) |
| GET  | `/api/indicators`              | 人口指标(CBR、CDR、TFR、LEx 等) |
| GET  | `/api/globe-data`              | 3-D 地球视图的聚合数据 |
| GET  | `/api/countries`               | 机器学习预测可用国家 |
| POST | `/api/train`                   | 为指定位置训练 XGBoost 模型 |
| POST | `/api/predict`                 | 使用缓存模型做人口预测 |
| GET  | `/api/shap`                    | SHAP 特征贡献分析 |
| GET/POST | `/api/user-predict/{locations,targets,indicators,train,forecast,sensitivity}` | 自定义特征预测 |
| GET  | `/api/economy/{countries,indicators,country-indicators,trend,summary,forecast}` | 经济指标与预测 |
| GET  | `/api/3d/data`                 | 3-D 曲面(GDP × 人口 × 年份)数据集 |

**天气与地理**

| 方法 | 路径 | 说明 |
|------|------|------|
| GET  | `/api/weather/all`             | 综合天气(空气质量/预报/预警/指数/天文),后端代理 |
| GET  | `/api/geo/reverse-geocode`     | 经纬度逆地理编码 |
| GET  | `/api/geo/ip-locate`           | IP 定位 |
| GET  | `/api/geo/{countries,country-cities,city-weather,country-weather}` | 国家城市与天气查询 |

**账号 / 社区 / 管理**(`/api/v1`)

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/v1/auth/{register,login,logout,token/refresh}` | 注册 / 登录 / 登出 / 刷新令牌 |
| GET  | `/api/v1/auth/me`              | 当前登录用户信息 |
| POST | `/api/v1/auth/{register/captcha,reset-password/captcha,reset-password,change-password,upgrade-admin}` | 验证码 / 改密 / 管理员升级 |
| GET/POST | `/api/v1/community/posts`、`/api/v1/community/posts/my` | 帖子列表 / 发帖 / 我的帖子 |
| GET/POST | `/api/v1/community/posts/{id}`、`/api/v1/community/comments`、`/api/v1/community/comments/{postId}` | 帖子详情与评论 |
| POST | `/api/v1/community/{like,bookmark,reports,upload-image,users/block,jury/apply}` | 互动 / 举报 / 图片上传 / 拉黑 / 陪审团申请 |
| GET  | `/api/v1/community/{bookmarks,notifications,users/me,users/me/reputation-log,users/me/blocked,jury/applications/me}` | 收藏 / 通知 / 个人资料 / 信誉 |
| PUT  | `/api/v1/community/notifications/{id}/read`、`/api/v1/community/notifications/read-all` | 通知已读 |
| POST | `/api/v1/community/reports/{reportId}/vote` | 陪审团投票 |
| GET/POST/PUT/DELETE | `/api/v1/admin/community/*` | 举报处理 / 删帖 / 声誉调整 / 陪审团审核 / 配置 / 审计日志 |
| GET  | `/api/v1/admin/user/list`、`/api/v1/admin/downloads`、`/api/v1/admin/downloads/stats` | 用户列表 / 下载日志 / 下载统计 |
| POST | `/api/v1/admin/{user/credit,user/status}` | 信用调整 / 封禁状态切换 |
| GET  | `/api/v1/analytics/*`          | 访问统计(PV/UV/热门页面) |
| POST | `/api/v1/ai/{chat,history}`、GET `/api/v1/ai/{config,health}` | AI 问答(通义千问,仅人口经济范围) |
| POST | `/api/v1/download/image` 🧊   | 图片下载流(登录,审计记录) |
| POST | `/api/v1/download/pdf` 🧊     | PDF 报告下载流(登录,审计记录) |

**静态与栅格**

| 方法 | 路径 | 说明 |
|------|------|------|
| GET  | `/tiles/cog/tiles/{z}/{x}/{y}` 🧊 | 人口密度栅格瓦片(image/png) |
| GET  | `/download/{filename}`         | 下载性能测试产物 |
| GET  | `/`                            | 主页面(总控中心 `hub.html`) |

> ⚙️ = 遗留 Pydantic `response_model` 端点,直接返回业务字段(无信封);🧊 = 二进制流,不使用信封。
>
> 全部 URL 集中维护在 [`frontend/js/config.js`](frontend/js/config.js) 的 `API` 对象中,
> 前缀由 `API.BASE` 控制(默认空字符串即同源),页面代码禁止硬编码 `/api/...`。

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
# 最后一部分测量 ADR-001 容量基线（20/100 并发只读接口 + SQLite 写入）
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
