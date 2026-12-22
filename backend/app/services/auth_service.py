# -*- coding: utf-8 -*-
"""Service layer for the auth module.

Encapsulates core business logic, separating it from the router layer.
All database operations include exception handling.
"""

import logging
import secrets
from datetime import datetime, timedelta
from typing import Optional

import httpx
from sqlalchemy.orm import Session

from app.config import (
    CAPTCHA_SEND_INTERVAL_SECONDS, LOGIN_MAX_FAILURES, LOGIN_LOCK_MINUTES,
    PASSWORD_CHANGE_INTERVAL_DAYS,
    WECHAT_MINIPROGRAM_APPID, WECHAT_MINIPROGRAM_SECRET,
    WECHAT_CODE2SESSION_URL, WECHAT_REQUEST_TIMEOUT,
)
from app.models.auth import (
    User, EmailCaptcha, AdminSecretKey,
    CAPTCHA_SCENE_REGISTER, CAPTCHA_SCENE_RESET_PWD, CAPTCHA_SCENE_BIND_EMAIL,
    CAPTCHA_SCENE_LOGIN_CODE,
    ROLE_USER, ROLE_ADMIN, CREDIT_HIGH, STATUS_ACTIVE,
)
from app.utils.security import (
    hash_password, verify_password,
    create_access_token, create_refresh_token, decode_token,
    generate_captcha_code, get_captcha_expiry, send_email_captcha,
    generate_temp_password, send_temp_password_email,
    send_account_notice_email,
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

    Raises ErrorCode.EMAIL_SEND_FAILED if the SMTP send fails; the stored
    captcha record is rolled back so the user can retry immediately.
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

    if scene == CAPTCHA_SCENE_REGISTER or scene == CAPTCHA_SCENE_BIND_EMAIL:
        existing = db.query(User).filter(User.email == email).first()
        if existing:
            raise_error(ErrorCode.ACCOUNT_ALREADY_EXISTS)
    elif scene == CAPTCHA_SCENE_RESET_PWD or scene == CAPTCHA_SCENE_LOGIN_CODE:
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

    # Send email. On failure: delete the just-created captcha record so the
    # 60-second interval check does not block an immediate retry, then surface
    # the error to the caller instead of returning a fake "sent" response.
    sent = send_email_captcha(email, code, scene=scene)
    if not sent:
        db.delete(captcha_record)
        db.commit()
        logger.error("Captcha email failed for %s; captcha record rolled back.", email)
        raise_error(ErrorCode.EMAIL_SEND_FAILED)

    logger.info("Captcha email sent to %s (scene=%s)", email, scene)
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
# Email verification-code login
# --------------------------------------------------------------------------- #

def login_with_email_code(db: Session, email: str, captcha: str) -> dict:
    """邮箱验证码登录：邮箱 + 6 位验证码，免密码。"""
    user = db.query(User).filter(User.email == email).first()
    if user is None:
        raise_error(ErrorCode.ACCOUNT_NOT_FOUND)
    if user.status == 0:
        raise_error(ErrorCode.ACCOUNT_BANNED)

    _verify_and_consume_captcha(db, email, captcha, CAPTCHA_SCENE_LOGIN_CODE)

    logger.info("User logged in via email code: %s", email)

    # 登录成功通知（best effort，不影响登录结果）
    now_cst = (datetime.utcnow() + timedelta(hours=8)).strftime("%Y-%m-%d %H:%M")
    send_account_notice_email(
        email,
        "邮箱验证码登录成功",
        [
            "您好，",
            "",
            f"您的账号（{user.username}#{user.uid}）已于 {now_cst}（北京时间）通过邮箱验证码登录。",
            "如非本人操作，请立即登录网页版修改密码。",
        ],
    )

    return {"user": _user_payload(user), "token": _issue_tokens(user)}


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

def reset_password(db: Session, email: str, captcha: str) -> dict:
    """Reset password via email captcha.

    Flow:
        1. Verify the captcha (one-time use, deletes the record).
        2. Generate a temporary password, hash + store it.
        3. Email the plain-text temporary password to the user.
        4. Invalidate all existing tokens (token_version += 1).
        5. Issue a fresh access + refresh token so the frontend can offer
           an auto-login ("修改密码") path directly to the user center.

    If the email fails to send, the password update is rolled back so the
    user is never locked out.
    """
    user = db.query(User).filter(User.email == email).first()
    if user is None:
        raise_error(ErrorCode.ACCOUNT_NOT_FOUND)
    if user.status == 0:
        raise_error(ErrorCode.ACCOUNT_BANNED)

    # Verify captcha (deletes record on success)
    _verify_and_consume_captcha(db, email, captcha, CAPTCHA_SCENE_RESET_PWD)

    # Generate a temporary password and update the hash
    temp_pwd = generate_temp_password()
    user.password_hash = hash_password(temp_pwd)
    user.token_version += 1  # invalidate all old tokens
    # Note: deliberately NOT updating last_password_change_at here. The
    # temporary password is just an entry point; the real password change
    # happens in the user center's change-password flow, which is where the
    # 30-day cooldown should start.
    user.updated_at = datetime.utcnow()
    db.flush()

    # Email the temporary password. On failure, roll back so the user is
    # not left with a password they never received.
    sent = send_temp_password_email(email, temp_pwd)
    if not sent:
        db.rollback()
        logger.error("Temp password email failed for %s; password change rolled back.", email)
        raise_error(ErrorCode.EMAIL_SEND_FAILED)

    db.commit()
    db.refresh(user)

    # Auto-login: issue tokens so the "修改密码" option can jump straight
    # into the user center without asking the user to type the temp password.
    access_token, access_expires = create_access_token(
        uid=user.uid, email=user.email, role=user.role,
        token_version=user.token_version,
    )
    refresh_token, refresh_expires = create_refresh_token(
        uid=user.uid, token_version=user.token_version,
    )

    logger.info("Password reset (temp password sent) for user: %s", email)

    return {
        "email": email,
        "user": {
            "uid": user.uid,
            "email": user.email,
            "username": user.username,
            "role": user.role,
        },
        "token": {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "token_type": "bearer",
            "expires_in": access_expires,
        },
    }


# --------------------------------------------------------------------------- #
# Change password service (logged-in user, knows current password)
# --------------------------------------------------------------------------- #

def change_password(db: Session, user: User, old_password: str, new_password: str) -> None:
    """Change password for a logged-in user.

    Rules:
        - Old password must be correct.
        - New password must differ from the old one.
        - At most one change per PASSWORD_CHANGE_INTERVAL_DAYS (30) days.
        - All existing tokens are invalidated (token_version incremented),
          so the user must log in again with the new password.
    """
    if not verify_password(old_password, user.password_hash):
        raise_error(ErrorCode.OLD_PASSWORD_MISMATCH)

    if verify_password(new_password, user.password_hash):
        raise_error(ErrorCode.PASSWORD_SAME_AS_OLD)

    now = datetime.utcnow()
    if user.last_password_change_at is not None:
        days_since = (now - user.last_password_change_at).days
        if days_since < PASSWORD_CHANGE_INTERVAL_DAYS:
            remaining = PASSWORD_CHANGE_INTERVAL_DAYS - days_since
            raise AuthException(
                msg=f"密码每{PASSWORD_CHANGE_INTERVAL_DAYS}天仅可修改一次，请{remaining}天后再试",
                code=ErrorCode.PASSWORD_CHANGE_TOO_FREQUENT[0],
            )

    user.password_hash = hash_password(new_password)
    user.token_version += 1  # invalidate all old tokens
    user.last_password_change_at = now
    user.updated_at = now
    db.commit()

    logger.info("User %s changed password (all old tokens invalidated)", user.uid)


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
# 微信小程序登录 / 邮箱绑定
# --------------------------------------------------------------------------- #

# 微信用户初始没有邮箱，用不可登录的占位邮箱满足 users.email 非空唯一约束。
WECHAT_PLACEHOLDER_DOMAIN = "@miniprogram.local"


def is_email_bound(user: User) -> bool:
    """账号是否已绑定真实邮箱（微信用户的占位邮箱不算）。"""
    return not user.email.endswith(WECHAT_PLACEHOLDER_DOMAIN)


def _issue_tokens(user: User) -> dict:
    """为已校验用户签发 access + refresh token。"""
    access_token, access_expires = create_access_token(
        uid=user.uid, email=user.email, role=user.role,
        token_version=user.token_version,
    )
    refresh_token, refresh_expires = create_refresh_token(
        uid=user.uid, token_version=user.token_version,
    )
    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
        "expires_in": access_expires,
    }


def _user_payload(user: User) -> dict:
    """小程序端所需的用户信息（占位邮箱不外露）。"""
    return {
        "uid": user.uid,
        "email": "" if not is_email_bound(user) else user.email,
        "email_bound": is_email_bound(user),
        "username": user.username,
        "display_name": f"{user.username}#{user.uid}",
        "role": user.role,
        "credit_level": user.credit_level,
    }


async def wechat_login(db: Session, code: str) -> dict:
    """微信小程序一键登录：code → openid → 自动建号/登录。

    AppSecret 只从服务端配置读取，绝不下发到小程序客户端。
    首次登录自动创建账号（占位邮箱 + 随机密码，不可用于邮箱登录），
    用户可在小程序内绑定邮箱后与网页版共用同一账号。
    """
    if not WECHAT_MINIPROGRAM_APPID or not WECHAT_MINIPROGRAM_SECRET:
        logger.error("Wechat login not configured (APPID/SECRET missing)")
        raise_error(ErrorCode.WECHAT_NOT_CONFIGURED)

    params = {
        "appid": WECHAT_MINIPROGRAM_APPID,
        "secret": WECHAT_MINIPROGRAM_SECRET,
        "js_code": code,
        "grant_type": "authorization_code",
    }
    try:
        async with httpx.AsyncClient(timeout=WECHAT_REQUEST_TIMEOUT) as client:
            resp = await client.get(WECHAT_CODE2SESSION_URL, params=params)
        payload = resp.json()
    except Exception as exc:  # network / JSON error
        logger.error("jscode2session request failed: %s", exc)
        raise_error(ErrorCode.WECHAT_LOGIN_FAILED)

    openid = payload.get("openid")
    if not openid:
        errcode = payload.get("errcode")
        logger.warning("jscode2session returned no openid: errcode=%s errmsg=%s",
                       errcode, payload.get("errmsg"))
        # 40029 = code 无效 / 已使用 / 非本小程序；40163 = code 已被使用
        if errcode in (40029, 40163):
            raise_error(ErrorCode.WECHAT_CODE_INVALID)
        raise_error(ErrorCode.WECHAT_LOGIN_FAILED)

    user = db.query(User).filter(User.wechat_openid == openid).first()
    if user is None:
        user = User(
            email=f"wx_{openid}{WECHAT_PLACEHOLDER_DOMAIN}",
            username=f"微信用户{secrets.randbelow(9000) + 1000}",
            # 随机密码：该账号在绑定邮箱前无法通过邮箱密码登录
            password_hash=hash_password(secrets.token_urlsafe(32)),
            wechat_openid=openid,
            role=ROLE_USER,
            credit_level=0,
            status=STATUS_ACTIVE,
            token_version=0,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        logger.info("Wechat user created: uid=%s", user.uid)
    else:
        logger.info("Wechat user logged in: uid=%s", user.uid)

    if user.status == 0:
        raise_error(ErrorCode.ACCOUNT_BANNED)

    return {"user": _user_payload(user), "token": _issue_tokens(user)}


def bind_email(db: Session, user: User, email: str, captcha: str, password: str) -> dict:
    """微信用户绑定邮箱并设置密码，实现与网页版同账号。

    校验：账号未绑定过、邮箱未被他用、验证码（bind_email 场景）。
    绑定后即可在网页版用该邮箱 + 密码登录同一账号（uid 不变）。
    """
    if is_email_bound(user):
        raise_error(ErrorCode.EMAIL_ALREADY_BOUND)

    existing = db.query(User).filter(User.email == email).first()
    if existing is not None and existing.uid != user.uid:
        raise_error(ErrorCode.ACCOUNT_ALREADY_EXISTS)

    _verify_and_consume_captcha(db, email, captcha, CAPTCHA_SCENE_BIND_EMAIL)

    user.email = email
    user.password_hash = hash_password(password)
    user.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(user)

    logger.info("Wechat user %s bound email %s", user.uid, email)

    # 绑定成功通知（best effort）
    send_account_notice_email(
        email,
        "邮箱绑定成功",
        [
            "您好，",
            "",
            f"您的微信小程序账号（{user.username}#{user.uid}）已成功绑定邮箱 {email}。",
            "今后可在网页版使用该邮箱 + 您刚设置的密码登录同一账号。",
        ],
    )

    return {"user": _user_payload(user), "token": _issue_tokens(user)}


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
