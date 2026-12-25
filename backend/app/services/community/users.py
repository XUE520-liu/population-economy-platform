# -*- coding: utf-8 -*-
"""用户服务 — 社区个人主页统计与用户拉黑管理。"""

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.auth import User
from app.models.community import (
    BlockedUser,
    Bookmark,
    Comment,
    Like,
    Post,
    Report,
    COMMENT_STATUS_DELETED,
    POST_STATUS_DELETED,
)
from app.services.community.audit import AuditService
from app.services.community.posts import PostService
from app.services.community.reputation import ReputationService


class UserService:
    """User profile / stats service for community."""

    @staticmethod
    def get_user_profile(
        db: Session,
        user: User,
    ) -> dict:
        """Get user's community profile stats."""
        post_count = (
            db.query(func.count(Post.id))
            .filter(
                Post.author_uid == user.uid,
                Post.status != POST_STATUS_DELETED,
            )
            .scalar()
            or 0
        )

        comment_count = (
            db.query(func.count(Comment.id))
            .filter(
                Comment.author_uid == user.uid,
                Comment.status != COMMENT_STATUS_DELETED,
            )
            .scalar()
            or 0
        )

        like_count = (
            db.query(func.count(Like.id))
            .filter(
                Like.user_uid == user.uid,
            )
            .scalar()
            or 0
        )

        bookmark_count = (
            db.query(func.count(Bookmark.id))
            .filter(
                Bookmark.user_uid == user.uid,
            )
            .scalar()
            or 0
        )

        report_count = (
            db.query(func.count(Report.id))
            .filter(
                Report.reporter_uid == user.uid,
            )
            .scalar()
            or 0
        )

        zone = ReputationService.get_user_zone(user)
        restrictions = ReputationService.get_user_restrictions(user)

        return {
            "uid": user.uid,
            "username": user.username,
            "display_name": f"{user.username}#{user.uid}",
            "role": user.role,
            "reputation_score": user.reputation_score,
            "reputation_zone": zone,
            "restrictions": restrictions,
            "post_count": post_count,
            "comment_count": comment_count,
            "like_count": like_count,
            "bookmark_count": bookmark_count,
            "report_count": report_count,
            "jury_eligible": bool(user.jury_eligible),
            "created_at": user.created_at.isoformat() if user.created_at else None,
        }

    @staticmethod
    def get_user_posts(
        db: Session,
        user: User,
        page: int = 1,
        page_size: int = 20,
    ) -> dict:
        """Get user's own posts."""
        return PostService.list_posts(
            db,
            user,
            page=page,
            page_size=page_size,
            author_uid=user.uid,
        )


class BlockService:
    """Business logic for user block/unblock."""

    @staticmethod
    def toggle_block(
        db: Session,
        user: User,
        target_uid: int,
    ) -> dict:
        """Toggle block a user."""
        if user.uid == target_uid:
            return {"error": "不能拉黑自己"}

        target = db.query(User).filter(User.uid == target_uid).first()
        if not target:
            return {"error": "用户不存在"}

        existing = (
            db.query(BlockedUser)
            .filter(
                BlockedUser.user_uid == user.uid,
                BlockedUser.blocked_uid == target_uid,
            )
            .first()
        )

        if existing:
            db.delete(existing)
            AuditService.log(
                db,
                user.uid,
                AuditService.ACTION_UNBLOCK_USER,
                "user",
                target_uid,
            )
            db.commit()
            return {"blocked": False}
        else:
            block = BlockedUser(user_uid=user.uid, blocked_uid=target_uid)
            db.add(block)
            AuditService.log(
                db,
                user.uid,
                AuditService.ACTION_BLOCK_USER,
                "user",
                target_uid,
            )
            db.commit()
            return {"blocked": True}

    @staticmethod
    def is_blocked(
        db: Session,
        user_uid: int,
        target_uid: int,
    ) -> bool:
        """Check if user_uid has blocked target_uid."""
        return (
            db.query(BlockedUser)
            .filter(
                BlockedUser.user_uid == user_uid,
                BlockedUser.blocked_uid == target_uid,
            )
            .first()
            is not None
        )

    @staticmethod
    def get_blocked_list(
        db: Session,
        user: User,
    ) -> list:
        """Get user's blocked list."""
        blocks = db.query(BlockedUser).filter(BlockedUser.user_uid == user.uid).all()

        # 批量取用户，避免逐条查询（原 N+1）
        blocked_uids = [b.blocked_uid for b in blocks]
        users_map = {}
        if blocked_uids:
            for target in db.query(User).filter(User.uid.in_(blocked_uids)).all():
                users_map[target.uid] = target

        result = []
        for b in blocks:
            target = users_map.get(b.blocked_uid)
            if target:
                result.append(
                    {
                        "uid": target.uid,
                        "username": target.username,
                        "created_at": b.created_at.isoformat() if b.created_at else None,
                    }
                )
        return result
