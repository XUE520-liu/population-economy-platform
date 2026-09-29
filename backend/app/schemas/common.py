# -*- coding: utf-8 -*-
"""Shared response models for the unified API envelope.

These models exist so that the envelope documented in
``docs/API_RESPONSE_FORMAT.md`` has a single typed source of truth and can be
registered into the OpenAPI schema by ``app.main.custom_openapi``.

Runtime note: endpoints keep returning plain dicts via
``app.utils.response.success_response`` (FastAPI serializes them as-is); these
models are used for schema generation / type documentation, not as
``response_model`` on every route.
"""

from typing import Any, Generic, List, Optional, TypeVar

from pydantic import BaseModel

T = TypeVar("T")


class ApiResponse(BaseModel, Generic[T]):
    """Standard success envelope: ``{"code", "msg", "data"}``."""

    code: int = 200
    msg: str = "success"
    data: Optional[T] = None


class FieldError(BaseModel):
    """One field-level validation error (422 response ``data`` entries)."""

    field: str
    message: str


class ErrorResponse(BaseModel):
    """Standard error envelope used by every non-2xx response."""

    code: int
    msg: str
    data: Optional[Any] = None


class ValidationErrorResponse(BaseModel):
    """422 envelope whose ``data`` is a list of field errors."""

    code: int = 422
    msg: str = "参数校验失败"
    data: List[FieldError]
