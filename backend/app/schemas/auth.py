# -*- coding: utf-8 -*-
"""Pydantic v2 schemas for auth module request/response validation."""

import re
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, field_validator


# --------------------------------------------------------------------------- #
# Shared validators
# --------------------------------------------------------------------------- #

_EMAIL_PATTERN = r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$"

# Nickname: 2~16 chars, only Chinese/English/digits/underscore/hyphen
_NICKNAME_PATTERN = r"^[\u4e00-\u9fa5a-zA-Z0-9_-]+$"


def _validate_password(v: str) -> str:
    """Password must be 8-128 chars and contain at least 2 of: letters, digits, special."""
    if len(v) < 8:
        raise ValueError("密码至少8个字符")
    if len(v) > 128:
        raise ValueError("密码最多128个字符")
    types = sum([
        bool(re.search(r"[A-Za-z]", v)),
        bool(re.search(r"[0-9]", v)),
        bool(re.search(r"[^A-Za-z0-9]", v)),
    ])
    if types < 2:
        raise ValueError("密码需包含字母、数字、特殊字符中的至少两类")
    return v


def _validate_email(v: str) -> str:
    if not re.match(_EMAIL_PATTERN, v):
        raise ValueError("邮箱格式不正确")
    return v.lower()


def _validate_nickname(v: str) -> str:
    """Nickname: 2~16 chars, only Chinese/English/digits/underscore/hyphen.

    - Auto-trims leading/trailing whitespace.
    - Rejects spaces, emoji, and other special characters.
    - Checks for sensitive words.
    """
    from app.utils.sensitive import contains_sensitive

    v = v.strip()
    if len(v) < 2:
        raise ValueError("昵称至少2个字符")
    if len(v) > 16:
        raise ValueError("昵称最多16个字符")
    if not re.match(_NICKNAME_PATTERN, v):
        raise ValueError("昵称仅允许中英文、数字、下划线和横杠")
    if contains_sensitive(v):
        raise ValueError("昵称包含敏感词，请修改")
    return v


def _validate_captcha(v: str) -> str:
    if not v or len(v) != 6:
        raise ValueError("验证码为6位数字")
    return v.strip()


# --------------------------------------------------------------------------- #
# Request schemas
# --------------------------------------------------------------------------- #

class CaptchaRequest(BaseModel):
    """Send captcha code request (for registration or password reset)."""
    email: str

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        return _validate_email(v)


class RegisterRequest(BaseModel):
    """User registration request."""
    email: str
    captcha: str
    username: str
    password: str

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        return _validate_email(v)

    @field_validator("username")
    @classmethod
    def validate_username(cls, v: str) -> str:
        return _validate_nickname(v)

    @field_validator("password")
    @classmethod
    def validate_password(cls, v: str) -> str:
        return _validate_password(v)

    @field_validator("captcha")
    @classmethod
    def validate_captcha(cls, v: str) -> str:
        return _validate_captcha(v)


class LoginRequest(BaseModel):
    """User login request."""
    email: str
    password: str

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        return _validate_email(v)


class ChangePasswordRequest(BaseModel):
    """Logged-in user changes password: requires the current password."""
    old_password: str
    new_password: str

    @field_validator("new_password")
    @classmethod
    def validate_new_password(cls, v: str) -> str:
        return _validate_password(v)

    @field_validator("old_password")
    @classmethod
    def validate_old_password(cls, v: str) -> str:
        if not v:
            raise ValueError("请输入原密码")
        return v


class ResetPasswordRequest(BaseModel):
    """Reset password request: verify captcha, then a temporary password is emailed.

    The user is NOT asked to set a new password directly. After captcha
    verification the backend generates a temporary password, hashes it, and
    emails the plain text to the user. The user can then log in with it or
    proceed to the user center to change it.
    """
    email: str
    captcha: str

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        return _validate_email(v)

    @field_validator("captcha")
    @classmethod
    def validate_captcha(cls, v: str) -> str:
        return _validate_captcha(v)


class AdminUpgradeRequest(BaseModel):
    """Admin role upgrade request (logged-in user provides secret key)."""
    secret_key: str

    @field_validator("secret_key")
    @classmethod
    def validate_secret_key(cls, v: str) -> str:
        if not v or len(v.strip()) < 16:
            raise ValueError("管理员密钥格式不正确")
        return v.strip()


class RefreshTokenRequest(BaseModel):
    """Token refresh request."""
    refresh_token: str


class WechatLoginRequest(BaseModel):
    """微信小程序一键登录请求（code 来自 Taro.login）。"""
    code: str

    @field_validator("code")
    @classmethod
    def validate_code(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("缺少微信登录凭证 code")
        return v


class EmailCodeLoginRequest(BaseModel):
    """邮箱验证码登录请求。"""
    email: str
    captcha: str

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        return _validate_email(v)

    @field_validator("captcha")
    @classmethod
    def validate_captcha(cls, v: str) -> str:
        return _validate_captcha(v)


class BindEmailRequest(BaseModel):
    """微信用户绑定邮箱并设置密码，用于与网页版共用同一账号。"""
    email: str
    captcha: str
    password: str

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        return _validate_email(v)

    @field_validator("password")
    @classmethod
    def validate_password(cls, v: str) -> str:
        return _validate_password(v)

    @field_validator("captcha")
    @classmethod
    def validate_captcha(cls, v: str) -> str:
        return _validate_captcha(v)


class UpdateUsernameRequest(BaseModel):
    """Update nickname request (logged-in user changes their display name)."""
    username: str

    @field_validator("username")
    @classmethod
    def validate_username(cls, v: str) -> str:
        return _validate_nickname(v)


class UpdateCreditRequest(BaseModel):
    """Admin updates user credit level."""
    target_uid: int
    credit_level: int

    @field_validator("credit_level")
    @classmethod
    def validate_credit_level(cls, v: int) -> int:
        if v not in (0, 1, 2):
            raise ValueError("诚信等级必须为0、1或2")
        return v


class UpdateStatusRequest(BaseModel):
    """Admin updates user status (ban / unban)."""
    target_uid: int
    status: int

    @field_validator("status")
    @classmethod
    def validate_status(cls, v: int) -> int:
        if v not in (0, 1):
            raise ValueError("状态值必须为0或1")
        return v


# --------------------------------------------------------------------------- #
# Response schemas
# --------------------------------------------------------------------------- #

class UserInfoResponse(BaseModel):
    """User info returned by login / /me endpoints."""
    uid: int
    email: str
    username: str
    role: int
    credit_level: int
    status: int
    created_at: datetime

    model_config = {"from_attributes": True}


class AdminUserListItem(BaseModel):
    """User list item for admin panel."""
    uid: int
    email: str
    username: str
    role: int
    credit_level: int
    status: int
    created_at: datetime

    model_config = {"from_attributes": True}
