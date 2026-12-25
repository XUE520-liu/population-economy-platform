# -*- coding: utf-8 -*-
"""人口与经济数据分析平台 —— 应用装配入口。

本模块只做"装配"，不再承载实现细节：

===================  ============================================================
职责                 实现位置
===================  ============================================================
中间件栈             :mod:`app.middleware`（顺序敏感，见其模块文档）
全局异常处理器       :mod:`app.error_handlers`
OpenAPI 文档定制     :mod:`app.openapi_schema`
探针 / 静态托管      :mod:`app.routes_aux`
业务路由             :mod:`app.routers.*`
===================  ============================================================

同源托管：前端静态文件直接挂在 ``/``，与 API 共用 8000 端口，无需跨域。

本地启动（在 ``backend/`` 目录下执行）::

    python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
"""

from __future__ import annotations

import logging

from fastapi import FastAPI

from app import routes_aux
from app.access_log import init_access_db, start_retention_scheduler
from app.database import init_db
from app.error_handlers import register_exception_handlers
from app.middleware import register_middlewares
from app.observability import record_startup, setup_logging
from app.openapi_schema import install_openapi
from app.routers import (
    admin as admin_router,
    admin_community as admin_community_router,
    ai_agent as ai_agent_router,
    analytics as analytics_router,
    auth,
    community as community_router,
    data_update as data_update_router,
    download as download_router,
    economy,
    geo as geo_router,
    lab as lab_router,
    population,
    predict,
    three_d,
    tiles,
    user_content as user_content_router,
    user_predict as user_predict_router,
    weather as weather_router,
)
from app.settings import get_settings, validate_runtime

settings = get_settings()
setup_logging(settings.log_level, settings.log_json)
logger = logging.getLogger(__name__)

app = FastAPI(title="人口与经济数据分析平台", version="1.1.0")
record_startup(app.version)

register_middlewares(app)
register_exception_handlers(app)


# --------------------------------------------------------------------------- #
# 生命周期
# --------------------------------------------------------------------------- #
@app.on_event("startup")
async def startup_event() -> None:
    """启动期：先校验配置，再初始化业务库与访问日志库。"""
    validate_runtime(settings)
    init_db()
    init_access_db()
    # 配置了 ACCESS_LOG_RETENTION_DAYS>0 时才启动每日「归档 + 清理」任务
    start_retention_scheduler()
    logger.info("Database initialized successfully.")


# --------------------------------------------------------------------------- #
# 业务路由
# --------------------------------------------------------------------------- #
# population 与 predict 共用 /api 前缀（路径互不重叠）；economy 在 /api/economy；
# 3D 在 /api/3d；瓦片在根路径；auth 及后台管理统一在 /api/v1 下。
app.include_router(population.router, prefix="/api", tags=["population"])
app.include_router(predict.router, prefix="/api", tags=["predict"])
app.include_router(user_predict_router.router, prefix="/api/user-predict", tags=["user-predict"])
app.include_router(economy.router, prefix="/api/economy", tags=["economy"])
app.include_router(tiles.router, tags=["tiles"])
app.include_router(three_d.router, prefix="/api/3d", tags=["3d"])
app.include_router(auth.router, prefix="/api/v1", tags=["authentication"])
app.include_router(admin_router.router, prefix="/api/v1", tags=["admin"])
app.include_router(analytics_router.router, prefix="/api/v1", tags=["analytics"])
app.include_router(community_router.router, prefix="/api/v1", tags=["community"])
app.include_router(admin_community_router.router, prefix="/api/v1", tags=["admin-community"])
app.include_router(ai_agent_router.router, prefix="/api/v1", tags=["ai-agent"])
app.include_router(download_router.router, prefix="/api/v1", tags=["download"])
app.include_router(weather_router.router, prefix="/api/weather", tags=["weather"])
app.include_router(geo_router.router, prefix="/api/geo", tags=["geo"])
app.include_router(data_update_router.router, prefix="/api/v1", tags=["data-update"])
app.include_router(user_content_router.router, prefix="/api/v1", tags=["user-content"])
app.include_router(lab_router.router, prefix="/api/lab")

# 探针与零散路由（须在各业务路由之后、静态挂载之前）。
app.include_router(routes_aux.router)

# Swagger/Redoc 的 schema 后处理。
install_openapi(app)

# 静态挂载必须最后执行，否则会遮蔽未注册的 API 路径。
routes_aux.mount_static(app)


if __name__ == "__main__":
    import uvicorn

    from app.config import HOST, PORT

    uvicorn.run("app.main:app", host=HOST, port=PORT, reload=True)
