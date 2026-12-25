# -*- coding: utf-8 -*-
"""HTTP 中间件集中注册。

**注册顺序敏感**：Starlette 的 ``add_middleware`` 采用"后注册者在外层"的
构建方式，因此本模块的 ``register_middlewares`` 调用顺序决定了实际执行顺序
（由内到外）：

    业务路由
      → CORS
      → GZip
      → 静态资源缓存头 static_cache
      → 安全响应头 security_headers
      → 可观测性 observability（request_id + 指标）
      → 访问日志 access_log（最外层，覆盖全部耗时）

调整顺序会改变 ``X-Request-ID`` 的覆盖范围与访问日志的计时口径，
如需变更必须同步更新本节说明与 ``tests/test_observability.py``。
"""

from __future__ import annotations

import logging
import time
import uuid
from typing import Awaitable, Callable

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from starlette.responses import Response

from app.access_log import _client_ip, enqueue_request
from app.observability import record_request, request_id_var
from app.settings import get_settings

logger = logging.getLogger(__name__)

RequestResponseEndpoint = Callable[[Request], Awaitable[Response]]

settings = get_settings()

# --------------------------------------------------------------------------- #
# 静态资源缓存策略
# --------------------------------------------------------------------------- #
# 长期不变的第三方库 / 资产：浏览器直接走磁盘缓存，不再发 304 往返。
_CACHE_PREFIXES = ("/vendor/", "/js/lib/", "/img/", "/webfonts/")


async def static_cache_middleware(request: Request, call_next: RequestResponseEndpoint) -> Response:
    """为静态资源打缓存头：不可变资产长缓存，页面与业务 JS/CSS 强制校验。"""
    response = await call_next(request)
    path = request.url.path
    if path.startswith(_CACHE_PREFIXES):
        response.headers.setdefault("Cache-Control", "public, max-age=86400")
    elif path == "/" or path.endswith(".html") or path.startswith(("/js/", "/css/")):
        # HTML 与业务 JS/CSS 必须每次校验，避免前端修复被磁盘缓存掩盖；
        # 304 让校验成本保持极低。
        response.headers["Cache-Control"] = "no-cache"
    return response


# --------------------------------------------------------------------------- #
# 安全响应头
# --------------------------------------------------------------------------- #
# CSP 现阶段仍需 'unsafe-inline'（页面存在内联样式与事件）与 'unsafe-eval'
# （可视化库动态求值），后续随前端构建改为 nonce/hash 逐步收紧。
_CSP = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline' 'unsafe-eval' blob:; "
    "worker-src 'self' blob:; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; "
    "font-src 'self' data:; "
    "connect-src 'self'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "frame-ancestors 'none'"
)


async def security_headers_middleware(request: Request, call_next: RequestResponseEndpoint) -> Response:
    """补齐基础防护头：点击劫持 / MIME 嗅探 / 降级 / 越权引用。"""
    response = await call_next(request)
    headers = response.headers
    headers.setdefault("X-Content-Type-Options", "nosniff")
    headers.setdefault("X-Frame-Options", "DENY")
    headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    headers.setdefault("Permissions-Policy", "geolocation=(self), camera=(), microphone=()")
    headers.setdefault("Content-Security-Policy", _CSP)
    if request.url.scheme == "https":
        headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return response


# --------------------------------------------------------------------------- #
# 可观测性
# --------------------------------------------------------------------------- #
_METRICS_SKIP_PATHS = {"/metrics", "/healthz", "/readyz"}


async def observability_middleware(request: Request, call_next: RequestResponseEndpoint) -> Response:
    """注入 request_id 并采集请求指标。

    ``path`` 维度使用路由模板（如 ``/api/population``），避免真实路径中的
    uid、国家名等造成指标高基数。
    """
    rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
    token = request_id_var.set(rid)
    started = time.perf_counter()
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
        response.headers["X-Request-ID"] = rid
        return response
    finally:
        route = request.scope.get("route")
        path_template = getattr(route, "path", None) or "unmatched"
        if path_template not in _METRICS_SKIP_PATHS and settings.metrics_enabled:
            record_request(
                request.method,
                path_template,
                status_code,
                time.perf_counter() - started,
            )
        request_id_var.reset(token)


# --------------------------------------------------------------------------- #
# 访问日志
# --------------------------------------------------------------------------- #
_PATH_SKIP_PREFIXES = (
    "/favicon.ico",
    "/_/",
)
_EXT_SKIP = (
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".svg",
    ".ico",
    ".webp",
    ".css",
    ".js",
    ".map",
    ".woff",
    ".woff2",
    ".ttf",
    ".eot",
    ".mp4",
    ".mp3",
    ".ogg",
    ".wav",
)


def _should_record(path: str) -> bool:
    """判断该路径是否需要写入访问日志（静态资源与保留前缀跳过）。"""
    if any(path.startswith(p) for p in _PATH_SKIP_PREFIXES):
        return False
    if any(path.endswith(ext) or ext + "?" in path for ext in _EXT_SKIP):
        return False
    return True


def _extract_uid_from_headers(request: Request) -> int | None:
    """从 Authorization 头尽力解析 uid；令牌无效/过期/被封禁时返回 None。"""
    from app.utils.security import decode_token

    auth = request.headers.get("authorization") or ""
    if not auth.lower().startswith("bearer "):
        return None
    token = auth.split(None, 1)[1].strip()
    payload = decode_token(token)
    if not payload or payload.get("type") != "access":
        return None
    jti = payload.get("jti", "")
    uid_str = payload.get("sub")
    if not uid_str:
        return None
    try:
        uid = int(uid_str)
    except (TypeError, ValueError):
        return None
    # 较重的校验：黑名单与令牌版本
    try:
        from app.database import SessionLocal
        from app.models.auth import TokenBlacklist, User

        with SessionLocal() as db:
            if jti and db.query(TokenBlacklist).filter(TokenBlacklist.jti == jti).first():
                return None
            user = db.query(User).filter(User.uid == uid).first()
            if user is None or user.status == 0:
                return None
            if user.token_version != payload.get("token_version", -1):
                return None
    except Exception as exc:  # 访问日志不允许因鉴权查询失败而中断
        logger.debug("uid extraction from token failed: %s", exc)
        return None
    return uid


async def access_log_middleware(request: Request, call_next: RequestResponseEndpoint) -> Response:
    """记录每个请求到 access_log.db。

    异常一律吞掉：访问统计属于旁路能力，不得影响用户请求。
    """
    t0 = time.perf_counter()
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
        return response
    except Exception:
        status_code = 500
        raise
    finally:
        try:
            path = request.url.path or "/"
            if settings.access_log_enabled and _should_record(path):
                latency_ms = int((time.perf_counter() - t0) * 1000)
                enqueue_request(
                    ip=_client_ip(request),
                    method=request.method,
                    path=path,
                    status_code=status_code,
                    latency_ms=latency_ms,
                    user_agent=request.headers.get("user-agent"),
                    referer=request.headers.get("referer"),
                    uid=_extract_uid_from_headers(request),
                )
        except Exception:
            logger.warning("access_log middleware exception (ignored)", exc_info=True)


# --------------------------------------------------------------------------- #
# 统一注册入口
# --------------------------------------------------------------------------- #
def register_middlewares(app: FastAPI) -> None:
    """按固定顺序注册全部中间件（见模块文档的栈顺序说明）。"""
    # Same-origin frontend serving makes CORS unnecessary in production, but the
    # middleware is kept so dev servers / external tools are not blocked.
    # NOTE: allow_credentials must stay False while allow_origins is "*" —
    # browsers reject wildcard+credentials and Starlette would otherwise echo
    # any Origin. Auth uses the JWT Bearer header (not cookies), so disabling
    # credentialed CORS is safe.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    # GZip: 压缩 JS/CSS/JSON 传输体积约 60-70%。
    app.add_middleware(GZipMiddleware, minimum_size=1024)

    app.middleware("http")(static_cache_middleware)
    app.middleware("http")(security_headers_middleware)
    app.middleware("http")(observability_middleware)
    app.middleware("http")(access_log_middleware)
