# -*- coding: utf-8 -*-
"""互动服务 — 点赞（帖子/评论）与收藏的切换、查询。"""

from typing import Optional

from sqlalchemy.orm import Session

from app.models.auth import User
from app.models.community import (
    Bookmark,
    Comment,
    Like,
    Post,
    COMMENT_STATUS_DELETED,
    POST_STATUS_DELETED,
    POST_VISIBILITY_PRIVATE,
)
from app.services.community.audit import AuditService
from app.services.community.notification import NotificationService
from app.services.community.reputation import ReputationService


class InteractionService:
    """Business logic for likes and bookmarks."""

    # --- Like ---
    @staticmethod
    def toggle_like(
        db: Session,
        user: User,
        target_type: str,
        target_id: int,
    ) -> dict:
        """Toggle like on a post or comment."""

        if not ReputationService.check_permission(user, "like"):
            return {"error": "无点赞权限"}

        # Check target exists
        if target_type == "post":
            post = db.query(Post).filter(Post.id == target_id).first()
            if not post or post.status == POST_STATUS_DELETED:
                return {"error": "帖子不存在"}
            if post.visibility == POST_VISIBILITY_PRIVATE:
                if user.uid != post.author_uid and user.role != 1:
                    return {"error": "无权访问该帖子"}
        elif target_type == "comment":
            comment = db.query(Comment).filter(Comment.id == target_id).first()
            if not comment or comment.status == COMMENT_STATUS_DELETED:
                return {"error": "评论不存在"}
        else:
            return {"error": "无效的目标类型"}

        # Toggle like
        existing = (
            db.query(Like)
            .filter(
                Like.user_uid == user.uid,
                Like.target_type == target_type,
                Like.target_id == target_id,
            )
            .first()
        )

        if existing:
            # Unlike
            db.delete(existing)
            if target_type == "post":
                post = db.query(Post).filter(Post.id == target_id).first()
                if post:
                    post.like_count = max(0, post.like_count - 1)
            elif target_type == "comment":
                comment = db.query(Comment).filter(Comment.id == target_id).first()
                if comment:
                    comment.like_count = max(0, comment.like_count - 1)

            AuditService.log(
                db,
                user.uid,
                AuditService.ACTION_UNLIKE,
                target_type,
                target_id,
            )
            db.commit()
            return {"liked": False}
        else:
            # Like
            like = Like(
                user_uid=user.uid,
                target_type=target_type,
                target_id=target_id,
            )
            db.add(like)
            if target_type == "post":
                post = db.query(Post).filter(Post.id == target_id).first()
                if post:
                    post.like_count += 1
                    # Notify post author
                    if user.uid != post.author_uid:
                        NotificationService.create(
                            db,
                            post.author_uid,
                            NotificationService.TYPE_LIKE,
                            f"{user.username}#{user.uid} 赞了你的帖子",
                            related_type="post",
                            related_id=target_id,
                        )
            elif target_type == "comment":
                comment = db.query(Comment).filter(Comment.id == target_id).first()
                if comment:
                    comment.like_count += 1
                    if user.uid != comment.author_uid:
                        NotificationService.create(
                            db,
                            comment.author_uid,
                            NotificationService.TYPE_LIKE,
                            f"{user.username}#{user.uid} 赞了你的评论",
                            related_type="comment",
                            related_id=target_id,
                        )

            AuditService.log(
                db,
                user.uid,
                AuditService.ACTION_LIKE,
                target_type,
                target_id,
            )
            db.commit()
            return {"liked": True}

    @staticmethod
    def check_liked(
        db: Session,
        user: Optional[User],
        target_type: str,
        target_id: int,
    ) -> bool:
        """Check if user has liked a target."""
        if not user:
            return False
        return (
            db.query(Like)
            .filter(
                Like.user_uid == user.uid,
                Like.target_type == target_type,
                Like.target_id == target_id,
            )
            .first()
            is not None
        )

    # --- Bookmark ---
    @staticmethod
    def toggle_bookmark(
        db: Session,
        user: User,
        post_id: int,
    ) -> dict:
        """Toggle bookmark on a post."""

        if not ReputationService.check_permission(user, "bookmark"):
            return {"error": "无收藏权限"}

        post = db.query(Post).filter(Post.id == post_id).first()
        if not post or post.status == POST_STATUS_DELETED:
            return {"error": "帖子不存在"}

        if post.visibility == POST_VISIBILITY_PRIVATE:
            if user.uid != post.author_uid and user.role != 1:
                return {"error": "无权收藏该帖子"}

        existing = (
            db.query(Bookmark)
            .filter(
                Bookmark.user_uid == user.uid,
                Bookmark.post_id == post_id,
            )
            .first()
        )

        if existing:
            db.delete(existing)
            post.bookmark_count = max(0, post.bookmark_count - 1)
            AuditService.log(
                db,
                user.uid,
                AuditService.ACTION_UNBOOKMARK,
                "post",
                post_id,
            )
            db.commit()
            return {"bookmarked": False}
        else:
            bookmark = Bookmark(user_uid=user.uid, post_id=post_id)
            db.add(bookmark)
            post.bookmark_count += 1

            if user.uid != post.author_uid:
                NotificationService.create(
                    db,
                    post.author_uid,
                    NotificationService.TYPE_BOOKMARK,
                    f"{user.username}#{user.uid} 收藏了你的帖子",
                    related_type="post",
                    related_id=post_id,
                )

            AuditService.log(
                db,
                user.uid,
                AuditService.ACTION_BOOKMARK,
                "post",
                post_id,
            )
            db.commit()
            return {"bookmarked": True}

    @staticmethod
    def get_user_bookmarks(
        db: Session,
        user: User,
        page: int = 1,
        page_size: int = 20,
    ) -> dict:
        """Get user's bookmarked posts."""
        query = db.query(Bookmark).filter(Bookmark.user_uid == user.uid)
        total = query.count()
        bookmarks = (
            query.order_by(Bookmark.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
        )

        posts = []
        # 批量取帖子与作者：原实现每条书签各查 1 次 Post + 1 次 User（N+1）
        post_ids = [bm.post_id for bm in bookmarks]
        posts_map = {}
        author_map = {}
        if post_ids:
            for post in db.query(Post).filter(Post.id.in_(post_ids)).all():
                posts_map[post.id] = post
            author_uids = {p.author_uid for p in posts_map.values()}
            if author_uids:
                for author in db.query(User).filter(User.uid.in_(author_uids)).all():
                    author_map[author.uid] = author

        for bm in bookmarks:
            post = posts_map.get(bm.post_id)
            if not post:
                continue
            author = author_map.get(post.author_uid)
            posts.append(
                {
                    "id": post.id,
                    "title": post.title,
                    "author_name": f"{author.username}#{author.uid}" if author else "未知",
                    "like_count": post.like_count,
                    "comment_count": post.comment_count,
                    "created_at": post.created_at.isoformat() if post.created_at else None,
                }
            )

        return {
            "total": total,
            "page": page,
            "page_size": page_size,
            "posts": posts,
        }
