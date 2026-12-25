# -*- coding: utf-8 -*-
"""自定义 OpenAPI 文档生成。

在后处理阶段（而非运行期）修正 FastAPI 自动生成的 schema，使其与真实
响应契约一致，不影响任何序列化行为：

1. 把成功响应包装成统一信封 ``{code, msg, data}``；
2. 把二进制流端点声明为 ``image/png`` / ``application/pdf``；
3. 归一化 ``HTTPBearer`` 为统一的 ``bearerAuth``，供 Swagger "Authorize"；
4. 按真实依赖挂上 401 / 403 / 429 / 422 / 500 复用响应；
5. 把路由层 ``-> dict[str, Any]`` 注解推断出的 ``data`` schema 回退为
   任意 JSON（``{}``），避免文档把数组/标量型 ``data`` 误写成 object。

契约说明见 ``docs/API_RESPONSE_FORMAT.md``。
"""

from __future__ import annotations

import copy
import json
import re
from typing import Any, Callable, Dict, Optional

from fastapi import FastAPI
from fastapi.openapi.utils import get_openapi
from fastapi.routing import APIRoute

from app.dependencies import get_admin_user, get_current_user, rate_limit
from app.schemas.common import ApiResponse, ErrorResponse, FieldError, ValidationErrorResponse

# JSON 端点中故意保留非信封 Pydantic 契约的路径（破坏性变更需先沟通使用方）。
_UNWRAPPED_JSON_PATHS = {
    "/api/population",
    "/api/ranking",
    "/api/attribute-series",
}
# 二进制流：200 响应不是 application/json。
_BINARY_PATHS = {
    "/api/v1/download/image",
    "/api/v1/download/pdf",
}
_BINARY_PREFIXES = ("/tiles/",)
# path -> (media type, description)，用于修正二进制端点的响应体描述。
_BINARY_CONTENT = {
    "/api/v1/download/image": ("image/png", "图片文件流(PNG/JPEG)"),
    "/api/v1/download/pdf": ("application/pdf", "PDF 文件流"),
}
_HTTP_METHODS = ("get", "post", "put", "delete", "patch")

_ENVELOPE_SCHEMA = ApiResponse.model_json_schema()
_ENVELOPE_SCHEMA.pop("$defs", None)


def _iter_dep_calls(dependant: Any) -> set:
    """收集 APIRoute 上挂载的全部依赖可调用对象。"""
    calls = set()

    def walk(dep: Any) -> None:
        call = getattr(dep, "call", None)
        if call is not None:
            calls.add(call)
        for sub in getattr(dep, "dependencies", []):
            walk(sub)

    walk(dependant)
    return calls


def _register_model_schema(components_schemas: Dict[str, Any], model: Any, name: Optional[str] = None) -> str:
    """把 Pydantic 模型注册进 ``components/schemas``。

    会把嵌套的 ``$defs``（如 FieldError）提升到 components，并把本地
    ``#/$defs/X`` 引用改写为 ``#/components/schemas/X``。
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


def _is_plain_dict_model(model: Any) -> bool:
    """判断是否是 ``dict[str, Any]`` / ``Any`` 这类不带字段信息的响应模型。

    路由层统一用 ``-> dict[str, Any]`` 标注信封响应，FastAPI 会据此生成
    ``{"type": "object", "additionalProperties": true}``。但 ``data`` 的实际
    形态因端点而异（对象/数组/标量），把它固定成 object 会让文档失真，
    因此在信封里回退为 ``{}``（任意 JSON）。
    """
    if model is Any:
        return True
    return getattr(model, "__origin__", None) is dict and tuple(
        getattr(model, "__args__", ())
    ) == (str, Any)


def _wrap_success_schema(original_schema: Dict[str, Any]) -> Dict[str, Any]:
    """把端点原始响应 schema 嵌入信封的 ``data`` 字段。"""
    envelope = copy.deepcopy(_ENVELOPE_SCHEMA)
    envelope["description"] = "统一响应信封 {code, msg, data}"
    envelope["properties"]["data"] = original_schema
    return envelope


def build_openapi(app: FastAPI) -> Dict[str, Any]:
    """基于已注册路由生成经后处理的 OpenAPI schema。"""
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

    # bearerAuth：开启 Swagger UI 的 "Authorize" 按钮。
    # FastAPI 会从 http_bearer 依赖自动生成 HTTPBearer，这里统一改名，
    # 保证所有 operation 引用同一个安全方案。
    security_schemes = components.setdefault("securitySchemes", {})
    security_schemes.pop("HTTPBearer", None)
    security_schemes["bearerAuth"] = {
        "type": "http",
        "scheme": "bearer",
        "bearerFormat": "JWT",
        "description": "JWT access token,通过 /api/v1/auth/login 获取。",
    }

    def _json_error(schema_name: str, description: str) -> Dict[str, Any]:
        return {
            "description": description,
            "content": {"application/json": {"schema": {"$ref": f"#/components/schemas/{schema_name}"}}},
        }

    # components/responses 下的复用错误响应。
    components.setdefault("responses", {}).update(
        {
            "Error401": _json_error("ErrorResponse", "未认证或令牌无效/过期"),
            "Error403": _json_error("ErrorResponse", "权限不足或账号被封禁"),
            "Error429": _json_error("ErrorResponse", "触发限流(验证码/登录/IP)"),
            "Error500": _json_error("ErrorResponse", "服务器内部错误"),
            "Error422": _json_error("ValidationErrorResponse", "请求参数校验失败"),
        }
    )

    def _error_ref(code: str) -> Dict[str, Any]:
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

            # 1a) 二进制流：修正文档中的媒体类型与响应体。
            if is_binary and ok:
                if path in _BINARY_CONTENT:
                    media_type, desc = _BINARY_CONTENT[path]
                else:
                    media_type, desc = ("image/png", "PNG 地图瓦片")
                ok["description"] = desc
                ok["content"] = {media_type: {"schema": {"type": "string", "format": "binary"}}}
            # 1b) JSON 接口：把成功响应包装进信封。
            elif ok and path.startswith("/api/") and not unwrapped:
                media = ok.get("content", {}).get("application/json")
                if media and isinstance(media.get("schema"), dict):
                    payload_schema = (
                        {} if _is_plain_dict_model(route.response_model) else media["schema"]
                    )
                    media["schema"] = _wrap_success_schema(payload_schema)

            # 2) 归一化 FastAPI 自动生成的 422 为统一信封。
            if "422" in responses:
                responses["422"] = _error_ref("422")

            # 3) 归一化自动生成的 HTTPBearer 安全要求。
            security = operation.get("security")
            if security and any("HTTPBearer" in req for req in security):
                operation["security"] = [
                    ({"bearerAuth": []} if "HTTPBearer" in req else req) for req in security
                ]

            # 4) 按真实依赖补齐 401 / 403 / 429 / 500。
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


def install_openapi(app: FastAPI) -> Callable[[], Dict[str, Any]]:
    """把 ``build_openapi`` 挂到 app 上并返回生成函数（便于测试直接调用）。"""

    def custom_openapi() -> Dict[str, Any]:
        return build_openapi(app)

    app.openapi = custom_openapi  # type: ignore[method-assign]
    return custom_openapi
