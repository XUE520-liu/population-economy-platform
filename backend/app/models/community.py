# -*- coding: utf-8 -*-
"""SQLAlchemy models for the community module.

Tables:
    posts             — user-created posts with visibility, status, counters
    post_images       — images attached to posts (multiple, ordered)
    comments          — 3-level nested comments on posts
    likes             — unique like records for posts/comments
    bookmarks         — unique bookmark records for posts
    reports           — user reports (mild/high severity) with status flow
    jury_votes        — anonymous jury votes on mild reports
    reputation_logs   — reputation score change history
    audit_logs        — operation audit trail (immutable)
    blocked_users     — user-block relationships
    notifications     — user-facing notifications
    system_configs    — admin-configurable key-value settings
"""

from datetime import datetime

from sqlalchemy import (
    String, Integer, BigInteger, SmallInteger, DateTime, Text, UniqueConstraint, Index,
)
BigIntegerSqlite = BigInteger().with_variant(Integer, "sqlite")
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


# --------------------------------------------------------------------------- #
# Status / visibility / severity constants
# --------------------------------------------------------------------------- #
POST_VISIBILITY_PRIVATE = 0
POST_VISIBILITY_PUBLIC = 1

POST_STATUS_DELETED = 0
POST_STATUS_NORMAL = 1
POST_STATUS_PENDING_REVIEW = 2
POST_STATUS_AUTO_COLLAPSED = 3

COMMENT_STATUS_DELETED = 0
COMMENT_STATUS_NORMAL = 1
COMMENT_STATUS_AUTO_COLLAPSED = 2
COMMENT_STATUS_PENDING_REVIEW = 3

REPORT_SEVERITY_MILD = 0
REPORT_SEVERITY_HIGH = 1

REPORT_STATUS_PENDING = 0
REPORT_STATUS_JURY_VOTING = 1
REPORT_STATUS_ADMIN_REVIEW = 2
REPORT_STATUS_RESOLVED = 3
REPORT_STATUS_DISMISSED = 4

JURY_VOTE_YES = 1
JURY_VOTE_NO = 0

# --------------------------------------------------------------------------- #
# Post
# --------------------------------------------------------------------------- #
class Post(Base):
    """User-created post with title, content, images, visibility, status."""

    __tablename__ = "posts"

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, autoincrement=True,
    )
    author_uid: Mapped[int] = mapped_column(
        BigIntegerSqlite, nullable=False, index=True,
        comment="UID of the post author",
    )
    title: Mapped[str] = mapped_column(
        String(200), nullable=False,
    )
    content: Mapped[str] = mapped_column(
        Text, nullable=False,
    )
    visibility: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=POST_VISIBILITY_PUBLIC,
        comment="0=private, 1=public",
    )
    status: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=POST_STATUS_NORMAL,
        comment="0=deleted, 1=normal, 2=pending_review, 3=auto_collapsed",
    )
    like_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0,
    )
    bookmark_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0,
    )
    comment_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0,
    )
    view_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow,
        onupdate=datetime.utcnow,
    )


class PostImage(Base):
    """Images attached to a post (multiple, ordered)."""

    __tablename__ = "post_images"

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, autoincrement=True,
    )
    post_id: Mapped[int] = mapped_column(
        Integer, nullable=False, index=True,
    )
    image_url: Mapped[str] = mapped_column(
        String(500), nullable=False,
    )
    sort_order: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow,
    )


# --------------------------------------------------------------------------- #
# Comment (3-level nesting)
# --------------------------------------------------------------------------- #
class Comment(Base):
    """Comment on a post, supports 3-level nesting (depth 0/1/2).

    depth 0: top-level comment directly on the post (parent_id = None)
    depth 1: reply to a top-level comment (parent_id = comment id of level 0)
    depth 2: reply to a level-1 comment (parent_id = comment id of level 1)
    """

    __tablename__ = "comments"

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, autoincrement=True,
    )
    post_id: Mapped[int] = mapped_column(
        Integer, nullable=False, index=True,
    )
    author_uid: Mapped[int] = mapped_column(
        BigIntegerSqlite, nullable=False, index=True,
    )
    parent_id: Mapped[int | None] = mapped_column(
        Integer, nullable=True, index=True,
        comment="Parent comment id (None for top-level)",
    )
    reply_to_user_uid: Mapped[int | None] = mapped_column(
        BigIntegerSqlite, nullable=True,
        comment="UID of the user being replied to",
    )
    content: Mapped[str] = mapped_column(
        Text, nullable=False,
    )
    depth: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=0,
        comment="0=top, 1=level2, 2=level3 (max 3 levels)",
    )
    status: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=COMMENT_STATUS_NORMAL,
        comment="0=deleted, 1=normal, 2=auto_collapsed, 3=pending_review",
    )
    like_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow,
        onupdate=datetime.utcnow,
    )


# --------------------------------------------------------------------------- #
# Like & Bookmark
# --------------------------------------------------------------------------- #
class Like(Base):
    """Like record — unique per (user, target_type, target_id)."""

    __tablename__ = "likes"
    __table_args__ = (
        UniqueConstraint("user_uid", "target_type", "target_id", name="uq_like"),
    )

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, autoincrement=True,
    )
    user_uid: Mapped[int] = mapped_column(
        BigIntegerSqlite, nullable=False, index=True,
    )
    target_type: Mapped[str] = mapped_column(
        String(20), nullable=False,
        comment="post / comment",
    )
    target_id: Mapped[int] = mapped_column(
        Integer, nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow,
    )


class Bookmark(Base):
    """Bookmark record — unique per (user, post)."""

    __tablename__ = "bookmarks"
    __table_args__ = (
        UniqueConstraint("user_uid", "post_id", name="uq_bookmark"),
    )

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, autoincrement=True,
    )
    user_uid: Mapped[int] = mapped_column(
        BigIntegerSqlite, nullable=False, index=True,
    )
    post_id: Mapped[int] = mapped_column(
        Integer, nullable=False, index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow,
    )


# --------------------------------------------------------------------------- #
# Report & Jury
# --------------------------------------------------------------------------- #
class Report(Base):
    """User report on content (post or comment).

    Severity determines flow:
      - MILD: enters jury voting pool, then admin final review
      - HIGH: goes directly to admin queue
    """

    __tablename__ = "reports"

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, autoincrement=True,
    )
    reporter_uid: Mapped[int] = mapped_column(
        BigIntegerSqlite, nullable=False, index=True,
    )
    target_type: Mapped[str] = mapped_column(
        String(20), nullable=False,
        comment="post / comment",
    )
    target_id: Mapped[int] = mapped_column(
        Integer, nullable=False, index=True,
    )
    reason: Mapped[str] = mapped_column(
        String(500), nullable=False,
    )
    reason_type: Mapped[str] = mapped_column(
        String(50), nullable=True,
        comment="Predefined category: spam/abuse/pornography/other",
    )
    severity: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=REPORT_SEVERITY_MILD,
        comment="0=mild, 1=high",
    )
    status: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=REPORT_STATUS_PENDING,
        comment="0=pending, 1=jury_voting, 2=admin_review, 3=resolved, 4=dismissed",
    )
    jury_yes_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0,
    )
    jury_no_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0,
    )
    jury_required_count: Mapped[int] = mapped_column(
        Integer, nullable=True,
        comment="Required yes votes to pass (e.g. 3 of 5)",
    )
    jury_quorum: Mapped[int] = mapped_column(
        Integer, nullable=True,
        comment="Minimum total votes needed (e.g. 5)",
    )
    jury_deadline: Mapped[datetime] = mapped_column(
        DateTime, nullable=True,
    )
    admin_decision: Mapped[int | None] = mapped_column(
        SmallInteger, nullable=True,
        comment="0=not_violation, 1=violation",
    )
    admin_penalty: Mapped[str] = mapped_column(
        String(500), nullable=True,
        comment="Admin penalty details: delete, collapse, deduct_points, ban",
    )
    admin_note: Mapped[str] = mapped_column(
        String(500), nullable=True,
    )
    resolved_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow,
    )


class JuryVote(Base):
    """Anonymous jury vote on a mild report.

    Unique per (report, juror) — each juror votes once.
    """

    __tablename__ = "jury_votes"
    __table_args__ = (
        UniqueConstraint("report_id", "juror_uid", name="uq_jury_vote"),
    )

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, autoincrement=True,
    )
    report_id: Mapped[int] = mapped_column(
        Integer, nullable=False, index=True,
    )
    juror_uid: Mapped[int] = mapped_column(
        BigIntegerSqlite, nullable=False, index=True,
    )
    vote: Mapped[int] = mapped_column(
        SmallInteger, nullable=False,
        comment="0=not_violation, 1=violation",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow,
    )


# --------------------------------------------------------------------------- #
# Reputation & Audit
# --------------------------------------------------------------------------- #
class ReputationLog(Base):
    """Reputation score change history for each user."""

    __tablename__ = "reputation_logs"

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, autoincrement=True,
    )
    user_uid: Mapped[int] = mapped_column(
        BigIntegerSqlite, nullable=False, index=True,
    )
    change_type: Mapped[str] = mapped_column(
        String(30), nullable=False,
        comment="penalty / recovery / manual / initial",
    )
    change_amount: Mapped[int] = mapped_column(
        Integer, nullable=False,
        comment="Positive for recovery, negative for penalty",
    )
    reason: Mapped[str] = mapped_column(
        String(500), nullable=True,
    )
    related_type: Mapped[str] = mapped_column(
        String(30), nullable=True,
        comment="post / comment / report / admin",
    )
    related_id: Mapped[int] = mapped_column(
        Integer, nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow,
    )


class AuditLog(Base):
    """Immutable operation audit log for key actions."""

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, autoincrement=True,
    )
    operator_uid: Mapped[int] = mapped_column(
        BigIntegerSqlite, nullable=False, index=True,
    )
    action: Mapped[str] = mapped_column(
        String(50), nullable=False,
        comment="create_post / delete_post / create_comment / report / penalty / config_change / ...",
    )
    target_type: Mapped[str] = mapped_column(
        String(30), nullable=False,
    )
    target_id: Mapped[int] = mapped_column(
        Integer, nullable=False,
    )
    before_value: Mapped[str] = mapped_column(
        Text, nullable=True,
        comment="JSON string of state before change",
    )
    after_value: Mapped[str] = mapped_column(
        Text, nullable=True,
        comment="JSON string of state after change",
    )
    ip_address: Mapped[str] = mapped_column(
        String(50), nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow,
    )


# --------------------------------------------------------------------------- #
# Blocked User
# --------------------------------------------------------------------------- #
class BlockedUser(Base):
    """User-block relationship — prevents the blocked user from interacting."""

    __tablename__ = "blocked_users"
    __table_args__ = (
        UniqueConstraint("user_uid", "blocked_uid", name="uq_block"),
    )

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, autoincrement=True,
    )
    user_uid: Mapped[int] = mapped_column(
        BigIntegerSqlite, nullable=False, index=True,
    )
    blocked_uid: Mapped[int] = mapped_column(
        BigIntegerSqlite, nullable=False, index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow,
    )


# --------------------------------------------------------------------------- #
# Notification
# --------------------------------------------------------------------------- #
class Notification(Base):
    """User-facing notifications (likes, comments, report results, etc.)."""

    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, autoincrement=True,
    )
    user_uid: Mapped[int] = mapped_column(
        BigIntegerSqlite, nullable=False, index=True,
    )
    type: Mapped[str] = mapped_column(
        String(30), nullable=False,
        comment="like / comment / bookmark / report_handled / reputation_change / system",
    )
    content: Mapped[str] = mapped_column(
        String(500), nullable=False,
    )
    related_type: Mapped[str] = mapped_column(
        String(30), nullable=True,
    )
    related_id: Mapped[int] = mapped_column(
        Integer, nullable=True,
    )
    is_read: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=0,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow,
    )


# --------------------------------------------------------------------------- #
# System Config
# --------------------------------------------------------------------------- #
class SystemConfig(Base):
    """Admin-configurable key-value settings for risk thresholds etc."""

    __tablename__ = "system_configs"

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, autoincrement=True,
    )
    key: Mapped[str] = mapped_column(
        String(100), unique=True, nullable=False, index=True,
    )
    value: Mapped[str] = mapped_column(
        String(1000), nullable=False,
        comment="JSON or string value",
    )
    description: Mapped[str] = mapped_column(
        String(500), nullable=True,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow,
        onupdate=datetime.utcnow,
    )


# --------------------------------------------------------------------------- #
# Jury Application
# --------------------------------------------------------------------------- #
class JuryApplication(Base):
    """Regular user application to become a Jury member.

    Status flow: 0=pending, 1=approved, 2=rejected, 3=withdrawn
    """

    __tablename__ = "jury_applications"

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, autoincrement=True,
    )
    applicant_uid: Mapped[int] = mapped_column(
        BigIntegerSqlite, nullable=False, index=True,
    )
    reason: Mapped[str] = mapped_column(
        String(500), nullable=False,
        comment="Why user wants to become a jury member",
    )
    qualification: Mapped[str] = mapped_column(
        String(500), nullable=True,
        comment="User's qualification / experience description",
    )
    status: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=0,
        comment="0=pending, 1=approved, 2=rejected, 3=withdrawn",
    )
    reviewed_by: Mapped[int | None] = mapped_column(
        BigIntegerSqlite, nullable=True,
        comment="Admin UID who reviewed the application",
    )
    review_note: Mapped[str] = mapped_column(
        String(500), nullable=True,
    )
    reviewed_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow,
    )