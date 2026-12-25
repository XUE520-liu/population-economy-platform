# -*- coding: utf-8 -*-
"""Visitor analytics / access-log router.

Exposes JSON endpoints consumed by ``analytics.html``.  All endpoints
require the caller to have the *admin* role (``ROLE_ADMIN``), because the
access log exposes client IPs / UA strings which are personal data.

Endpoints
---------
GET  /api/v1/analytics/summary   → dashboard KPIs + 7d / 24h timelines
GET  /api/v1/analytics/top-pages?limit=10
GET  /api/v1/analytics/top-ips?limit=10   (with geo)
GET  /api/v1/analytics/recent?limit=100   (with geo)
GET  /api/v1/analytics/realtime  → online_now + recent snapshot
WS   /api/v1/analytics/ws?token=xxx  → real-time push of new access events
"""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timedelta

from app.utils.timeutil import utcnow
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Query, WebSocket, WebSocketDisconnect
from sqlalchemy.orm import Session
from sqlalchemy import func

from app.access_log import (
    AccessLog,
    get_access_db,
    get_recent,
    get_summary,
    get_top_ips,
    get_top_pages,
    ws_manager,
)
from app.dependencies import get_admin_user
from app.models.auth import User
from app.services.cache import TTLCache
from app.utils.response import success_response
from app.utils.security import decode_token
from app.database import SessionLocal
from app.models.auth import User as _User, TokenBlacklist

logger = logging.getLogger(__name__)
router = APIRouter()


# --------------------------------------------------------------------------- #
# All HTTP endpoints below: admin only.
# --------------------------------------------------------------------------- #
ADMIN = Depends(get_admin_user)
A_DB = Depends(get_access_db)

# 管理看板聚合缓存：只读、成本高、可接受 30s 陈旧，用于削峰。
# 数据写入侧不需要主动失效（TTL 自然过期即可），recent / realtime 保持实时不走缓存。
_summary_cache = TTLCache(ttl=30, maxsize=8, name="analytics_summary")
_top_pages_cache = TTLCache(ttl=30, maxsize=16, name="analytics_top_pages")
_top_ips_cache = TTLCache(ttl=30, maxsize=16, name="analytics_top_ips")


@router.get("/analytics/summary")
async def analytics_summary(
    _admin: User = ADMIN,
    db: Session = A_DB,
) -> dict[str, Any]:
    return success_response(
        msg="ok", data=_summary_cache.get_or_set("summary", lambda: get_summary(db))
    )


@router.get("/analytics/top-pages")
async def analytics_top_pages(
    limit: int = Query(10, ge=1, le=100),
    _admin: User = ADMIN,
    db: Session = A_DB,
) -> dict[str, Any]:
    return success_response(
        msg="ok",
        data=_top_pages_cache.get_or_set(
            "top_pages:%d" % limit, lambda: get_top_pages(db, limit)
        ),
    )


@router.get("/analytics/top-ips")
async def analytics_top_ips(
    limit: int = Query(10, ge=1, le=100),
    _admin: User = ADMIN,
    db: Session = A_DB,
) -> dict[str, Any]:
    return success_response(
        msg="ok",
        data=_top_ips_cache.get_or_set(
            "top_ips:%d" % limit, lambda: get_top_ips(db, limit)
        ),
    )


@router.get("/analytics/recent")
async def analytics_recent(
    limit: int = Query(100, ge=1, le=500),
    _admin: User = ADMIN,
    db: Session = A_DB,
) -> dict[str, Any]:
    return success_response(msg="ok", data=get_recent(db, limit))


@router.get("/analytics/realtime")
async def analytics_realtime(
    _admin: User = ADMIN,
    db: Session = A_DB,
) -> dict[str, Any]:
    now = utcnow()
    online = (
        db.query(func.count(func.distinct(AccessLog.ip)))
        .filter(AccessLog.timestamp >= (now - timedelta(minutes=5)))
        .scalar() or 0
    )
    return success_response(
        msg="ok",
        data={
            "online_now": int(online),
            "updated_at": now.isoformat() + "Z",
            "recent": get_recent(db, limit=15),
        },
    )


# --------------------------------------------------------------------------- #
# WebSocket — real-time push of new access events to admin dashboards.
# --------------------------------------------------------------------------- #
async def _validate_ws_token(token: Optional[str]) -> Optional[User]:
    """Validate the JWT passed as ``?token=`` query param.

    Returns the User if (a) token decodes, (b) is an access token,
    (c) not blacklisted, (d) user exists & active, (e) user is admin.
    Returns None otherwise.
    """
    if not token:
        return None
    payload = decode_token(token)
    if not payload or payload.get("type") != "access":
        return None
    jti = payload.get("jti", "")
    uid_str = payload.get("sub")
    if not uid_str:
        return None
    try:
        uid = int(uid_str)
    except (ValueError, TypeError):
        return None

    def _db_check() -> Optional[User]:
        with SessionLocal() as db:
            if jti and db.query(TokenBlacklist).filter(TokenBlacklist.jti == jti).first():
                return None
            u = db.query(_User).filter(_User.uid == uid).first()
            if u is None or u.status == 0:
                return None
            if u.token_version != payload.get("token_version", -1):
                return None
            if u.role != 1:
                return None
            return u

    try:
        return await asyncio.to_thread(_db_check)
    except Exception:
        return None


@router.websocket("/analytics/ws")
async def analytics_ws(websocket: WebSocket) -> None:
    """Real-time push of every new access-log event.

    Auth: ``?token=<access_token>`` query param.  If invalid / non-admin,
    the socket is closed with code 4401 before being accepted.
    """
    token = websocket.query_params.get("token")
    user = await _validate_ws_token(token)
    if user is None:
        # Cannot accept then close — just close with a custom code.
        await websocket.close(code=4401)  # 4401 = "unauthorized" (custom)
        return

    await websocket.accept()
    cid, q = ws_manager.register()

    # Send a hello event so the client knows the connection is live.
    try:
        await websocket.send_text(json.dumps({
            "type": "hello",
            "data": {
                "uid": user.uid,
                "username": user.username,
                "msg": "WebSocket 已连接，开始实时推送访问事件",
            },
        }, ensure_ascii=False))
    except Exception:
        ws_manager.unregister(cid)
        return

    try:
        while True:
            # Block on the thread-safe queue, but yield to the event loop.
            event = await asyncio.to_thread(q.get)
            await websocket.send_text(json.dumps(event, ensure_ascii=False, default=str))
    except WebSocketDisconnect:
        logger.info("WS client disconnected (cid=%s)", cid)
    except Exception:
        logger.exception("WS handler error (cid=%s)", cid)
    finally:
        ws_manager.unregister(cid)
