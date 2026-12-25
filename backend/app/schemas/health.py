# -*- coding: utf-8 -*-
"""健康探针与指标响应的类型定义。

对应端点定义在 ``app.routes_aux``，均为 ``include_in_schema=False`` 的运维
接口，不参与业务 OpenAPI 文档；此处建模的目的：
  1. 让探针返回结构有单一类型来源，避免字典字面量漂移；
  2. 编排平台（K8s / Docker / 负载均衡）可按固定字段解析。
"""

from __future__ import annotations

from typing import Dict, Literal

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    """``GET /healthz``：进程存活探针响应。"""

    status: Literal["ok"] = Field(default="ok", description="存活状态，恒为 ok")


class ReadinessResponse(BaseModel):
    """``GET /readyz``：依赖就绪探针响应。

    ``checks`` 的 value 是可直接阅读的诊断串，例如 ``ok`` / ``ok(10240MB)`` /
    ``disabled`` / ``error:OperationalError`` / ``low(120MB)``。
    """

    status: Literal["ok", "degraded"] = Field(description="聚合状态；degraded 对应 HTTP 503")
    checks: Dict[str, str] = Field(
        default_factory=dict,
        description="各依赖的检查明细，键为 db / disk / redis",
    )
