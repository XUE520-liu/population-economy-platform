# -*- coding: utf-8 -*-
"""Security utilities: password hashing, JWT management, email sending, blacklist.

All security-sensitive operations are centralized here.
"""

import secrets
import smtplib
import logging
from datetime import datetime, timedelta
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from typing import Optional

import bcrypt
from jose import jwt, JWTError
from sqlalchemy.orm import Session

from app.config import (
    JWT_SECRET_KEY, JWT_ALGORITHM,
    ACCESS_TOKEN_EXPIRE_MINUTES, REFRESH_TOKEN_EXPIRE_DAYS,
    CAPTCHA_EXPIRE_MINUTES,
    SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, SMTP_USE_SSL,
)
from app.models.auth import TokenBlacklist

logger = logging.getLogger(__name__)


# --------------------------------------------------------------------------- #
# Password hashing (bcrypt)
# --------------------------------------------------------------------------- #

def hash_password(plain_password: str) -> str:
    """Hash a plain-text password using bcrypt."""
    salt = bcrypt.gensalt()
    hashed = bcrypt.hashpw(plain_password.encode("utf-8"), salt)
    return hashed.decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plain-text password against its bcrypt hash."""
    return bcrypt.checkpw(
        plain_password.encode("utf-8"),
        hashed_password.encode("utf-8"),
    )


# --------------------------------------------------------------------------- #
# JWT token management — access + refresh tokens
# --------------------------------------------------------------------------- #

def create_access_token(
    uid: int,
    email: str,
    role: int,
    token_version: int = 0,
    expires_delta: Optional[timedelta] = None,
) -> tuple:
    """Create a short-lived JWT access token.

    Returns:
        Tuple of (token_string, expires_in_seconds).
    """
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)

    jti = secrets.token_hex(16)
    to_encode = {
        "sub": str(uid),
        "email": email,
        "role": role,
        "token_version": token_version,
        "type": "access",
        "jti": jti,
        "exp": expire,
        "iat": datetime.utcnow(),
    }

    token = jwt.encode(to_encode, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)
    expires_in = int((expire - datetime.utcnow()).total_seconds())
    return token, expires_in


def create_refresh_token(
    uid: int,
    token_version: int = 0,
    expires_delta: Optional[timedelta] = None,
) -> tuple:
    """Create a long-lived JWT refresh token.

    Returns:
        Tuple of (token_string, expires_in_seconds).
    """
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS)

    jti = secrets.token_hex(16)
    to_encode = {
        "sub": str(uid),
        "token_version": token_version,
        "type": "refresh",
        "jti": jti,
        "exp": expire,
        "iat": datetime.utcnow(),
    }

    token = jwt.encode(to_encode, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)
    expires_in = int((expire - datetime.utcnow()).total_seconds())
    return token, expires_in


def decode_token(token: str) -> Optional[dict]:
    """Decode and validate a JWT token (access or refresh).

    Returns:
        Decoded payload dict, or None if invalid/expired.
    """
    try:
        payload = jwt.decode(token, JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM])
        return payload
    except JWTError as e:
        logger.warning("JWT decode failed: %s", str(e))
        return None


# --------------------------------------------------------------------------- #
# Token blacklist (for logout)
# --------------------------------------------------------------------------- #

def is_token_blacklisted(db: Session, jti: str) -> bool:
    """Check if a token (by jti) is in the blacklist."""
    if not jti:
        return False
    record = db.query(TokenBlacklist).filter(TokenBlacklist.jti == jti).first()
    return record is not None


def blacklist_token(db: Session, jti: str, uid: int, expires_at: datetime) -> None:
    """Add a token to the blacklist (invalidate it)."""
    record = TokenBlacklist(
        jti=jti,
        uid=uid,
        expires_at=expires_at,
    )
    db.add(record)
    db.commit()


def cleanup_blacklist(db: Session) -> int:
    """Remove expired entries from the token blacklist.

    Returns:
        Number of entries removed.
    """
    now = datetime.utcnow()
    expired = db.query(TokenBlacklist).filter(TokenBlacklist.expires_at < now).all()
    count = len(expired)
    for record in expired:
        db.delete(record)
    if count:
        db.commit()
    return count


# --------------------------------------------------------------------------- #
# Email captcha utilities
# --------------------------------------------------------------------------- #

def generate_captcha_code() -> str:
    """Generate a 6-digit numeric captcha code."""
    return str(secrets.randbelow(900000) + 100000)


def generate_temp_password(length: int = 12) -> str:
    """Generate a temporary password containing letters and digits."""
    import string
    alphabet = string.ascii_letters + string.digits
    return ''.join(secrets.choice(alphabet) for _ in range(length))


def get_captcha_expiry() -> datetime:
    """Get captcha expiration time (5 minutes from now)."""
    return datetime.utcnow() + timedelta(minutes=CAPTCHA_EXPIRE_MINUTES)


def send_email_captcha(email: str, captcha_code: str, scene: str = "register") -> bool:
    """Send captcha code via email using SMTP.

    Args:
        email: Recipient email address.
        captcha_code: The captcha code to send.
        scene: register / reset_pwd.
    """
    subject = "【数见08】验证码"
    if scene == "reset_pwd":
        subject = "【数见08】重置密码验证码"
    elif scene == "login_code":
        subject = "【数见08】登录验证码"
    elif scene == "bind_email":
        subject = "【数见08】邮箱绑定验证码"

    body = f"""您好，

您的验证码为：{captcha_code}
验证码有效期为 {CAPTCHA_EXPIRE_MINUTES} 分钟，请勿泄露给他人。

-- 数见08
"""

    msg = MIMEMultipart()
    msg["From"] = SMTP_USER
    msg["To"] = email
    msg["Subject"] = subject
    msg.attach(MIMEText(body, "plain", "utf-8"))

    try:
        if SMTP_USE_SSL:
            server = smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=10)
        else:
            server = smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=10)
            server.starttls()

        server.login(SMTP_USER, SMTP_PASSWORD)
        server.sendmail(SMTP_USER, email, msg.as_string())
        server.quit()

        logger.info("Captcha email sent to %s successfully.", email)
        return True

    except Exception as e:
        logger.error("Failed to send email to %s: %s", email, str(e))
        return False


def send_temp_password_email(email: str, temp_password: str) -> bool:
    """Send a temporary login password to the user's email.

    Used by the forgot-password flow: after the user verifies their email
    captcha, a temporary password is generated, hashed, stored, and the
    plain-text version is emailed to the user.
    """
    subject = "【数见08】您的临时登录密码"

    body = f"""您好，

您的临时登录密码为：{temp_password}

请妥善保管，登录后请尽快修改密码。
该密码仅本次有效，请勿泄露给他人。

-- 数见08
"""

    msg = MIMEMultipart()
    msg["From"] = SMTP_USER
    msg["To"] = email
    msg["Subject"] = subject
    msg.attach(MIMEText(body, "plain", "utf-8"))

    try:
        if SMTP_USE_SSL:
            server = smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=15)
        else:
            server = smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=15)
            server.starttls()

        server.login(SMTP_USER, SMTP_PASSWORD)
        server.sendmail(SMTP_USER, email, msg.as_string())
        server.quit()

        logger.info("Temporary password email sent to %s successfully.", email)
        return True

    except Exception as e:
        logger.error("Failed to send temp password email to %s: %s", email, str(e))
        return False


# --------------------------------------------------------------------------- #
# Account notice email (login / binding notifications)
# --------------------------------------------------------------------------- #
def send_account_notice_email(email: str, title: str, lines: list[str]) -> bool:
    """Send a plain-text account notice email (best effort, never raises)."""
    subject = f"【数见08】{title}"
    body = "\n".join(lines) + "\n\n-- 数见08\n"

    msg = MIMEMultipart()
    msg["From"] = SMTP_USER
    msg["To"] = email
    msg["Subject"] = subject
    msg.attach(MIMEText(body, "plain", "utf-8"))

    try:
        if SMTP_USE_SSL:
            server = smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=15)
        else:
            server = smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=15)
            server.starttls()

        server.login(SMTP_USER, SMTP_PASSWORD)
        server.sendmail(SMTP_USER, email, msg.as_string())
        server.quit()

        logger.info("Account notice email sent to %s (%s).", email, title)
        return True

    except Exception as e:
        logger.error("Failed to send account notice to %s: %s", email, str(e))
        return False


# --------------------------------------------------------------------------- #
# Admin secret key generation
# --------------------------------------------------------------------------- #
def generate_admin_secret_key() -> str:
    """Generate a secure admin secret key (32-character hex)."""
    return secrets.token_hex(32)


# --------------------------------------------------------------------------- #
# Stranger-IP alert email (new visitor notification)
# --------------------------------------------------------------------------- #
def send_stranger_alert_email(event: dict) -> bool:
    """Send a "new visitor" alert email to the admin.

    Args:
        event: dict with keys ``ip``, ``geo``, ``geo_text``, ``path``,
            ``ua``, ``ts``.

    The recipient is ``ADMIN_EMAIL`` from config (the platform owner).
    Returns True on success.
    """
    from app.config import ADMIN_EMAIL

    ip = event.get("ip", "unknown")
    geo_text = event.get("geo_text") or "未知"
    geo = event.get("geo") or {}
    path = event.get("path", "/")
    ua = event.get("ua", "") or ""
    ts = event.get("ts", "")

    subject = f"【数见08】新访客告警 · {ip} ({geo_text})"

    body = f"""您好，

平台刚刚检测到一个**首次访问**的陌生 IP：

  ▸ 访客 IP  ：{ip}
  ▸ 归属地   ：{geo.get('country', '-')} / {geo.get('region', '-')} / {geo.get('city', '-')}
  ▸ 运营商   ：{geo.get('isp', '-')}
  ▸ 访问路径 ：{path}
  ▸ 访问时间 ：{ts}
  ▸ User-Agent：{ua[:300]}

如非预期访客，请登录后台查看完整访问日志：
  /analytics.html

-- 数见08 · 自动告警
"""
    msg = MIMEMultipart()
    msg["From"] = SMTP_USER
    msg["To"] = ADMIN_EMAIL
    msg["Subject"] = subject
    msg.attach(MIMEText(body, "plain", "utf-8"))

    try:
        if SMTP_USE_SSL:
            server = smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=15)
        else:
            server = smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=15)
            server.starttls()

        server.login(SMTP_USER, SMTP_PASSWORD)
        server.sendmail(SMTP_USER, [ADMIN_EMAIL], msg.as_string())
        server.quit()

        logger.info("Stranger alert email sent to %s for IP %s", ADMIN_EMAIL, ip)
        return True

    except Exception as e:
        logger.error("Failed to send stranger alert email to %s: %s", ADMIN_EMAIL, e)
        return False
