# -*- coding: utf-8 -*-
"""FastAPI application entry point for the Population & Economic Data Analysis Platform.

This module wires every domain router (population, predict, economy, 3D, tiles, auth)
into a single application served on one port (8000). The frontend static files
are served directly from ``/`` so that all pages share the same origin as the
API — no CORS, no second port.

Run from the ``backend/`` directory::

    uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
"""

import os
import copy
import json
import logging
import re
import time

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.openapi.utils import get_openapi
from fastapi.responses import FileResponse, Response, JSONResponse
from fastapi.routing import APIRoute
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from app.config import FRONTEND_DIR, TEST_RESULTS_DIR, HOST, PORT
from app.routers import population, predict, economy, tiles, three_d, auth
from app.routers import user_predict as user_predict_router
from app.routers import admin as admin_router
from app.routers import analytics as analytics_router
from app.routers import community as community_router
from app.routers import admin_community as admin_community_router
from app.routers import ai_agent as ai_agent_router
from app.routers import download as download_router
from app.routers import weather as weather_router
from app.routers import geo as geo_router
from app.routers import data_update as data_update_router
from app.routers import lab as lab_router
from app.routers import user_content as user_content_router
from app.database import init_db
from app.access_log import init_access_db, log_request, _client_ip
from app.dependencies import get_current_user, get_admin_user, rate_limit
from app.schemas.common import (
    ApiResponse,
    ErrorResponse,
    FieldError,
    ValidationErrorResponse,
)
from app.utils.exceptions import AuthException
from app.utils.files import safe_join
from app.utils.response import error_response
from app.utils.security import decode_token
from app.database import SessionLocal
from app.models.auth import TokenBlacklist

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="人口与经济数据分析平台", version="1.1.0")

# Same-origin frontend serving makes CORS unnecessary in production, but the
# middleware is kept so dev servers / external tools are not blocked.
# NOTE: allow_credentials must stay False while allow_origins is "*" — browsers
# reject wildcard+credentials and Starlette would otherwise echo any Origin,
# which is an anti-pattern. Auth here uses the JWT Bearer header (not cookies),
# so disabling credentialed CORS is safe.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# GZip compression: cuts JS/CSS/JSON transfer size by roughly 60-70 percent
# (e.g. echarts.min.js ~1MB -> ~330KB over the wire).
app.add_middleware(GZipMiddleware, minimum_size=1024)

# Long-lived cache headers for immutable third-party/asset files. Browsers then
# serve them from disk cache without even a 304 round-trip on repeat visits.
_CACHE_PREFIXES = ("/vendor/", "/js/lib/", "/img/", "/webfonts/")


@app.middleware("http")
async def static_cache_middleware(request: Request, call_next):
    response = await call_next(request)
    path = request.url.path
    if path.startswith(_CACHE_PREFIXES):
        # Immutable assets: cache hard for a day, no revalidation.
        response.headers.setdefault("Cache-Control", "public, max-age=86400")
    elif path == "/" or path.endswith(".html") or path.startswith(("/js/", "/css/")):
        # HTML pages and app-specific JS/CSS must revalidate every load so
        # frontend fixes reach users immediately instead of being masked by
        # a stale disk-cached file. 304s keep this cheap. Vendor libs under
        # /js/lib/ are covered by _CACHE_PREFIXES above and stay long-cached.
        response.headers["Cache-Control"] = "no-cache"
    return response


# --------------------------------------------------------------------------- #
# Security headers — 基础防护（点击劫持 / MIME 嗅探 / 降级 / 越权引用）。
# CSP 现阶段仍需 'unsafe-inline'（页面存在内联样式与事件）与 'unsafe-eval'
# （可视化库动态求值），后续随前端构建改为 nonce/hash 逐步收紧。
# --------------------------------------------------------------------------- #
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


@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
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
# Access logging middleware — records every request to access_log.db.
# Skipped for: /favicon.ico and paths that start with "/_/" (reserved).
# Errors are swallowed so analytics never breaks the user request.
# --------------------------------------------------------------------------- #
_PATH_SKIP_PREFIXES = ("/favicon.ico", "/_/",)
_EXT_SKIP = (
    ".png", ".jpg", ".jpeg", ".gif", ".svg", ".ico", ".webp",
    ".css", ".js", ".map", ".woff", ".woff2", ".ttf", ".eot",
    ".mp4", ".mp3", ".ogg", ".wav",
)


def _should_record(path: str) -> bool:
    if any(path.startswith(p) for p in _PATH_SKIP_PREFIXES):
        return False
    if any(path.endswith(ext) or ext + "?" in path for ext in _EXT_SKIP):
        return False
    return True


def _extract_uid_from_headers(request: Request) -> int | None:
    """Cheap best-effort JWT uid lookup (no DB call unless necessary)."""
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
    except Exception:
        return None
    # Expensive check: blacklist & token version
    try:
        with SessionLocal() as db:
            if jti and db.query(TokenBlacklist).filter(TokenBlacklist.jti == jti).first():
                return None
            from app.models.auth import User as _U
            u = db.query(_U).filter(_U.uid == uid).first()
            if u is None or u.status == 0:
                return None
            tv = payload.get("token_version", -1)
            if u.token_version != tv:
                return None
    except Exception:
        return None
    return uid


@app.middleware("http")
async def access_log_middleware(request: Request, call_next):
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
            if _should_record(path):
                latency_ms = int((time.perf_counter() - t0) * 1000)
                log_request(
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
# Global exception handlers
# --------------------------------------------------------------------------- #

@app.exception_handler(AuthException)
async def auth_exception_handler(request: Request, exc: AuthException):
    """Handle AuthException and return unified JSON response."""
    return JSONResponse(
        status_code=exc.code,
        content=error_response(
            msg=exc.msg,
            code=exc.code,
            data=exc.data,
        ),
    )


@app.exception_handler(ValidationError)
async def validation_exception_handler(request: Request, exc: ValidationError):
    """Handle Pydantic validation errors and return unified JSON response."""
    errors = exc.errors()
    error_details = []
    for err in errors:
        loc = " -> ".join(str(l) for l in err["loc"])
        error_details.append({
            "field": loc,
            "message": err["msg"],
        })

    return JSONResponse(
        status_code=422,
        content=error_response(
            msg="参数校验失败",
            code=422,
            data=error_details,
        ),
    )


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    """Handle HTTPException and return unified JSON response."""
    return JSONResponse(
        status_code=exc.status_code,
        content=error_response(
            msg=exc.detail if isinstance(exc.detail, str) else str(exc.detail),
            code=exc.status_code,
        ),
    )


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """Catch-all exception handler for unhandled errors."""
    logger.exception("Unhandled exception: %s", str(exc))
    return JSONResponse(
        status_code=500,
        content=error_response(
            msg="服务器内部错误",
            code=500,
        ),
    )


# --------------------------------------------------------------------------- #
# Database initialization
# --------------------------------------------------------------------------- #

@app.on_event("startup")
async def startup_event():
    """Initialize database tables on application startup."""
    init_db()
    init_access_db()
    logger.info("Database initialized successfully.")


# --------------------------------------------------------------------------- #
# Routers
# --------------------------------------------------------------------------- #
# population & predict share the /api prefix (their paths are disjoint);
# economy is namespaced under /api/economy; 3D under /api/3d; tiles at root;
# auth and admin are namespaced under /api/v1 per the new spec.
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


# --------------------------------------------------------------------------- #
# Custom OpenAPI schema — surface the unified {code, msg, data} envelope
# in Swagger UI (/docs). Post-processes the auto-generated schema only;
# runtime serialization is untouched. See docs/API_RESPONSE_FORMAT.md.
# --------------------------------------------------------------------------- #
# JSON endpoints that intentionally keep a non-envelope Pydantic contract.
_UNWRAPPED_JSON_PATHS = {
    "/api/population",
    "/api/ranking",
    "/api/attribute-series",
}
# Binary streams — their 200 response is not application/json.
_BINARY_PATHS = {
    "/api/v1/download/image",
    "/api/v1/download/pdf",
}
_BINARY_PREFIXES = ("/tiles/",)
# path -> (media type, description) for correcting the OpenAPI body of
# binary endpoints (FastAPI otherwise labels raw Response/StreamingResponse
# returns as application/json).
_BINARY_CONTENT = {
    "/api/v1/download/image": ("image/png", "图片文件流(PNG/JPEG)"),
    "/api/v1/download/pdf": ("application/pdf", "PDF 文件流"),
}
_HTTP_METHODS = ("get", "post", "put", "delete", "patch")

_ENVELOPE_SCHEMA = ApiResponse.model_json_schema()
_ENVELOPE_SCHEMA.pop("$defs", None)


def _iter_dep_calls(dependant) -> set:
    """Collect every dependency callable attached to an APIRoute."""
    calls = set()

    def walk(dep):
        call = getattr(dep, "call", None)
        if call is not None:
            calls.add(call)
        for sub in getattr(dep, "dependencies", []):
            walk(sub)

    walk(dependant)
    return calls


def _register_model_schema(components_schemas: dict, model, name: str | None = None) -> str:
    """Register a Pydantic model under components/schemas.

    Hoists ``$defs`` (e.g. nested FieldError) into components and rewrites
    local ``#/$defs/X`` refs to ``#/components/schemas/X``.
    """
    schema = model.model_json_schema()
    for def_name, def_schema in schema.pop("$defs", {}).items():
        components_schemas.setdefault(def_name, def_schema)
    key = name or model.__name__
    rewritten = re.sub(
        r"#/\$defs/(\w+)",
        r"#/components/schemas/\1",
        json.dumps(schema, ensure_ascii=False),
    )
    components_schemas[key] = json.loads(rewritten)
    return key


def _wrap_success_schema(original_schema: dict) -> dict:
    """Embed an endpoint payload schema as the envelope's ``data`` field."""
    envelope = copy.deepcopy(_ENVELOPE_SCHEMA)
    envelope["description"] = "统一响应信封 {code, msg, data}"
    envelope["properties"]["data"] = original_schema
    return envelope


def custom_openapi():
    if app.openapi_schema:
        return app.openapi_schema

    schema = get_openapi(
        title=app.title,
        version=app.version,
        description=(
            "人口与经济数据分析平台 API。\n\n"
            "所有 JSON 接口统一返回 `{code, msg, data}` 信封,详见 "
            "docs/API_RESPONSE_FORMAT.md;二进制流与少数遗留 Pydantic 端点除外。"
        ),
        routes=app.routes,
    )

    components = schema.setdefault("components", {})
    schemas = components.setdefault("schemas", {})
    _register_model_schema(schemas, ErrorResponse)
    _register_model_schema(schemas, FieldError)
    _register_model_schema(schemas, ValidationErrorResponse)

    # bearerAuth — enables the Swagger UI "Authorize" button for JWT.
    # FastAPI auto-generates an "HTTPBearer" scheme from the http_bearer
    # dependency; normalize the name so every operation references one scheme.
    security_schemes = components.setdefault("securitySchemes", {})
    security_schemes.pop("HTTPBearer", None)
    security_schemes["bearerAuth"] = {
        "type": "http",
        "scheme": "bearer",
        "bearerFormat": "JWT",
        "description": "JWT access token,通过 /api/v1/auth/login 获取。",
    }

    def _json_error(schema_name: str, description: str) -> dict:
        return {
            "description": description,
            "content": {
                "application/json": {
                    "schema": {"$ref": f"#/components/schemas/{schema_name}"}
                }
            },
        }

    # Reusable error responses under components/responses.
    components.setdefault("responses", {}).update({
        "Error401": _json_error("ErrorResponse", "未认证或令牌无效/过期"),
        "Error403": _json_error("ErrorResponse", "权限不足或账号被封禁"),
        "Error429": _json_error("ErrorResponse", "触发限流(验证码/登录/IP)"),
        "Error500": _json_error("ErrorResponse", "服务器内部错误"),
        "Error422": _json_error("ValidationErrorResponse", "请求参数校验失败"),
    })

    def _error_ref(code: str) -> dict:
        return {"$ref": f"#/components/responses/Error{code}"}

    for route in app.routes:
        if not isinstance(route, APIRoute):
            continue
        path = route.path
        path_item = schema["paths"].get(path)
        if not path_item:
            continue

        is_binary = path in _BINARY_PATHS or any(path.startswith(p) for p in _BINARY_PREFIXES)
        unwrapped = path in _UNWRAPPED_JSON_PATHS

        try:
            dep_calls = _iter_dep_calls(route.dependant)
        except Exception:
            dep_calls = set()
        needs_admin = get_admin_user in dep_calls
        needs_auth = needs_admin or get_current_user in dep_calls
        needs_rate = rate_limit in dep_calls

        for method in (m.lower() for m in route.methods if m.lower() in _HTTP_METHODS):
            operation = path_item.get(method)
            if not operation:
                continue
            responses = operation.setdefault("responses", {})
            ok = responses.get("200") or responses.get("201")

            # 1a) Binary streams: fix the documented media type/body.
            if is_binary and ok:
                if path in _BINARY_CONTENT:
                    media_type, desc = _BINARY_CONTENT[path]
                else:
                    media_type, desc = ("image/png", "PNG 地图瓦片")
                ok["description"] = desc
                ok["content"] = {
                    media_type: {"schema": {"type": "string", "format": "binary"}}
                }
            # 1b) JSON APIs: wrap the success schema into the envelope.
            elif ok and path.startswith("/api/") and not unwrapped:
                media = ok.get("content", {}).get("application/json")
                if media and isinstance(media.get("schema"), dict):
                    media["schema"] = _wrap_success_schema(media["schema"])

            # 2) Normalize FastAPI's auto-generated 422 to the unified envelope.
            if "422" in responses:
                responses["422"] = _error_ref("422")

            # 3) Normalize the auto HTTPBearer security requirement.
            security = operation.get("security")
            if security and any("HTTPBearer" in req for req in security):
                operation["security"] = [
                    ({"bearerAuth": []} if "HTTPBearer" in req else req)
                    for req in security
                ]

            # 4) Auth / rate-limit / server errors based on real dependencies.
            if needs_auth:
                responses.setdefault("401", _error_ref("401"))
                operation.setdefault("security", [{"bearerAuth": []}])
            if needs_admin:
                responses.setdefault("403", _error_ref("403"))
            if needs_rate:
                responses.setdefault("429", _error_ref("429"))
            responses.setdefault("500", _error_ref("500"))

    app.openapi_schema = schema
    return schema


app.openapi = custom_openapi


# --------------------------------------------------------------------------- #
# Auxiliary routes (must be registered before the catch-all StaticFiles mount)
# --------------------------------------------------------------------------- #
@app.get("/", response_class=Response)
async def serve_hub():
    """Serve the main hub/portal page as the landing page."""
    hub_path = os.path.join(FRONTEND_DIR, "hub.html")
    if not os.path.exists(hub_path):
        raise HTTPException(status_code=404, detail="hub.html not found")
    with open(hub_path, "r", encoding="utf-8") as f:
        html = f.read()
    return Response(content=html, media_type="text/html")


@app.get("/favicon.ico", response_class=Response)
async def favicon():
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
        '<circle cx="50" cy="50" r="45" fill="#3498db"/>'
        '<text x="50" y="65" font-size="40" text-anchor="middle" fill="white">🌍</text>'
        '</svg>'
    )
    return Response(content=svg, media_type="image/svg+xml")


@app.get("/download/{filename}")
async def download_file(filename: str):
    """Serve generated test-result artifacts (charts, reports) from test_results/.

    文件名经 ``safe_join`` 归一化并限制在 TEST_RESULTS_DIR 内，阻断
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
# Uploaded files — served from backend/uploads/community/ directory
# --------------------------------------------------------------------------- #
UPLOAD_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "uploads", "community")
os.makedirs(UPLOAD_DIR, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=os.path.dirname(UPLOAD_DIR)), name="uploads")


# --------------------------------------------------------------------------- #
# Frontend static files — mounted last so it never shadows API routes.
# html=True serves index.html for "/" and directory requests.
# --------------------------------------------------------------------------- #
app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="static")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host=HOST, port=PORT, reload=True)
