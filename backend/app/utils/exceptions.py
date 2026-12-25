# -*- coding: utf-8 -*-
"""Global exception handler for the auth module.

Provides a custom AuthException and a FastAPI exception handler
that converts all auth-related errors into the unified response format.
"""

from typing import Any, Dict, NoReturn, Optional, Tuple


class AuthException(Exception):
    """Custom authentication/business logic exception.

    Attributes:
        code: HTTP-compatible error code.
        msg: Human-readable error message.
        data: Optional error details.
    """

    def __init__(
        self,
        msg: str = "Authentication error",
        code: int = 400,
        data: Optional[Dict[str, Any]] = None,
    ) -> None:
        self.msg = msg
        self.code = code
        self.data = data
        super().__init__(self.msg)


# --------------------------------------------------------------------------- #
# Predefined error codes / messages
# --------------------------------------------------------------------------- #

class ErrorCode:
    """统一错误码表：``(HTTP 状态码, 中文文案)``。

    ``raise_error(ErrorCode.XXX)`` 会据此构造 ``AuthException``。
    """

    # Auth errors
    CAPTCHA_INVALID = (400, "验证码无效或已失效")
    CAPTCHA_EXPIRED = (400, "验证码已过期")
    CAPTCHA_SEND_TOO_FREQUENT = (429, "验证码发送过于频繁，请60秒后重试")
    EMAIL_SEND_FAILED = (502, "验证码邮件发送失败，请稍后重试或联系管理员")
    PASSWORD_MISMATCH = (401, "邮箱或密码错误")
    OLD_PASSWORD_MISMATCH = (400, "原密码不正确")
    PASSWORD_SAME_AS_OLD = (400, "新密码不能与原密码相同")
    PASSWORD_CHANGE_TOO_FREQUENT = (429, "密码每30天仅可修改一次")
    ACCOUNT_NOT_FOUND = (404, "账号不存在")
    ACCOUNT_ALREADY_EXISTS = (409, "该邮箱已被注册")
    ACCOUNT_BANNED = (403, "账号已被封禁")
    ACCOUNT_LOCKED = (429, "登录失败次数过多，请稍后再试")
    EMAIL_FORMAT_INVALID = (400, "邮箱格式不正确")
    PASSWORD_FORMAT_INVALID = (400, "密码格式不符合要求")
    NOT_LOGGED_IN = (401, "请先登录")
    PERMISSION_DENIED = (403, "权限不足")
    TOKEN_EXPIRED = (401, "登录已过期，请重新登录")
    TOKEN_INVALID = (401, "令牌无效")
    TOKEN_VERSION_MISMATCH = (401, "登录状态已变更，请重新登录")
    TOKEN_BLACKLISTED = (401, "令牌已失效")
    SECRET_KEY_INVALID = (400, "管理员密钥无效")
    SECRET_KEY_DISABLED = (400, "管理员密钥已失效")
    SECRET_KEY_USED = (400, "管理员密钥已被使用")
    RATE_LIMITED = (429, "请求过于频繁，请稍后再试")
    CREDIT_LEVEL_INVALID = (400, "诚信等级必须为0、1或2")
    STATUS_INVALID = (400, "状态值必须为0或1")
    UID_NOT_FOUND = (404, "用户不存在")
    ALREADY_ADMIN = (400, "您已经是管理员")
    PARAM_ERROR = (400, "参数错误")
    WECHAT_LOGIN_FAILED = (502, "微信登录失败，请稍后重试")
    WECHAT_CODE_INVALID = (400, "微信登录凭证已失效，请重试；若在电脑预览/浏览器环境测试，请改用邮箱登录")
    WECHAT_NOT_CONFIGURED = (500, "微信登录未配置，请联系管理员")
    EMAIL_ALREADY_BOUND = (400, "当前账号已绑定邮箱")


def raise_error(error_tuple: Tuple[int, str], data: Optional[Dict[str, Any]] = None) -> NoReturn:
    """Raise an AuthException from an ErrorCode tuple.

    Args:
        error_tuple: (code, msg) from ErrorCode class.
        data: Optional additional error details.

    Raises:
        AuthException: 始终抛出，调用点无需再 return。
    """
    code, msg = error_tuple
    raise AuthException(msg=msg, code=code, data=data)
