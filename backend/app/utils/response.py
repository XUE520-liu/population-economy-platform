# -*- coding: utf-8 -*-
"""Unified JSON response format for all API endpoints.

All endpoints should use success_response / error_response helpers
to ensure consistent response structure:
    {
        "code": 200,
        "msg": "success",
        "data": { ... }
    }
"""

from typing import Any, Optional


def success_response(
    data: Any = None,
    msg: str = "success",
    code: int = 200,
) -> dict:
    """Build a standardized success response.

    Args:
        data: Response payload (any serializable object).
        msg: Human-readable success message.
        code: HTTP-compatible status code.

    Returns:
        Dict with code/msg/data keys.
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
) -> dict:
    """Build a standardized error response.

    Args:
        msg: Human-readable error message.
        code: HTTP-compatible error code.
        data: Optional error details (e.g., validation errors).

    Returns:
        Dict with code/msg/data keys.
    """
    return {
        "code": code,
        "msg": msg,
        "data": data,
    }
