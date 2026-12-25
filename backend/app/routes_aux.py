# -*- coding: utf-8 -*-
"""运维探针与前端托管路由。

包含三类不属于业务域的内容：

1. **健康探针**：``/healthz``（存活）、``/readyz``（依赖就绪）、``/metrics``；
2. **零散路由**：``/``（门户首页）、``/favicon.ico``、``/download/{filename}``；
3. **静态挂载**：``/uploads`` 与前端根目录（必须最后挂载，避免遮蔽 API）。

挂载顺序由 ``mount_static`` 提供，``app.main`` 必须在全部 ``include_router``
之后调用它。
"""

from __future__ import annotations

import logging
import os
import shutil

from fastapi import APIRouter, FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from app.access_log import ACCESS_LOG_DB_PATH
from app.config import DATA_DIR, FRONTEND_DIR, TEST_RESULTS_DIR
from app.database import AUTH_DB_PATH, engine
from app.observability import metrics
from app.schemas.health import HealthResponse, ReadinessResponse
from app.settings import get_settings
from app.utils.files import safe_join

logger = logging.getLogger(__name__)
settings = get_settings()

router = APIRouter()

# 上传文件目录：backend/uploads/community/
UPLOAD_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "uploads", "community")


# --------------------------------------------------------------------------- #
# 健康探针
# --------------------------------------------------------------------------- #
def _check_db() -> tuple[bool, str]:
    """SQLite 可用性：执行一次 ``SELECT 1``。"""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True, "ok"
    except Exception as exc:
        return False, f"error:{type(exc).__name__}"


def _check_disk() -> tuple[bool, str]:
    """数据目录可用空间是否高于阈值（``DISK_MIN_FREE_MB``）。"""
    try:
        free_mb = shutil.disk_usage(DATA_DIR).free // (1024 * 1024)
    except Exception as exc:
        return False, f"error:{type(exc).__name__}"
    if free_mb < settings.disk_min_free_mb:
        return False, f"low({free_mb}MB)"
    return True, f"ok({free_mb}MB)"


def _check_redis() -> tuple[bool, str]:
    """Redis 连通性；未配置时视为通过（降级为进程内限流）。"""
    if not settings.redis_url:
        return True, "disabled"
    try:
        import redis  # 延迟导入：未启用 Redis 时不引入依赖

        client = redis.Redis.from_url(settings.redis_url, socket_timeout=1.0)
        client.ping()
        return True, "ok"
    except Exception as exc:
        return False, f"error:{type(exc).__name__}"


@router.get("/healthz", response_model=HealthResponse, include_in_schema=False)
async def healthz() -> HealthResponse:
    """存活探针：进程可响应即 200，不检查依赖。"""
    return HealthResponse(status="ok")


@router.get("/readyz", response_model=ReadinessResponse, include_in_schema=False)
async def readyz() -> Response:
    """就绪探针：数据库 / 磁盘 / Redis 全部通过才返回 200，否则 503。"""
    checks: dict[str, str] = {}
    all_ok = True
    for name, probe in (("db", _check_db), ("disk", _check_disk), ("redis", _check_redis)):
        passed, detail = probe()
        checks[name] = detail
        all_ok = all_ok and passed
    metrics.set_gauge("app_ready", 1 if all_ok else 0, help_text="就绪状态（1=就绪）")
    return JSONResponse(
        status_code=200 if all_ok else 503,
        content={"status": "ok" if all_ok else "degraded", "checks": checks},
    )


def _refresh_capacity_metrics() -> None:
    """抓取前刷新容量类 gauge 与就绪状态（供 ADR-001 触发器告警）。

    放在 ``/metrics`` 里刷新而不是依赖外部定时任务：Prometheus 每次抓取都会
    更新最新值，避免指标长期陈旧导致告警失效。三项检查均为轻量操作
    （``SELECT 1``、磁盘 stat、可选 Redis ping）。
    """
    try:
        usage = shutil.disk_usage(DATA_DIR)
        metrics.set_gauge("disk_free_bytes", float(usage.free), help_text="数据盘可用字节数")
        metrics.set_gauge(
            "disk_free_ratio",
            round(usage.free / usage.total, 4) if usage.total else 0.0,
            help_text="数据盘可用空间占比（0-1）",
        )
    except OSError as exc:
        # 容量指标仅用于告警，读取失败不影响 /metrics 其余内容
        logger.warning("刷新磁盘容量指标失败: %s", exc)

    for name, db_path, help_text in (
        ("auth_db_bytes", AUTH_DB_PATH, "auth.db 文件体积（字节）"),
        ("access_log_db_bytes", ACCESS_LOG_DB_PATH, "access_log.db 文件体积（字节）"),
    ):
        try:
            metrics.set_gauge(name, float(os.path.getsize(db_path)), help_text=help_text)
        except OSError:
            metrics.set_gauge(name, 0.0, help_text=help_text)

    ready = all(probe()[0] for probe in (_check_db, _check_disk, _check_redis))
    metrics.set_gauge("app_ready", 1 if ready else 0, help_text="就绪状态（1=就绪）")


@router.get("/metrics", include_in_schema=False)
async def prometheus_metrics() -> Response:
    """Prometheus 文本格式指标导出。"""
    if not settings.metrics_enabled:
        raise HTTPException(status_code=404, detail="指标未启用")
    _refresh_capacity_metrics()
    return Response(metrics.render(), media_type="text/plain; version=0.0.4; charset=utf-8")


# --------------------------------------------------------------------------- #
# 零散路由
# --------------------------------------------------------------------------- #
@router.get("/", response_class=Response)
async def serve_hub() -> Response:
    """门户首页：直接返回 ``frontend/hub.html``（同源托管，避免跨域）。"""
    hub_path = os.path.join(FRONTEND_DIR, "hub.html")
    if not os.path.exists(hub_path):
        raise HTTPException(status_code=404, detail="hub.html not found")
    with open(hub_path, "r", encoding="utf-8") as f:
        html = f.read()
    return Response(content=html, media_type="text/html")


@router.get("/favicon.ico", response_class=Response)
async def favicon() -> Response:
    """内联 SVG 站点图标，省去一次静态文件读取。"""
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
        '<circle cx="50" cy="50" r="45" fill="#3498db"/>'
        '<text x="50" y="65" font-size="40" text-anchor="middle" fill="white">🌍</text>'
        "</svg>"
    )
    return Response(content=svg, media_type="image/svg+xml")


@router.get("/download/{filename}")
async def download_file(filename: str) -> FileResponse:
    """下载 ``test_results/`` 下的图表与报告产物。

    文件名经 ``safe_join`` 归一化并限制在 ``TEST_RESULTS_DIR`` 内，阻断
    ``../``、``..\\``、绝对路径与符号链接逃逸（任意文件读取）。
    """
    try:
        file_path = safe_join(TEST_RESULTS_DIR, filename)
    except ValueError:
        raise HTTPException(status_code=404, detail="文件不存在")
    if not file_path.is_file():
        raise HTTPException(status_code=404, detail="文件不存在")
    return FileResponse(str(file_path), media_type="application/octet-stream", filename=filename)


# --------------------------------------------------------------------------- #
# 静态挂载（顺序敏感）
# --------------------------------------------------------------------------- #
def mount_static(app: FastAPI) -> None:
    """挂载上传目录与前端静态资源。

    **必须在所有路由注册完成后调用**：前端根挂载 ``/`` 是兜底路由，
    提前挂载会把尚未注册的 API 路径遮蔽成 404。
    """
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    app.mount("/uploads", StaticFiles(directory=os.path.dirname(UPLOAD_DIR)), name="uploads")
    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="static")
