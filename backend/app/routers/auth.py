# -*- coding: utf-8 -*-
"""Authentication router — all auth-related API endpoints.

Endpoints (prefix /api/v1/auth):
    POST /register/captcha        — send registration captcha
    POST /register                — user registration (no auto-login)
    POST /login                   — email/password login → access + refresh token
    POST /reset-password/captcha  — send password-reset captcha
    POST /reset-password          — reset password with captcha (invalidates all tokens)
    POST /upgrade-admin           — [login] upgrade to admin via secret key
    POST /token/refresh           — refresh access token via refresh token
    POST /logout                  — [login] blacklist current access token
    GET  /me                      — [login] get current user info
"""

import logging

from fastapi import APIRouter, Depends, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session
from typing import Any, Optional

from app.database import get_db
from app.dependencies import rate_limit, get_current_user
from app.models.auth import User
from app.schemas.auth import (
    CaptchaRequest, RegisterRequest, LoginRequest,
    ResetPasswordRequest, ChangePasswordRequest,
    AdminUpgradeRequest, RefreshTokenRequest,
    UpdateUsernameRequest, UserInfoResponse,
    WechatLoginRequest, BindEmailRequest, EmailCodeLoginRequest,
)
from app.services import auth_service
from app.utils.response import success_response
from app.utils.exceptions import AuthException, ErrorCode, raise_error

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["Authentication"])

http_bearer = HTTPBearer(auto_error=False)


# --------------------------------------------------------------------------- #
# 1. Send registration captcha
# --------------------------------------------------------------------------- #
@router.post("/register/captcha")
async def send_register_captcha(
    request: Request,
    body: CaptchaRequest,
    db: Session = Depends(get_db),
    _: None = Depends(rate_limit),
) -> dict[str, Any]:
    """Send email captcha for user registration.

    Validates email format, checks email is not already registered,
    enforces 60-second interval per email.
    """
    data = auth_service.send_captcha(db, body.email, "register")
    return success_response(msg="验证码已发送到您的邮箱", data=data)


# --------------------------------------------------------------------------- #
# 2. User registration
# --------------------------------------------------------------------------- #
@router.post("/register")
async def register_user(
    request: Request,
    body: RegisterRequest,
    db: Session = Depends(get_db),
    _: None = Depends(rate_limit),
) -> dict[str, Any]:
    """Register a new user account.

    Requires a valid email captcha (one-time use, 5-minute expiry).
    Does NOT auto-login — user must navigate to login page.
    """
    data = auth_service.register_user(
        db, body.email, body.captcha, body.username, body.password,
    )
    return success_response(msg="注册成功，请前往登录页面登录", data=data)


# --------------------------------------------------------------------------- #
# 3. Login (email + password)
# --------------------------------------------------------------------------- #
@router.post("/login")
async def login_user(
    request: Request,
    body: LoginRequest,
    db: Session = Depends(get_db),
    _: None = Depends(rate_limit),
) -> dict[str, Any]:
    """Authenticate user with email and password.

    Returns access_token + refresh_token and user info (uid, username, role, credit_level).
    Implements login lockout: 5 consecutive failures → 15-minute lock.
    """
    data = auth_service.authenticate(db, body.email, body.password)
    return success_response(msg="登录成功", data=data)


# --------------------------------------------------------------------------- #
# 3b. 微信小程序一键登录
# --------------------------------------------------------------------------- #
@router.post("/wechat-login")
async def wechat_login(
    request: Request,
    body: WechatLoginRequest,
    db: Session = Depends(get_db),
    _: None = Depends(rate_limit),
) -> dict[str, Any]:
    """微信小程序登录：用 wx.login 的 code 换取 openid，自动建号/登录。

    AppSecret 仅在服务端使用，不会下发到客户端。
    返回 access_token / refresh_token；首次登录会自动创建账号。
    """
    data = await auth_service.wechat_login(db, body.code)
    return success_response(msg="登录成功", data=data)


# --------------------------------------------------------------------------- #
# 3c. 微信用户绑定邮箱（与网页版共用同一账号）
# --------------------------------------------------------------------------- #
@router.post("/bind-email/captcha")
async def send_bind_email_captcha(
    request: Request,
    body: CaptchaRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    _: None = Depends(rate_limit),
) -> dict[str, Any]:
    """向待绑定邮箱发送验证码（bind_email 场景）。"""
    data = auth_service.send_captcha(db, body.email, "bind_email")
    return success_response(msg="验证码已发送到您的邮箱", data=data)


@router.post("/bind-email")
async def bind_email(
    request: Request,
    body: BindEmailRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """微信用户绑定邮箱并设置密码，绑定后可与网页版登录同一账号。"""
    data = auth_service.bind_email(
        db, current_user, body.email, body.captcha, body.password,
    )
    return success_response(msg="邮箱绑定成功，可与网页版共用账号", data=data)


# --------------------------------------------------------------------------- #
# 3d. 邮箱验证码登录（免密码）
# --------------------------------------------------------------------------- #
@router.post("/login-code/captcha")
async def send_login_code_captcha(
    request: Request,
    body: CaptchaRequest,
    db: Session = Depends(get_db),
    _: None = Depends(rate_limit),
) -> dict[str, Any]:
    """向已注册邮箱发送登录验证码。"""
    data = auth_service.send_captcha(db, body.email, "login_code")
    return success_response(msg="验证码已发送到您的邮箱", data=data)


@router.post("/login-code")
async def login_with_email_code(
    request: Request,
    body: EmailCodeLoginRequest,
    db: Session = Depends(get_db),
    _: None = Depends(rate_limit),
) -> dict[str, Any]:
    """邮箱 + 验证码登录；成功后发送登录通知邮件。"""
    data = auth_service.login_with_email_code(db, body.email, body.captcha)
    return success_response(msg="登录成功", data=data)


# --------------------------------------------------------------------------- #
# 4. Send password-reset captcha
# --------------------------------------------------------------------------- #
@router.post("/reset-password/captcha")
async def send_reset_password_captcha(
    request: Request,
    body: CaptchaRequest,
    db: Session = Depends(get_db),
    _: None = Depends(rate_limit),
) -> dict[str, Any]:
    """Send email captcha for password reset."""
    data = auth_service.send_captcha(db, body.email, "reset_pwd")
    return success_response(msg="重置密码验证码已发送到您的邮箱", data=data)


# --------------------------------------------------------------------------- #
# 5. Reset password
# --------------------------------------------------------------------------- #
@router.post("/reset-password")
async def reset_password(
    request: Request,
    body: ResetPasswordRequest,
    db: Session = Depends(get_db),
    _: None = Depends(rate_limit),
) -> dict[str, Any]:
    """Reset password via email captcha.

    Verifies the captcha, then generates a temporary password, hashes it,
    stores it, and emails the plain text to the user. Returns auto-login
    tokens so the frontend can offer a direct jump to the user center's
    change-password page.
    """
    data = auth_service.reset_password(db, body.email, body.captcha)
    return success_response(msg="临时密码已发送至您的邮箱，请查收", data=data)


# --------------------------------------------------------------------------- #
# 5b. Change password (requires login + current password)
# --------------------------------------------------------------------------- #
@router.put("/change-password")
async def change_password(
    request: Request,
    body: ChangePasswordRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Change password for the logged-in user.

    Requires the current password. Limited to once per 30 days.
    All existing tokens are invalidated — the user must log in again.
    """
    auth_service.change_password(db, current_user, body.old_password, body.new_password)
    return success_response(msg="密码修改成功，请使用新密码重新登录")


# --------------------------------------------------------------------------- #
# 6. Upgrade to admin (requires login)
# --------------------------------------------------------------------------- #
@router.post("/upgrade-admin")
async def upgrade_to_admin(
    request: Request,
    body: AdminUpgradeRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Upgrade current user to admin role by providing a valid admin secret key.

    After upgrade, user must re-login to refresh their token with the new role.
    """
    data = auth_service.upgrade_admin(db, current_user, body.secret_key)
    return success_response(
        msg="管理员权限升级成功，请重新登录以刷新权限",
        data=data,
    )


# --------------------------------------------------------------------------- #
# 7. Refresh access token
# --------------------------------------------------------------------------- #
@router.post("/token/refresh")
async def refresh_token(
    request: Request,
    body: RefreshTokenRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Refresh (re-issue) an access token using a valid refresh token."""
    data = auth_service.refresh_access_token(db, body.refresh_token)
    return success_response(msg="令牌续期成功", data=data)


# --------------------------------------------------------------------------- #
# 8. Logout (requires login — blacklist current token)
# --------------------------------------------------------------------------- #
@router.post("/logout")
async def logout_user(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(http_bearer),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Logout current user by adding their access token to the blacklist."""
    if credentials is None:
        raise_error(ErrorCode.NOT_LOGGED_IN)

    auth_service.logout(db, credentials.credentials)
    return success_response(msg="退出登录成功")


# --------------------------------------------------------------------------- #
# 9. Get current user info (requires login)
# --------------------------------------------------------------------------- #
@router.get("/me")
async def get_me(current_user: User = Depends(get_current_user)) -> dict[str, Any]:
    """Return the current authenticated user's full info."""
    bound = auth_service.is_email_bound(current_user)
    return success_response(
        msg="success",
        data={
            "uid": current_user.uid,
            "email": current_user.email if bound else "",
            "email_bound": bound,
            "username": current_user.username,
            "display_name": f"{current_user.username}#{current_user.uid}",
            "role": current_user.role,
            "credit_level": current_user.credit_level,
            "status": current_user.status,
            "created_at": current_user.created_at.isoformat() if current_user.created_at else None,
            "last_password_change_at": (
                current_user.last_password_change_at.isoformat()
                if current_user.last_password_change_at else None
            ),
        },
    )


# --------------------------------------------------------------------------- #
# 10. Update nickname (requires login)
# --------------------------------------------------------------------------- #
@router.put("/profile/username")
async def update_username(
    request: Request,
    body: UpdateUsernameRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Update the current user's display nickname.

    Nicknames allow duplicates — no uniqueness check.
    Validates: 2~16 chars, Chinese/English/digits/underscore/hyphen only,
    no sensitive words.
    """
    data = auth_service.update_username(db, current_user, body.username)
    return success_response(msg="昵称修改成功", data=data)
