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

import time
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Optional

from fastapi import Depends, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.auth import User
from app.config import LOGIN_MAX_FAILURES, LOGIN_LOCK_MINUTES, RATE_LIMIT_MAX, RATE_LIMIT_WINDOW
from app.utils.security import decode_token, is_token_blacklisted
from app.utils.exceptions import AuthException, ErrorCode, raise_error

# --------------------------------------------------------------------------- #
# HTTP Bearer scheme
# --------------------------------------------------------------------------- #
http_bearer = HTTPBearer(auto_error=False)

# --------------------------------------------------------------------------- #
# Rate limiter (simple in-memory per-IP counter)
# --------------------------------------------------------------------------- #
_rate_limit_store: dict = defaultdict(list)


def rate_limit(request: Request) -> None:
    """Simple per-IP rate limiter dependency.

    Limits each IP to RATE_LIMIT_MAX requests within RATE_LIMIT_WINDOW seconds.
    """
    client_ip = request.client.host if request.client else "unknown"
    now = time.time()

    if client_ip in _rate_limit_store:
        _rate_limit_store[client_ip] = [
            ts for ts in _rate_limit_store[client_ip]
            if now - ts < RATE_LIMIT_WINDOW
        ]

    if len(_rate_limit_store[client_ip]) >= RATE_LIMIT_MAX:
        raise_error(ErrorCode.RATE_LIMITED)

    _rate_limit_store[client_ip].append(now)


def reset_rate_limit(ip: str = "all") -> None:
    """Reset rate limit counter (for testing)."""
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
    if user.locked_until and user.locked_until > datetime.utcnow():
        remaining = int((user.locked_until - datetime.utcnow()).total_seconds() / 60) + 1
        raise AuthException(
            msg=f"登录失败次数过多，请{remaining}分钟后重试",
            code=ErrorCode.ACCOUNT_LOCKED[0],
        )


def record_login_failure(db: Session, user: User) -> None:
    """Increment failed login count; lock account if threshold reached."""
    user.failed_login_count += 1
    if user.failed_login_count >= LOGIN_MAX_FAILURES:
        user.locked_until = datetime.utcnow() + timedelta(minutes=LOGIN_LOCK_MINUTES)
        user.failed_login_count = 0  # reset counter after locking
    user.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(user)


def reset_login_failure(db: Session, user: User) -> None:
    """Clear failed login count on successful login."""
    if user.failed_login_count > 0 or user.locked_until is not None:
        user.failed_login_count = 0
        user.locked_until = None
        user.updated_at = datetime.utcnow()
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
