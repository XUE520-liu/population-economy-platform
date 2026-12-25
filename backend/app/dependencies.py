# -*- coding: utf-8 -*-
"""FastAPI dependency injection for authentication and authorization.

Provides:
    get_current_user    — extracts & validates JWT, returns User model
    get_admin_user      — same as above but enforces admin role
    get_optional_user   — returns User or None (no error if not logged in)
    rate_limit          — simple in-memory rate limiter dependency
    check_login_lockout — checks if account is locked
    record_login_failure— increments failure count, locks if threshold reached
    reset_login_failure — clears failure count on successful login
"""

import logging
import threading
import time
from datetime import datetime, timedelta

from app.utils.timeutil import utcnow
from typing import Optional

from fastapi import Depends, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.auth import User
from app.config import LOGIN_MAX_FAILURES, LOGIN_LOCK_MINUTES, RATE_LIMIT_MAX, RATE_LIMIT_WINDOW
from app.settings import get_settings
from app.utils.net import get_client_ip
from app.utils.security import decode_token, is_token_blacklisted
from app.utils.exceptions import AuthException, ErrorCode, raise_error

logger = logging.getLogger(__name__)

# --------------------------------------------------------------------------- #
# HTTP Bearer scheme
# --------------------------------------------------------------------------- #
http_bearer = HTTPBearer(auto_error=False)

# --------------------------------------------------------------------------- #
# Rate limiter — Redis 优先（多实例一致），不可用时回退进程内计数。
# --------------------------------------------------------------------------- #
_rate_limit_store: dict = {}
_rate_limit_lock = threading.Lock()
_settings = get_settings()
_redis_client = None
_redis_probed = False


def _get_redis():
    """惰性探测 Redis；失败仅告警一次并永久回退到内存实现。"""
    global _redis_client, _redis_probed
    if _redis_probed:
        return _redis_client
    _redis_probed = True
    url = _settings.redis_url
    if not url:
        logger.info("rate_limit backend: memory (REDIS_URL 未配置)")
        return None
    try:
        import redis

        client = redis.Redis.from_url(url, socket_timeout=0.5, decode_responses=True)
        client.ping()
        _redis_client = client
        logger.info("rate_limit backend: redis")
    except Exception as exc:
        logger.warning("Redis 不可用，限流回退到内存实现: %s", exc)
        _redis_client = None
    return _redis_client


def _memory_rate_limit(client_ip: str) -> None:
    """进程内滑动窗口限流（线程安全）。

    同步依赖会被 FastAPI 放进线程池并发执行，读写共享 dict 必须加锁，
    否则同一 IP 的并发请求可能同时通过阈值检查。
    """
    now = time.time()
    with _rate_limit_lock:
        timestamps = [
            ts for ts in _rate_limit_store.get(client_ip, [])
            if now - ts < RATE_LIMIT_WINDOW
        ]
        if len(timestamps) >= RATE_LIMIT_MAX:
            _rate_limit_store[client_ip] = timestamps
            raise_error(ErrorCode.RATE_LIMITED)
        timestamps.append(now)
        _rate_limit_store[client_ip] = timestamps
        # 定期清理过期键，避免长跑进程内存无界增长
        if len(_rate_limit_store) > 5000:
            for key in [k for k, v in _rate_limit_store.items() if not v]:
                _rate_limit_store.pop(key, None)


def rate_limit(request: Request) -> None:
    """按客户端 IP 限流：Redis 固定窗口计数，失败自动降级为内存实现。

    客户端 IP 经 :func:`app.utils.net.get_client_ip` 解析：只采信可信代理
    追加的 ``X-Forwarded-For``，避免伪造该头绕过限流。
    """
    client_ip = get_client_ip(request)

    backend = _get_redis()
    if backend is not None:
        bucket = int(time.time() // RATE_LIMIT_WINDOW)
        key = f"rl:{client_ip}:{bucket}"
        try:
            pipe = backend.pipeline()
            pipe.incr(key)
            pipe.expire(key, RATE_LIMIT_WINDOW + 1)
            count, _ = pipe.execute()
            if int(count) > RATE_LIMIT_MAX:
                raise_error(ErrorCode.RATE_LIMITED)
            return
        except AuthException:
            raise
        except Exception as exc:
            logger.warning("Redis 限流异常，本次回退内存: %s", exc)

    _memory_rate_limit(client_ip)


def reset_rate_limit(ip: str = "all") -> None:
    """Reset rate limit counter (for testing)."""
    with _rate_limit_lock:
        if ip == "all":
            _rate_limit_store.clear()
        elif ip in _rate_limit_store:
            del _rate_limit_store[ip]


# --------------------------------------------------------------------------- #
# Login lockout helpers
# --------------------------------------------------------------------------- #

def check_login_lockout(user: User) -> None:
    """Check if a user account is locked due to too many failed logins.

    Raises AuthException if still locked.
    Resets the lockout if the lock period has expired.
    """
    if user.locked_until and user.locked_until > utcnow():
        remaining = int((user.locked_until - utcnow()).total_seconds() / 60) + 1
        raise AuthException(
            msg=f"登录失败次数过多，请{remaining}分钟后重试",
            code=ErrorCode.ACCOUNT_LOCKED[0],
        )


def record_login_failure(db: Session, user: User) -> None:
    """Increment failed login count; lock account if threshold reached."""
    user.failed_login_count += 1
    if user.failed_login_count >= LOGIN_MAX_FAILURES:
        user.locked_until = utcnow() + timedelta(minutes=LOGIN_LOCK_MINUTES)
        user.failed_login_count = 0  # reset counter after locking
    user.updated_at = utcnow()
    db.commit()
    db.refresh(user)


def reset_login_failure(db: Session, user: User) -> None:
    """Clear failed login count on successful login."""
    if user.failed_login_count > 0 or user.locked_until is not None:
        user.failed_login_count = 0
        user.locked_until = None
        user.updated_at = utcnow()
        db.commit()
        db.refresh(user)


# --------------------------------------------------------------------------- #
# Authentication dependencies
# --------------------------------------------------------------------------- #

async def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(http_bearer),
    db: Session = Depends(get_db),
) -> User:
    """Dependency: extract and validate current user from JWT access token.

    Checks: token present → token valid → not blacklisted → user exists
            → account active → token_version matches.
    """
    if credentials is None:
        raise_error(ErrorCode.NOT_LOGGED_IN)

    token = credentials.credentials
    payload = decode_token(token)

    if payload is None:
        raise_error(ErrorCode.TOKEN_INVALID)

    # Only access tokens are valid for authentication
    token_type = payload.get("type")
    if token_type != "access":
        raise_error(ErrorCode.TOKEN_INVALID)

    # Check blacklist (logout)
    jti = payload.get("jti", "")
    if is_token_blacklisted(db, jti):
        raise_error(ErrorCode.TOKEN_BLACKLISTED)

    token_version = payload.get("token_version", -1)
    uid_str = payload.get("sub")

    if not uid_str:
        raise_error(ErrorCode.TOKEN_INVALID)

    try:
        uid = int(uid_str)
    except (ValueError, TypeError):
        raise_error(ErrorCode.TOKEN_INVALID)

    user = db.query(User).filter(User.uid == uid).first()
    if user is None:
        raise_error(ErrorCode.ACCOUNT_NOT_FOUND)

    # Check account status (0=banned, 1=active)
    if user.status == 0:
        raise_error(ErrorCode.ACCOUNT_BANNED)

    # Token version mismatch means password was changed → invalidate old tokens
    if user.token_version != token_version:
        raise_error(ErrorCode.TOKEN_VERSION_MISMATCH)

    return user


async def get_admin_user(
    current_user: User = Depends(get_current_user),
) -> User:
    """Dependency: ensure current user has admin role (role=1)."""
    if current_user.role != 1:
        raise_error(ErrorCode.PERMISSION_DENIED)
    return current_user


async def get_optional_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(http_bearer),
    db: Session = Depends(get_db),
) -> Optional[User]:
    """Dependency: try to get current user, return None if not logged in.

    Useful for endpoints that behave differently based on auth status.
    """
    if credentials is None:
        return None

    token = credentials.credentials
    payload = decode_token(token)
    if payload is None:
        return None

    if payload.get("type") != "access":
        return None

    jti = payload.get("jti", "")
    if is_token_blacklisted(db, jti):
        return None

    token_version = payload.get("token_version", -1)
    uid_str = payload.get("sub")
    if not uid_str:
        return None

    try:
        uid = int(uid_str)
    except (ValueError, TypeError):
        return None

    user = db.query(User).filter(User.uid == uid).first()
    if user is None or user.status == 0:
        return None

    if user.token_version != token_version:
        return None

    return user
