# -*- coding: utf-8 -*-
"""评论服务 — 三级嵌套评论的创建、查询与软删除。"""

from typing import Optional

from sqlalchemy.orm import Session

from app.models.auth import User
from app.models.community import (
    Comment,
    Post,
    COMMENT_STATUS_AUTO_COLLAPSED,
    COMMENT_STATUS_DELETED,
    COMMENT_STATUS_NORMAL,
    COMMENT_STATUS_PENDING_REVIEW,
    POST_STATUS_DELETED,
    POST_VISIBILITY_PRIVATE,
)
from app.services.community.audit import AuditService
from app.services.community.config import MAX_COMMENT_LENGTH
from app.services.community.notification import NotificationService
from app.services.community.reputation import ReputationService
from app.services.community.sanitize import sanitize_html
from app.utils.sensitive import SensitiveFilter


class CommentService:
    """Business logic for 3-level nested comments."""

    MAX_DEPTH = 2  # level 0, 1, 2 (max 3 levels total)

    @classmethod
    def create_comment(
        cls,
        db: Session,
        user: User,
        post_id: int,
        content: str,
        parent_id: Optional[int] = None,
    ) -> tuple:
        """Create a comment or reply. Returns (comment, error_dict)."""

        # Permission check
        if not ReputationService.check_permission(user, "comment"):
            return None, {"error": "无评论权限，请先提升信誉分"}

        # Check post exists and is accessible
        post = db.query(Post).filter(Post.id == post_id).first()
        if not post or post.status == POST_STATUS_DELETED:
            return None, {"error": "帖子不存在或已被删除"}
        if post.visibility == POST_VISIBILITY_PRIVATE:
            if user.uid != post.author_uid and user.role != 1:
                return None, {"error": "无权查看该帖子"}

        # Determine depth and reply_to
        depth = 0
        reply_to_uid = None
        if parent_id:
            parent = db.query(Comment).filter(Comment.id == parent_id).first()
            if not parent or parent.status == COMMENT_STATUS_DELETED:
                return None, {"error": "回复的评论不存在"}
            depth = parent.depth + 1
            if depth > cls.MAX_DEPTH:
                return None, {"error": "评论最多支持三级嵌套"}
            reply_to_uid = parent.author_uid

        # Validate length
        if not content or len(content) > MAX_COMMENT_LENGTH:
            return None, {"error": f"评论长度需在1-{MAX_COMMENT_LENGTH}字符之间"}

        # Sensitive check
        sensitive_result = SensitiveFilter.check(content)
        if sensitive_result.is_banned:
            ReputationService.add_penalty(
                db,
                user,
                reason=f"评论含禁止词: {sensitive_result.words}",
                penalty_type="comment_sensitive",
                related_type="comment",
            )
            return None, {"error": f"评论包含禁止词汇: {', '.join(sensitive_result.words)}"}

        # Sanitize
        safe_content = sanitize_html(content)
        final_content = safe_content

        if sensitive_result.is_normal:
            final_content = sanitize_html(sensitive_result.masked_text)
            ReputationService.add_penalty(
                db,
                user,
                reason=f"评论含敏感词: {sensitive_result.words}",
                penalty_type="comment_sensitive",
                related_type="comment",
            )

        # Check user's previous comments on this post for auto-collapse
        status = COMMENT_STATUS_NORMAL
        restrictions = ReputationService.get_user_restrictions(user)
        if restrictions.get("comment_auto_collapse", False):
            status = COMMENT_STATUS_AUTO_COLLAPSED
        if sensitive_result.is_high:
            status = COMMENT_STATUS_AUTO_COLLAPSED
        if ReputationService.comment_needs_review(user):
            status = COMMENT_STATUS_PENDING_REVIEW

        comment = Comment(
            post_id=post_id,
            author_uid=user.uid,
            parent_id=parent_id,
            reply_to_user_uid=reply_to_uid,
            content=final_content,
            depth=depth,
            status=status,
        )
        db.add(comment)
        db.flush()

        # Update post comment count
        post.comment_count += 1
        if parent_id:
            parent = db.query(Comment).filter(Comment.id == parent_id).first()
            # parent gets the credit too
            pass

        # Send notification to post author
        if user.uid != post.author_uid:
            author = db.query(User).filter(User.uid == post.author_uid).first()
            if author:
                NotificationService.create(
                    db,
                    post.author_uid,
                    NotificationService.TYPE_COMMENT,
                    f"{user.username}#{user.uid} 评论了你的帖子",
                    related_type="post",
                    related_id=post_id,
                )

        # Notify parent comment author (for replies)
        if parent_id and reply_to_uid and reply_to_uid != user.uid:
            NotificationService.create(
                db,
                reply_to_uid,
                NotificationService.TYPE_COMMENT,
                f"{user.username}#{user.uid} 回复了你的评论",
                related_type="comment",
                related_id=comment.id,
            )

        AuditService.log(
            db,
            user.uid,
            AuditService.ACTION_CREATE_COMMENT,
            "comment",
            comment.id,
            after_value={"post_id": post_id, "depth": depth},
        )
        db.commit()
        db.refresh(comment)
        return comment, {"status": "ok", "sensitive_level": sensitive_result.level}

    @classmethod
    def get_comments(
        cls,
        db: Session,
        post_id: int,
        user: Optional[User] = None,
        page: int = 1,
        page_size: int = 20,
    ) -> dict:
        """Get 3-level nested comment tree for a post."""

        # Get all comments for this post
        all_comments = (
            db.query(Comment)
            .filter(
                Comment.post_id == post_id,
                Comment.status != COMMENT_STATUS_DELETED,
            )
            .order_by(Comment.depth.asc(), Comment.created_at.asc())
            .all()
        )

        # Get author info for all commenters
        author_uids = list(set(c.author_uid for c in all_comments))
        authors = {}
        if author_uids:
            for u in db.query(User).filter(User.uid.in_(author_uids)).all():
                authors[u.uid] = u

        # Build tree
        # 父评论被删除时，其子评论会被过滤掉，若只按 depth==0 取根就会整段消失；
        # 因此把“父级已不可见”的评论提升为根节点展示。
        visible_ids = {c.id for c in all_comments}
        root_comments = [
            c for c in all_comments
            if c.depth == 0 or (c.parent_id is not None and c.parent_id not in visible_ids)
        ]
        reply_map = {}
        for c in all_comments:
            if c.parent_id and c.parent_id in visible_ids:
                reply_map.setdefault(c.parent_id, []).append(c)

        total = len(all_comments)

        def _comment_dict(c):
            author = authors.get(c.author_uid)
            # Check visibility: collapsed comments hidden unless author/admin
            visible = True
            if c.status == COMMENT_STATUS_AUTO_COLLAPSED:
                if not user or (user.uid != c.author_uid and user.role != 1):
                    visible = False

            return {
                "id": c.id,
                "author_uid": c.author_uid,
                "author_name": f"{author.username}#{author.uid}" if author else "未知用户",
                "author_role": author.role if author else 0,
                "parent_id": c.parent_id,
                "reply_to_user_uid": c.reply_to_user_uid,
                "content": c.content,
                "depth": c.depth,
                "status": c.status,
                "like_count": c.like_count,
                "is_collapsed": c.status == COMMENT_STATUS_AUTO_COLLAPSED,
                "can_expand": bool(user and (user.uid == c.author_uid or user.role == 1)),
                "is_author": bool(user and user.uid == c.author_uid),
                "created_at": c.created_at.isoformat() if c.created_at else None,
                "replies": (
                    [_comment_dict(rc) for rc in reply_map.get(c.id, [])] if c.depth < cls.MAX_DEPTH else []
                ),
            }

        comment_tree = [_comment_dict(c) for c in root_comments]

        return {
            "total": total,
            "comments": comment_tree,
        }

    @classmethod
    def delete_comment(
        cls,
        db: Session,
        comment_id: int,
        user: User,
    ) -> bool:
        """Soft-delete a comment."""
        comment = db.query(Comment).filter(Comment.id == comment_id).first()
        if not comment:
            return False

        if user.uid != comment.author_uid and user.role != 1:
            return False

        old_status = comment.status
        comment.status = COMMENT_STATUS_DELETED
        db.commit()

        AuditService.log(
            db,
            user.uid,
            AuditService.ACTION_DELETE_COMMENT,
            "comment",
            comment_id,
            before_value={"status": old_status},
            after_value={"status": COMMENT_STATUS_DELETED},
        )
        return True
