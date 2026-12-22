# -*- coding: utf-8 -*-
"""SQLAlchemy models for the auth module.

Four tables:
    users            — core user data with role, credit level, status
    email_captcha    — one-time email verification codes (deleted after use)
    admin_secret_key — upgrade keys for promoting users to admin
    token_blacklist  — invalidated JWT tokens (for logout)
"""

from datetime import datetime

from sqlalchemy import (
    String, Integer, BigInteger, SmallInteger, DateTime,
)
# For SQLite, BigInteger autoincrement requires Integer variant
BigIntegerSqlite = BigInteger().with_variant(Integer, "sqlite")
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


# --------------------------------------------------------------------------- #
# Role / credit / status constants
# --------------------------------------------------------------------------- #
ROLE_USER = 0
ROLE_ADMIN = 1
ROLE_JURY = 2

CREDIT_UNCLASSIFIED = 0   # 未分类
CREDIT_HIGH = 1           # 高诚信
CREDIT_LOW = 2            # 低诚信

STATUS_BANNED = 0         # 封禁
STATUS_ACTIVE = 1         # 正常

CAPTCHA_SCENE_REGISTER = "register"
CAPTCHA_SCENE_RESET_PWD = "reset_pwd"
CAPTCHA_SCENE_BIND_EMAIL = "bind_email"
CAPTCHA_SCENE_LOGIN_CODE = "login_code"


class User(Base):
    """User table — stores core account info, role, credit level, password hash."""

    __tablename__ = "users"

    uid: Mapped[int] = mapped_column(
        BigIntegerSqlite, primary_key=True, autoincrement=True,
        comment="System unique identifier (auto-increment BIGINT)",
    )
    email: Mapped[str] = mapped_column(
        String(128), unique=True, nullable=False, index=True,
        comment="Email — unique login credential",
    )
    username: Mapped[str] = mapped_column(
        String(64), nullable=False, default="user",
        comment="Display nickname (allows duplicates, not used for login)",
    )
    password_hash: Mapped[str] = mapped_column(
        String(255), nullable=False,
        comment="bcrypt hashed password",
    )
    wechat_openid: Mapped[str] = mapped_column(
        String(64), nullable=True, unique=True, index=True,
        comment="微信小程序 openid（微信一键登录用户）",
    )
    role: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=ROLE_USER,
        comment="0=normal user, 1=admin, 2=jury (大众评审员)",
    )
    credit_level: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=CREDIT_UNCLASSIFIED,
        comment="0=unclassified, 1=high credit, 2=low credit",
    )
    reputation_score: Mapped[int] = mapped_column(
        Integer, nullable=False, default=100,
        comment="用户信誉分 0-100，初始100",
    )
    last_penalty_time: Mapped[datetime] = mapped_column(
        DateTime, nullable=True,
        comment="上次被扣分时间，用于自动回血",
    )
    jury_eligible: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=0,
        comment="是否具备评审员资格：0=否, 1=是",
    )
    status: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=STATUS_ACTIVE,
        comment="0=banned, 1=active",
    )
    token_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0,
        comment="Incremented on password change to invalidate old tokens",
    )
    last_password_change_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=True,
        comment="上次修改密码时间，用于限制 30 天内只能修改一次",
    )
    failed_login_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0,
        comment="Consecutive failed login attempts",
    )
    locked_until: Mapped[datetime] = mapped_column(
        DateTime, nullable=True,
        comment="Account locked until this time (after too many failures)",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow,
        onupdate=datetime.utcnow,
    )


class EmailCaptcha(Base):
    """Email captcha table — one-time verification codes.

    Records are DELETED immediately after successful verification.
    """

    __tablename__ = "email_captcha"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(
        String(128), nullable=False, index=True,
    )
    code: Mapped[str] = mapped_column(
        String(10), nullable=False,
    )
    scene: Mapped[str] = mapped_column(
        String(20), nullable=False,
        comment="register / reset_pwd",
    )
    expire_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow,
    )


class AdminSecretKey(Base):
    """Admin secret key table — stores keys for upgrading users to admin role."""

    __tablename__ = "admin_secret_key"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    secret_key: Mapped[str] = mapped_column(
        String(64), unique=True, nullable=False, index=True,
    )
    remark: Mapped[str] = mapped_column(
        String(255), nullable=True,
        comment="Remark / description for this key",
    )
    enable: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=1,
        comment="1=enabled, 0=disabled",
    )
    used_by: Mapped[int] = mapped_column(
        BigIntegerSqlite, nullable=True,
        comment="UID of the user who used this key",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow,
    )
    used_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=True,
    )


class TokenBlacklist(Base):
    """Token blacklist — stores invalidated JWT tokens for logout.

    Tokens are checked against this table on every authenticated request.
    Expired entries can be periodically cleaned up.
    """

    __tablename__ = "token_blacklist"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    jti: Mapped[str] = mapped_column(
        String(64), unique=True, nullable=False, index=True,
        comment="JWT ID (unique per token)",
    )
    uid: Mapped[int] = mapped_column(
        BigIntegerSqlite, nullable=False, index=True,
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False,
        comment="Original token expiry — entry can be removed after this",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow,
    )
