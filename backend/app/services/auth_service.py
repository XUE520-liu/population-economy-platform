# -*- coding: utf-8 -*-
"""Service layer for the auth module.

Encapsulates core business logic, separating it from the router layer.
All database operations include exception handling.
"""

import logging
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy.orm import Session

from app.config import CAPTCHA_SEND_INTERVAL_SECONDS, LOGIN_MAX_FAILURES, LOGIN_LOCK_MINUTES
from app.models.auth import (
    User, EmailCaptcha, AdminSecretKey,
    CAPTCHA_SCENE_REGISTER, CAPTCHA_SCENE_RESET_PWD,
    ROLE_USER, ROLE_ADMIN, CREDIT_HIGH, STATUS_ACTIVE,
)
from app.utils.security import (
    hash_password, verify_password,
    create_access_token, create_refresh_token, decode_token,
    generate_captcha_code, get_captcha_expiry, send_email_captcha,
    blacklist_token, is_token_blacklisted,
)
from app.utils.exceptions import AuthException, ErrorCode, raise_error

logger = logging.getLogger(__name__)


# --------------------------------------------------------------------------- #
# Captcha services
# --------------------------------------------------------------------------- #

def send_captcha(db: Session, email: str, scene: str) -> dict:
    """Generate, store, and send a captcha code for the given scene.

    For 'register': checks email is NOT already registered.
    For 'reset_pwd': checks email IS registered and account is active.
    Enforces 60-second interval per email.
    """
    # Check 60-second interval
    latest = (
        db.query(EmailCaptcha)
        .filter(EmailCaptcha.email == email)
        .order_by(EmailCaptcha.created_at.desc())
        .first()
    )
    if latest and (datetime.utcnow() - latest.created_at).total_seconds() < CAPTCHA_SEND_INTERVAL_SECONDS:
        raise_error(ErrorCode.CAPTCHA_SEND_TOO_FREQUENT)

    if scene == CAPTCHA_SCENE_REGISTER:
        existing = db.query(User).filter(User.email == email).first()
        if existing:
            raise_error(ErrorCode.ACCOUNT_ALREADY_EXISTS)
    elif scene == CAPTCHA_SCENE_RESET_PWD:
        user = db.query(User).filter(User.email == email).first()
        if user is None:
            raise_error(ErrorCode.ACCOUNT_NOT_FOUND)
        if user.status == 0:
            raise_error(ErrorCode.ACCOUNT_BANNED)

    # Generate and store captcha
    code = generate_captcha_code()
    expire_at = get_captcha_expiry()

    captcha_record = EmailCaptcha(
        email=email,
        code=code,
        scene=scene,
        expire_at=expire_at,
    )
    db.add(captcha_record)
    db.commit()

    # Send email (non-blocking failure — log and continue in dev)
    sent = send_email_captcha(email, code, scene=scene)
    if not sent:
        logger.warning("Email not sent to %s. Captcha code: %s", email, code)

    return {"expires_in": 300}


def _verify_and_consume_captcha(db: Session, email: str, captcha: str, scene: str) -> None:
    """Verify captcha code; DELETE the record on success (one-time use)."""
    now = datetime.utcnow()

    captcha_record = (
        db.query(EmailCaptcha)
        .filter(
            EmailCaptcha.email == email,
            EmailCaptcha.code == captcha,
            EmailCaptcha.scene == scene,
        )
        .order_by(EmailCaptcha.created_at.desc())
        .first()
    )

    if captcha_record is None:
        raise_error(ErrorCode.CAPTCHA_INVALID)

    if captcha_record.expire_at < now:
        db.delete(captcha_record)
        db.commit()
        raise_error(ErrorCode.CAPTCHA_EXPIRED)

    # One-time use: delete the record immediately
    db.delete(captcha_record)
    db.commit()


# --------------------------------------------------------------------------- #
# Registration service
# --------------------------------------------------------------------------- #

def register_user(db: Session, email: str, captcha: str, username: str, password: str) -> dict:
    """Register a new user. Does NOT auto-login."""
    # Check duplicate email
    existing = db.query(User).filter(User.email == email).first()
    if existing:
        raise_error(ErrorCode.ACCOUNT_ALREADY_EXISTS)

    # Verify captcha (deletes record on success)
    _verify_and_consume_captcha(db, email, captcha, CAPTCHA_SCENE_REGISTER)

    # Create user
    new_user = User(
        email=email,
        username=username,
        password_hash=hash_password(password),
        role=ROLE_USER,
        credit_level=0,
        status=STATUS_ACTIVE,
        token_version=0,
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)

    logger.info("New user registered: %s (uid=%s)", email, new_user.uid)
    return {"uid": new_user.uid, "email": new_user.email}


# --------------------------------------------------------------------------- #
# Login service
# --------------------------------------------------------------------------- #

def authenticate(db: Session, email: str, password: str) -> dict:
    """Authenticate user and return access + refresh tokens.

    Implements login lockout: 5 consecutive failures → 15-minute lock.
    Does NOT distinguish 'account not found' from 'wrong password'.
    """
    user = db.query(User).filter(User.email == email).first()

    # Check lockout (only if user exists and is locked)
    if user and user.locked_until and user.locked_until > datetime.utcnow():
        remaining = int((user.locked_until - datetime.utcnow()).total_seconds() / 60) + 1
        raise AuthException(
            msg=f"登录失败次数过多，请{remaining}分钟后重试",
            code=ErrorCode.ACCOUNT_LOCKED[0],
        )

    # Reset lockout if lock period expired
    if user and user.locked_until and user.locked_until <= datetime.utcnow():
        user.failed_login_count = 0
        user.locked_until = None

    # Verify credentials (generic error to prevent enumeration)
    if user is None or not verify_password(password, user.password_hash):
        if user:
            from app.dependencies import record_login_failure
            record_login_failure(db, user)
        raise_error(ErrorCode.PASSWORD_MISMATCH)

    if user.status == 0:
        raise_error(ErrorCode.ACCOUNT_BANNED)

    # Reset failure count on success
    from app.dependencies import reset_login_failure
    reset_login_failure(db, user)

    # Generate tokens
    access_token, access_expires = create_access_token(
        uid=user.uid, email=user.email, role=user.role,
        token_version=user.token_version,
    )
    refresh_token, refresh_expires = create_refresh_token(
        uid=user.uid, token_version=user.token_version,
    )

    logger.info("User logged in: %s (role=%s)", email, user.role)

    return {
        "user": {
            "uid": user.uid,
            "email": user.email,
            "username": user.username,
            "role": user.role,
            "credit_level": user.credit_level,
        },
        "token": {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "token_type": "bearer",
            "expires_in": access_expires,
        },
    }


# --------------------------------------------------------------------------- #
# Update username (nickname) service
# --------------------------------------------------------------------------- #

def update_username(db: Session, user: User, new_username: str) -> dict:
    """Update the current user's display nickname.

    Nicknames allow duplicates — no uniqueness check.
    Validates format and sensitive words via the schema layer.
    """
    from app.utils.sensitive import contains_sensitive

    new_username = new_username.strip()

    if new_username == user.username:
        raise AuthException(msg="新昵称与当前昵称相同", code=400)

    if contains_sensitive(new_username):
        raise AuthException(msg="昵称包含敏感词，请修改", code=400)

    old_username = user.username
    user.username = new_username
    user.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(user)

    logger.info("User %s updated nickname: '%s' -> '%s'", user.uid, old_username, new_username)
    return {
        "uid": user.uid,
        "username": user.username,
        "display_name": f"{user.username}#{user.uid}",
    }


# --------------------------------------------------------------------------- #
# Password reset service
# --------------------------------------------------------------------------- #

def reset_password(db: Session, email: str, captcha: str, new_password: str) -> None:
    """Reset password with captcha verification. Invalidates all existing tokens."""
    user = db.query(User).filter(User.email == email).first()
    if user is None:
        raise_error(ErrorCode.ACCOUNT_NOT_FOUND)
    if user.status == 0:
        raise_error(ErrorCode.ACCOUNT_BANNED)

    # Verify captcha (deletes record on success)
    _verify_and_consume_captcha(db, email, captcha, CAPTCHA_SCENE_RESET_PWD)

    # Update password
    user.password_hash = hash_password(new_password)
    user.token_version += 1  # invalidate all old tokens
    user.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(user)

    logger.info("Password reset for user: %s", email)


# --------------------------------------------------------------------------- #
# Admin upgrade service
# --------------------------------------------------------------------------- #

def upgrade_admin(db: Session, user: User, secret_key: str) -> dict:
    """Upgrade a normal user to admin using a valid admin secret key."""
    if user.role == ROLE_ADMIN:
        raise_error(ErrorCode.ALREADY_ADMIN)

    key_record = (
        db.query(AdminSecretKey)
        .filter(AdminSecretKey.secret_key == secret_key)
        .first()
    )

    if key_record is None:
        raise_error(ErrorCode.SECRET_KEY_INVALID)

    if key_record.enable == 0:
        raise_error(ErrorCode.SECRET_KEY_DISABLED)

    if key_record.used_by is not None:
        raise_error(ErrorCode.SECRET_KEY_USED)

    # Mark key as used
    key_record.used_by = user.uid
    key_record.used_at = datetime.utcnow()

    # Upgrade user
    user.role = ROLE_ADMIN
    user.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(user)

    logger.info("User %s upgraded to admin", user.uid)
    return {"role": user.role, "credit_level": user.credit_level}


# --------------------------------------------------------------------------- #
# Token refresh service
# --------------------------------------------------------------------------- #

def refresh_access_token(db: Session, refresh_token: str) -> dict:
    """Issue a new access token using a valid refresh token."""
    payload = decode_token(refresh_token)
    if payload is None:
        raise_error(ErrorCode.TOKEN_INVALID)

    if payload.get("type") != "refresh":
        raise_error(ErrorCode.TOKEN_INVALID)

    uid_str = payload.get("sub")
    token_version = payload.get("token_version", -1)
    if not uid_str:
        raise_error(ErrorCode.TOKEN_INVALID)

    try:
        uid = int(uid_str)
    except (ValueError, TypeError):
        raise_error(ErrorCode.TOKEN_INVALID)

    user = db.query(User).filter(User.uid == uid).first()
    if user is None:
        raise_error(ErrorCode.ACCOUNT_NOT_FOUND)
    if user.status == 0:
        raise_error(ErrorCode.ACCOUNT_BANNED)
    if user.token_version != token_version:
        raise_error(ErrorCode.TOKEN_VERSION_MISMATCH)

    # Check if refresh token is blacklisted
    jti = payload.get("jti", "")
    if is_token_blacklisted(db, jti):
        raise_error(ErrorCode.TOKEN_BLACKLISTED)

    new_token, expires_in = create_access_token(
        uid=user.uid, email=user.email, role=user.role,
        token_version=user.token_version,
    )

    return {
        "access_token": new_token,
        "token_type": "bearer",
        "expires_in": expires_in,
    }


# --------------------------------------------------------------------------- #
# Logout service
# --------------------------------------------------------------------------- #

def logout(db: Session, token: str) -> None:
    """Add the current access token to the blacklist."""
    payload = decode_token(token)
    if payload is None:
        raise_error(ErrorCode.TOKEN_INVALID)

    jti = payload.get("jti", "")
    uid_str = payload.get("sub", "0")
    exp = payload.get("exp")

    try:
        uid = int(uid_str)
    except (ValueError, TypeError):
        uid = 0

    expires_at = datetime.utcfromtimestamp(exp) if exp else datetime.utcnow()

    if jti and not is_token_blacklisted(db, jti):
        blacklist_token(db, jti, uid, expires_at)

    logger.info("User %s logged out (token blacklisted)", uid)


# --------------------------------------------------------------------------- #
# Captcha cleanup
# --------------------------------------------------------------------------- #

def cleanup_expired_captcha(db: Session) -> int:
    """Delete expired captcha records. Returns count of deleted records."""
    now = datetime.utcnow()
    expired = db.query(EmailCaptcha).filter(EmailCaptcha.expire_at < now).all()
    count = len(expired)
    for record in expired:
        db.delete(record)
    if count:
        db.commit()
    return count
