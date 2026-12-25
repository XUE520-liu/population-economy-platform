# -*- coding: utf-8 -*-
"""配置校验层（P1-6 第一阶段）。

定位：**只做校验与开关聚合**，不替换 ``app/config.py`` 的取值职责。
这样可以先把"配置错误在启动期暴露"这件事落地，而不牵动 24 处既有引用。

后续 P2 迁移时，把 ``config.py`` 的赋值改为 ``from app.settings import settings``
即可平滑收敛到单一配置入口。
"""
from __future__ import annotations

import logging
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_PLACEHOLDER_PREFIXES = ("change-me", "changeme", "CHANGE-ME", "your-")
_PLACEHOLDER_EXACT = {"", "admin@example.com", "change-me", "CHANGE-ME-set-via-env-or-.env"}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(_PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- 运行环境 ---
    app_env: Literal["dev", "staging", "prod"] = "dev"
    host: str = "0.0.0.0"
    port: int = 8000

    # --- 可观测性开关 ---
    log_level: str = "INFO"
    log_json: bool = False
    metrics_enabled: bool = True
    access_log_enabled: bool = True
    # 访问日志保留天数：0 = 不自动清理（默认）；生产建议 30
    access_log_retention_days: int = Field(default=0, ge=0)

    # --- 反向代理 —— 可信代理 IP/CIDR 列表（逗号分隔，* 表示信任所有）---
    # 仅当直连对端属于可信代理时才采信 X-Forwarded-For，否则用对端地址，
    # 避免客户端伪造 XFF 绕过限流或污染统计。
    # 默认仅信任本机回环（nginx / cloudflared 与 app 同机部署的常见形态）。
    trusted_proxies: str = "127.0.0.1,::1"

    # --- 安全相关（必填项在 prod 校验）---
    # 默认值沿用历史占位值，prod 校验会识别为占位符并拒绝启动
    jwt_secret_key: str = "CHANGE-ME-set-via-env-or-.env"
    admin_password: str = "change-me"
    admin_email: str = "admin@example.com"
    admin_username: str = "管理员"

    # --- 邮件（验证码 / 临时密码 / 通知）---
    smtp_host: str = "smtp.qq.com"
    smtp_port: int = 465
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_use_ssl: bool = True

    # --- AI 助手（DashScope / Qwen）---
    ai_api_key: str = ""
    ai_chat_model: str = "qwen-plus"
    ai_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    ai_max_tokens: int = 800
    ai_temperature: float = 0.3
    ai_request_timeout: int = 30
    ai_history_max_turns: int = 10

    # --- 微信小程序登录 ---
    wechat_miniprogram_appid: str = ""
    wechat_miniprogram_secret: str = ""
    wechat_request_timeout: int = 10

    # --- 和风天气（QWeather Ed25519 JWT）---
    qweather_kid: str = "C9PREEW2FD"
    qweather_iss: str = ""
    qweather_sub: str = ""
    qweather_api_host: str = "devapi.qweather.com"

    # --- 高德（逆地理 / IP 定位）---
    gaode_api_key: str = ""

    # --- 可选基础设施 ---
    redis_url: str = ""

    # --- 就绪探针阈值 ---
    disk_min_free_mb: int = Field(default=512, ge=1)

    @field_validator("log_level")
    @classmethod
    def _upper_level(cls, value: str) -> str:
        level = value.upper()
        if level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError(f"非法日志级别: {value}")
        return level

    @property
    def is_prod(self) -> bool:
        return self.app_env == "prod"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


def _is_placeholder(value: str) -> bool:
    if value is None:
        return True
    v = value.strip()
    if v in _PLACEHOLDER_EXACT:
        return True
    return any(v.lower().startswith(p.lower()) for p in _PLACEHOLDER_PREFIXES)


def collect_problems(settings: Settings | None = None) -> tuple[list[str], list[str]]:
    """返回 (致命问题, 告警)。

    致命问题在 prod 环境会阻止启动；dev 环境仅告警，方便本地调试。
    """
    s = settings or get_settings()
    fatal: list[str] = []
    warn: list[str] = []

    # JWT 签名密钥
    if _is_placeholder(s.jwt_secret_key) or len(s.jwt_secret_key) < 32:
        msg = "JWT_SECRET_KEY 为空、为占位值或长度不足 32 位"
        (fatal if s.is_prod else warn).append(msg)

    # 管理员口令
    if _is_placeholder(s.admin_password) or len(s.admin_password) < 8:
        msg = "ADMIN_PASSWORD 为空、为占位值或长度不足 8 位（仅影响首次初始化）"
        (fatal if s.is_prod else warn).append(msg)

    # 生产环境的管理员邮箱不应是示例地址
    if s.is_prod and _is_placeholder(s.admin_email):
        warn.append("ADMIN_EMAIL 仍为示例地址，请改为真实邮箱")

    # 可选能力缺失 → 告警（不阻塞启动）
    if not (s.qweather_iss and s.qweather_sub):
        warn.append("和风天气未配置（QWEATHER_ISS/SUB）：天气与逆地理功能降级")
    elif not s.qweather_api_host:
        warn.append("QWEATHER_API_HOST 为空：新控制台项目必须在 .env 指定专属 API Host")
    if not s.gaode_api_key:
        warn.append("GAODE_API_KEY 为空：IP 定位与逆地理不可用")
    if not s.redis_url:
        warn.append("REDIS_URL 为空：限流使用进程内实现，仅支持单实例部署")
    if not s.smtp_password:
        warn.append("SMTP_PASSWORD 为空：邮箱验证码不可用")

    return fatal, warn


def validate_runtime(settings: Settings | None = None) -> None:
    """启动期校验。prod 下存在致命问题时抛 RuntimeError 终止启动。"""
    s = settings or get_settings()
    fatal, warn = collect_problems(s)
    for item in warn:
        logger.warning("[config] %s", item)
    if fatal:
        detail = "\n  - ".join(fatal)
        if s.is_prod:
            raise RuntimeError(f"生产环境配置校验失败，拒绝启动：\n  - {detail}")
        for item in fatal:
            logger.warning("[config] (dev 模式放行) %s", item)
