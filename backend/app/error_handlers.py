# -*- coding: utf-8 -*-
"""全局异常处理器：把各类异常收敛为统一的 ``{code, msg, data}`` 信封。

处理矩阵（详见 ``docs/API_RESPONSE_FORMAT.md``）：

======================================  ======  ==========================================
异常                                     状态码  msg / data
======================================  ======  ==========================================
``AuthException``                        自带    业务错误码与文案，data 可选
``RequestValidationError``               422     参数校验失败 + 字段级错误列表
``ValidationError``（Pydantic 直抛）      422     同上
``StarletteHTTPException``               原样    detail 作为 msg（含 404 / 405 路由级错误）
``Exception``（兜底）                     500     服务器内部错误，异常仅落日志
======================================  ======  ==========================================

注意：``fastapi.HTTPException`` 继承自 ``StarletteHTTPException``，
Starlette 的异常查找会沿 MRO 回溯，因此注册基类即可同时覆盖两种情况，
无需重复注册。
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.utils.exceptions import AuthException
from app.utils.response import error_response

logger = logging.getLogger(__name__)


def _format_validation_errors(errors: list[dict[str, Any]]) -> list[dict[str, str]]:
    """把 Pydantic 错误列表压平为 ``[{field, message}]``。"""
    details: list[dict[str, str]] = []
    for err in errors:
        loc = " -> ".join(str(part) for part in err.get("loc", ()))
        details.append({"field": loc, "message": str(err.get("msg", ""))})
    return details


async def auth_exception_handler(request: Request, exc: AuthException) -> JSONResponse:
    """业务/鉴权异常 → 统一信封，HTTP 状态码取 ``exc.code``。"""
    return JSONResponse(
        status_code=exc.code,
        content=error_response(msg=exc.msg, code=exc.code, data=exc.data),
    )


async def request_validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """FastAPI 请求参数校验失败（查询串 / 请求体 / 路径参数）→ 422。"""
    return JSONResponse(
        status_code=422,
        content=error_response(
            msg="参数校验失败",
            code=422,
            data=_format_validation_errors(list(exc.errors())),
        ),
    )


async def pydantic_validation_exception_handler(request: Request, exc: ValidationError) -> JSONResponse:
    """业务代码内直接抛出的 Pydantic 校验错误 → 422。"""
    return JSONResponse(
        status_code=422,
        content=error_response(
            msg="参数校验失败",
            code=422,
            data=_format_validation_errors(list(exc.errors())),
        ),
    )


async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    """路由级 HTTP 错误（含框架抛出的 404 / 405）→ 统一信封。"""
    detail = exc.detail
    if not isinstance(detail, str):
        detail = str(detail)
    return JSONResponse(
        status_code=exc.status_code,
        content=error_response(msg=detail, code=exc.status_code),
        headers=getattr(exc, "headers", None),
    )


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """兜底：记录完整堆栈，对外只暴露固定文案，避免泄漏内部信息。"""
    logger.exception("Unhandled exception: %s", exc)
    return JSONResponse(
        status_code=500,
        content=error_response(msg="服务器内部错误", code=500),
    )


def register_exception_handlers(app: FastAPI) -> None:
    """注册全部全局异常处理器。"""
    app.add_exception_handler(AuthException, auth_exception_handler)
    app.add_exception_handler(RequestValidationError, request_validation_exception_handler)
    app.add_exception_handler(ValidationError, pydantic_validation_exception_handler)
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    app.add_exception_handler(Exception, unhandled_exception_handler)
