# -*- coding: utf-8 -*-
"""Unified JSON response envelope for the platform.

Every JSON endpoint MUST return either ``success_response(...)`` or
``error_response(...)`` so that clients always receive the same three-field
envelope::

    {
        "code": 200,            # int, mirrors the HTTP status code
        "msg":  "success",      # str, human-readable (Chinese for business errors)
        "data": { ... }         # any JSON value, or null
    }

The envelope is also documented at ``docs/API_RESPONSE_FORMAT.md`` and
surfaced in Swagger UI (``/docs``) via the custom OpenAPI generator in
``app.main.custom_openapi``.

Success
-------
Return the helper result directly from the path operation::

    from app.utils.response import success_response

    @router.get("/countries")
    async def list_countries():
        return success_response(data={"countries": [...]})

    # -> {"code": 200, "msg": "success", "data": {"countries": [...]}}

Errors
------
Do **not** build error envelopes by hand. Raise one of the exceptions below;
the global handlers in ``app.main`` convert them into ``error_response``:

* ``AuthException`` (business/auth errors, use ``raise_error(ErrorCode.X)``
  from ``app.utils.exceptions``) — code/msg come from the exception.
* ``HTTPException`` — ``status_code`` becomes ``code``, ``detail`` becomes
  ``msg``.
* Pydantic ``ValidationError`` — HTTP 422, ``data`` is a list of
  ``{"field": "...", "message": "..."}``.
* Any other ``Exception`` — HTTP 500 with msg ``"服务器内部错误"``.

Error codes currently used (see ``ErrorCode`` for the full list):

    400  参数/验证码/密钥/格式错误
    401  未登录 / 令牌无效或过期
    403  账号封禁 / 权限不足
    404  账号或资源不存在
    409  资源冲突（如邮箱已注册）
    422  请求体/查询参数校验失败
    429  限流：验证码发送过频 / 登录锁定 / IP 限流
    500  服务器内部错误（兜底）
    502  上游服务失败（如 SMTP 邮件发送失败）

Endpoints that MUST NOT use the envelope
----------------------------------------
The envelope is for JSON APIs only. Leave these untouched:

* Binary streams: ``GET /tiles/cog/tiles/{z}/{x}/{y}`` (image/png),
  ``POST /api/v1/download/image`` and ``POST /api/v1/download/pdf``.
* Legacy endpoints declared with a Pydantic ``response_model``:
  ``GET /api/population``, ``GET /api/ranking``,
  ``GET /api/attribute-series`` — changing their shape would break the
  published OpenAPI schema and existing consumers.

Frontend consumption
--------------------
Axios places the HTTP body in ``response.data``, so the payload is one level
deeper than before the migration::

    const { data: body } = await axios.get('/api/locations');
    if (body.code !== 200) throw new Error(body.msg);
    const locations = body.data.locations;   // <- envelope payload

With native fetch::

    const body = await fetch('/api/locations').then(r => r.json());
    const locations = body.data.locations;
"""

from typing import Any, Dict, Optional


def success_response(
    data: Any = None,
    msg: str = "success",
    code: int = 200,
) -> Dict[str, Any]:
    """Build a standardized success envelope.

    Args:
        data: Response payload — any JSON-serializable value (dict, list,
            Pydantic model, scalar, or ``None``).
        msg: Human-readable success message; defaults to ``"success"``.
        code: HTTP-compatible status code; defaults to ``200``.

    Returns:
        ``{"code": code, "msg": msg, "data": data}``.
    """
    return {
        "code": code,
        "msg": msg,
        "data": data,
    }


def error_response(
    msg: str = "error",
    code: int = 400,
    data: Optional[Any] = None,
) -> Dict[str, Any]:
    """Build a standardized error envelope.

    Prefer raising an exception (``AuthException`` / ``HTTPException``) over
    calling this helper directly; the global exception handlers call it for
    you. It is exposed for handlers and edge cases that need a raw dict.

    Args:
        msg: Human-readable error message (Chinese for business errors).
        code: HTTP-compatible error code (400/401/403/404/409/422/429/500/502).
        data: Optional details, e.g. a list of field-level validation errors.

    Returns:
        ``{"code": code, "msg": msg, "data": data}``.
    """
    return {
        "code": code,
        "msg": msg,
        "data": data,
    }
