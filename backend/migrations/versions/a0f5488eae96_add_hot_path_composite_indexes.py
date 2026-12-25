"""add hot-path composite indexes

索引审查（C 档）结论：为社区/审计等热点查询补复合索引，并移除被复合索引
前缀覆盖的冗余单列索引。

设计依据（SQLite EXPLAIN QUERY PLAN 实测）：
    * 补索引前，信息流列表、举报列表、审计日志等出现 ``SCAN`` 全表扫描，
      评论树、通知、收藏等出现 ``USE TEMP B-TREE FOR ORDER BY``；
    * 补索引后，全部热点查询走索引且不再需要临时排序。

容错说明：
    * ``drop_index(if_exists=True)`` / ``create_index(if_not_exists=True)``
      用于兼容索引命名与基线不一致的历史库（早期版本用 idx_* 命名），
      保证升级不会因"索引不存在"中断。

Revision ID: a0f5488eae96
Revises: 2719eaae2d45
Create Date: 2026-12-25 17:56:15.452302

"""

from typing import Sequence, Union

from alembic import op

revision: str = "a0f5488eae96"
down_revision: Union[str, None] = "2719eaae2d45"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _drop(batch_op, name: str, table: str) -> None:
    batch_op.drop_index(name, if_exists=True)


def _create(batch_op, name: str, columns: list) -> None:
    batch_op.create_index(name, columns, unique=False, if_not_exists=True)


def upgrade() -> None:
    # --- audit_logs：管理端按操作人/动作/目标 + 时间倒序查询 -----------------
    with op.batch_alter_table("audit_logs", schema=None) as batch_op:
        _drop(batch_op, "ix_audit_logs_operator_uid", "audit_logs")
        _create(batch_op, "ix_audit_logs_operator_created", ["operator_uid", "created_at"])
        _create(batch_op, "ix_audit_logs_action_created", ["action", "created_at"])
        _create(batch_op, "ix_audit_logs_target", ["target_type", "target_id"])
        _create(batch_op, "ix_audit_logs_created", ["created_at"])

    # --- bookmarks：我的收藏列表按时间倒序 --------------------------------
    with op.batch_alter_table("bookmarks", schema=None) as batch_op:
        _drop(batch_op, "ix_bookmarks_user_uid", "bookmarks")
        _create(batch_op, "ix_bookmarks_user_created", ["user_uid", "created_at"])

    # --- comments：某帖评论树按 depth, created_at 升序 --------------------
    with op.batch_alter_table("comments", schema=None) as batch_op:
        _drop(batch_op, "ix_comments_post_id", "comments")
        _create(batch_op, "ix_comments_post_depth_created", ["post_id", "depth", "created_at"])

    # --- jury_applications：管理端按状态筛选 + 时间倒序 --------------------
    with op.batch_alter_table("jury_applications", schema=None) as batch_op:
        _create(batch_op, "ix_jury_applications_status_created", ["status", "created_at"])

    # --- jury_votes：ix_jury_votes_report_id 被唯一约束 (report_id, juror_uid) 覆盖
    with op.batch_alter_table("jury_votes", schema=None) as batch_op:
        _drop(batch_op, "ix_jury_votes_report_id", "jury_votes")

    # --- likes：ix_likes_user_uid 被唯一约束 (user_uid, target_type, target_id) 覆盖
    with op.batch_alter_table("likes", schema=None) as batch_op:
        _drop(batch_op, "ix_likes_user_uid", "likes")

    # --- notifications：通知列表/未读数按 user_uid, is_read 过滤 + 时间倒序 ---
    with op.batch_alter_table("notifications", schema=None) as batch_op:
        _drop(batch_op, "ix_notifications_user_uid", "notifications")
        _create(batch_op, "ix_notifications_user_read_created", ["user_uid", "is_read", "created_at"])

    # --- post_images：按 sort_order 升序取图 -------------------------------
    with op.batch_alter_table("post_images", schema=None) as batch_op:
        _drop(batch_op, "ix_post_images_post_id", "post_images")
        _create(batch_op, "ix_post_images_post_sort", ["post_id", "sort_order"])

    # --- posts：信息流 / 我的帖子 / 热门排序 --------------------------------
    with op.batch_alter_table("posts", schema=None) as batch_op:
        _drop(batch_op, "ix_posts_author_uid", "posts")
        _create(batch_op, "ix_posts_feed", ["status", "visibility", "created_at", "id"])
        _create(batch_op, "ix_posts_author_created", ["author_uid", "created_at", "id"])
        _create(batch_op, "ix_posts_hot", ["like_count", "comment_count", "id"])

    # --- reports：管理列表 / 严重度升级 / 同目标计数 / 重复举报检查 ----------
    with op.batch_alter_table("reports", schema=None) as batch_op:
        _drop(batch_op, "ix_reports_reporter_uid", "reports")
        _drop(batch_op, "ix_reports_target_id", "reports")
        _create(batch_op, "ix_reports_status_created", ["status", "created_at"])
        _create(batch_op, "ix_reports_severity_status", ["severity", "status"])
        _create(batch_op, "ix_reports_target", ["target_type", "target_id"])
        _create(batch_op, "ix_reports_reporter_target", ["reporter_uid", "target_type", "target_id"])

    # --- reputation_logs：用户信誉流水按时间倒序 ---------------------------
    with op.batch_alter_table("reputation_logs", schema=None) as batch_op:
        _drop(batch_op, "ix_reputation_logs_user_uid", "reputation_logs")
        _create(batch_op, "ix_reputation_logs_user_created", ["user_uid", "created_at"])

    # --- user_favorites：我的收藏按 user_uid + item_type 过滤 + 时间倒序 ----
    with op.batch_alter_table("user_favorites", schema=None) as batch_op:
        _drop(batch_op, "ix_user_favorites_user_uid", "user_favorites")
        _create(batch_op, "ix_user_favorites_user_type_created", ["user_uid", "item_type", "created_at"])


def downgrade() -> None:
    with op.batch_alter_table("user_favorites", schema=None) as batch_op:
        batch_op.drop_index("ix_user_favorites_user_type_created", if_exists=True)
        batch_op.create_index("ix_user_favorites_user_uid", ["user_uid"], unique=False, if_not_exists=True)

    with op.batch_alter_table("reputation_logs", schema=None) as batch_op:
        batch_op.drop_index("ix_reputation_logs_user_created", if_exists=True)
        batch_op.create_index("ix_reputation_logs_user_uid", ["user_uid"], unique=False, if_not_exists=True)

    with op.batch_alter_table("reports", schema=None) as batch_op:
        batch_op.drop_index("ix_reports_target", if_exists=True)
        batch_op.drop_index("ix_reports_status_created", if_exists=True)
        batch_op.drop_index("ix_reports_severity_status", if_exists=True)
        batch_op.drop_index("ix_reports_reporter_target", if_exists=True)
        batch_op.create_index("ix_reports_target_id", ["target_id"], unique=False, if_not_exists=True)
        batch_op.create_index("ix_reports_reporter_uid", ["reporter_uid"], unique=False, if_not_exists=True)

    with op.batch_alter_table("posts", schema=None) as batch_op:
        batch_op.drop_index("ix_posts_hot", if_exists=True)
        batch_op.drop_index("ix_posts_feed", if_exists=True)
        batch_op.drop_index("ix_posts_author_created", if_exists=True)
        batch_op.create_index("ix_posts_author_uid", ["author_uid"], unique=False, if_not_exists=True)

    with op.batch_alter_table("post_images", schema=None) as batch_op:
        batch_op.drop_index("ix_post_images_post_sort", if_exists=True)
        batch_op.create_index("ix_post_images_post_id", ["post_id"], unique=False, if_not_exists=True)

    with op.batch_alter_table("notifications", schema=None) as batch_op:
        batch_op.drop_index("ix_notifications_user_read_created", if_exists=True)
        batch_op.create_index("ix_notifications_user_uid", ["user_uid"], unique=False, if_not_exists=True)

    with op.batch_alter_table("likes", schema=None) as batch_op:
        batch_op.create_index("ix_likes_user_uid", ["user_uid"], unique=False, if_not_exists=True)

    with op.batch_alter_table("jury_votes", schema=None) as batch_op:
        batch_op.create_index("ix_jury_votes_report_id", ["report_id"], unique=False, if_not_exists=True)

    with op.batch_alter_table("jury_applications", schema=None) as batch_op:
        batch_op.drop_index("ix_jury_applications_status_created", if_exists=True)

    with op.batch_alter_table("comments", schema=None) as batch_op:
        batch_op.drop_index("ix_comments_post_depth_created", if_exists=True)
        batch_op.create_index("ix_comments_post_id", ["post_id"], unique=False, if_not_exists=True)

    with op.batch_alter_table("bookmarks", schema=None) as batch_op:
        batch_op.drop_index("ix_bookmarks_user_created", if_exists=True)
        batch_op.create_index("ix_bookmarks_user_uid", ["user_uid"], unique=False, if_not_exists=True)

    with op.batch_alter_table("audit_logs", schema=None) as batch_op:
        batch_op.drop_index("ix_audit_logs_target", if_exists=True)
        batch_op.drop_index("ix_audit_logs_operator_created", if_exists=True)
        batch_op.drop_index("ix_audit_logs_action_created", if_exists=True)
        batch_op.drop_index("ix_audit_logs_created", if_exists=True)
        batch_op.create_index(
            "ix_audit_logs_operator_uid", ["operator_uid"], unique=False, if_not_exists=True
        )
