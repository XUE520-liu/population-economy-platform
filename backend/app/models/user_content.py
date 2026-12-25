# -*- coding: utf-8 -*-
"""SQLAlchemy models for user-generated content.

Tables:
    user_favorites — account-level favorites (news, …), unique per user/item
    feedbacks      — user feedback submitted from web / mini program
"""

from datetime import datetime

from app.utils.timeutil import utcnow

from sqlalchemy import (
    BigInteger, DateTime, Index, Integer, SmallInteger, String, Text, UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base

# SQLite requires the Integer variant for autoincrement on BIGINT
BigIntegerSqlite = BigInteger().with_variant(Integer, "sqlite")


class UserFavorite(Base):
    """收藏记录 —— 同一用户对同一内容只保留一条。"""

    __tablename__ = "user_favorites"
    __table_args__ = (
        UniqueConstraint("user_uid", "item_type", "item_id", name="uq_user_favorite"),
        # 我的收藏：user_uid + item_type 过滤，created_at 倒序
        Index("ix_user_favorites_user_type_created", "user_uid", "item_type", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_uid: Mapped[int] = mapped_column(
        BigIntegerSqlite, nullable=False, comment="用户 uid",
    )
    item_type: Mapped[str] = mapped_column(
        String(20), nullable=False, default="news", comment="内容类型，如 news",
    )
    item_id: Mapped[str] = mapped_column(
        String(64), nullable=False, comment="内容 ID（与各端内容主键一致）",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow,
    )


class Feedback(Base):
    """用户反馈 —— 未登录用户也可提交，登录用户可查看历史。"""

    __tablename__ = "feedbacks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_uid: Mapped[int] = mapped_column(
        BigIntegerSqlite, nullable=True, index=True, comment="提交者 uid，匿名提交为空",
    )
    email: Mapped[str] = mapped_column(
        String(128), nullable=True, comment="提交时账号邮箱（如有）",
    )
    content: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=0,
        comment="0=待处理 1=已处理 2=已忽略",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow,
    )
