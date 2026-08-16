# -*- coding: utf-8 -*-
"""Core community service — business logic for posts, comments, interactions, etc."""

import logging
import re
import time
from datetime import datetime, timedelta
from typing import Optional, List

from sqlalchemy.orm import Session
from sqlalchemy import or_, func

from app.models.auth import User, STATUS_BANNED
from app.models.community import (
    Post, PostImage, Comment, Like, Bookmark, Report, JuryVote,
    BlockedUser,
    POST_VISIBILITY_PUBLIC, POST_VISIBILITY_PRIVATE,
    POST_STATUS_DELETED, POST_STATUS_NORMAL, POST_STATUS_PENDING_REVIEW,
    COMMENT_STATUS_DELETED, COMMENT_STATUS_NORMAL, COMMENT_STATUS_AUTO_COLLAPSED,
    COMMENT_STATUS_PENDING_REVIEW,
    REPORT_SEVERITY_MILD, REPORT_SEVERITY_HIGH,
    REPORT_STATUS_PENDING, REPORT_STATUS_JURY_VOTING,
    REPORT_STATUS_ADMIN_REVIEW, REPORT_STATUS_RESOLVED, REPORT_STATUS_DISMISSED,
)
from app.utils.sensitive import SensitiveFilter
from app.services.community.reputation import ReputationService
from app.services.community.audit import AuditService
from app.services.community.notification import NotificationService
from app.services.community.config import (
    MAX_POST_IMAGES, MAX_IMAGE_SIZE_MB,
    MAX_POST_TITLE_LENGTH, MAX_POST_CONTENT_LENGTH, MAX_COMMENT_LENGTH,
    MAX_COMMENT_LENGTH,
)

logger = logging.getLogger(__name__)

# --------------------------------------------------------------------------- #
# XSS / HTML sanitization
# --------------------------------------------------------------------------- #
_ALLOWED_TAGS = re.compile(
    r'<(br|strong|em|b|i|u|code|pre|blockquote|span|div|p|h[1-6]|ul|ol|li|a|img|hr)[^>]*>',
    re.IGNORECASE,
)
_DANGEROUS_TAGS = re.compile(
    r'<(script|style|iframe|object|embed|form|input|textarea|button|on\w+=)[^>]*>',
    re.IGNORECASE,
)


def sanitize_html(text: str) -> str:
    """Remove potentially dangerous HTML from user content."""
    if not text:
        return text
    # Remove dangerous tags
    text = _DANGEROUS_TAGS.sub("", text)
    # Strip all HTML tags except allowed ones
    allowed = _ALLOWED_TAGS.findall(text)
    text = re.sub(r'<[^>]+>', '', text)
    for tag in allowed:
        text += tag
    return text.strip()


# --------------------------------------------------------------------------- #
# Post Service
# --------------------------------------------------------------------------- #
class PostService:
    """Business logic for post CRUD, visibility, listing."""

    @staticmethod
    def create_post(
        db: Session,
        user: User,
        title: str,
        content: str,
        visibility: int = POST_VISIBILITY_PUBLIC,
        image_urls: Optional[List[str]] = None,
    ) -> tuple:
        """Create a new post. Returns (post, status_info)."""

        # Permission check
        if not ReputationService.check_permission(user, "post"):
            return None, {"error": "无发帖权限，请先提升信誉分"}

        # New user daily limit
        if ReputationService._get_config_value(
            db, "enable_new_user_limit", "true"
        ) == "true":
            cooldown_hours = ReputationService._get_config_value(
                db, "new_user_cooldown_hours", 24
            )
            if user.created_at and (
                datetime.utcnow() - user.created_at < timedelta(hours=cooldown_hours)
            ):
                max_posts = ReputationService._get_config_value(
                    db, "new_user_max_posts_daily", 3
                )
                today_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
                today_count = db.query(func.count(Post.id)).filter(
                    Post.author_uid == user.uid,
                    Post.created_at >= today_start,
                ).scalar() or 0
                if today_count >= max_posts:
                    return None, {"error": f"新用户每日发帖限{max_posts}条，请明天再来"}

        # Validate lengths
        if not title or len(title.strip()) > MAX_POST_TITLE_LENGTH:
            return None, {"error": f"标题长度需在1-{MAX_POST_TITLE_LENGTH}字符之间"}
        if not content or len(content) > MAX_POST_CONTENT_LENGTH:
            return None, {"error": f"内容长度需在1-{MAX_POST_CONTENT_LENGTH}字符之间"}

        # Sensitive word check
        sensitive_result = SensitiveFilter.check(title + " " + content)
        if sensitive_result.is_banned:
            ReputationService.add_penalty(
                db, user,
                reason=f"帖子含禁止词: {sensitive_result.words}",
                penalty_type="post_banned",
                related_type="post",
            )
            return None, {"error": f"内容包含禁止词汇: {', '.join(sensitive_result.words)}"}

        # Sanitize content
        safe_content = sanitize_html(content)

        # Auto-collapse if user is in mid zone with sensitive content
        if sensitive_result.is_high:
            # Submit as high-risk report, post pending review
            post = Post(
                author_uid=user.uid,
                title=title,
                content=safe_content,
                visibility=visibility,
                status=POST_STATUS_PENDING_REVIEW,
            )
            db.add(post)
            db.flush()

            # Create high-severity report
            report = Report(
                reporter_uid=user.uid,
                target_type="post",
                target_id=post.id,
                reason=f"系统检测到高危词: {', '.join(sensitive_result.words)}",
                severity=REPORT_SEVERITY_HIGH,
                status=REPORT_STATUS_ADMIN_REVIEW,
            )
            db.add(report)

            AuditService.log(
                db, user.uid,
                AuditService.ACTION_CREATE_POST,
                "post", post.id,
                after_value={"title": title, "status": "pending_review"},
            )
            db.commit()
            return post, {"status": "pending_review", "sensitive_level": "high"}

        # Normal sensitive words — allow publish with masked text
        final_content = safe_content
        if sensitive_result.is_normal:
            final_content = sanitize_html(sensitive_result.masked_text)
            ReputationService.add_penalty(
                db, user,
                reason=f"帖子含普通敏感词: {sensitive_result.words}",
                penalty_type="post_sensitive",
                related_type="post",
            )

        # Determine final status
        post_status = POST_STATUS_NORMAL
        if ReputationService.post_needs_review(user):
            post_status = POST_STATUS_PENDING_REVIEW

        post = Post(
            author_uid=user.uid,
            title=title,
            content=final_content,
            visibility=visibility,
            status=post_status,
        )
        db.add(post)
        db.flush()

        # Add images
        if image_urls:
            max_images = ReputationService._get_config_value(db, "max_post_images", MAX_POST_IMAGES)
            for i, url in enumerate(image_urls[:max_images]):
                img = PostImage(
                    post_id=post.id,
                    image_url=url[:500],
                    sort_order=i,
                )
                db.add(img)

        AuditService.log(
            db, user.uid,
            AuditService.ACTION_CREATE_POST,
            "post", post.id,
            after_value={"title": title, "visibility": visibility},
        )
        db.commit()
        db.refresh(post)
        return post, {"status": "ok", "sensitive_level": sensitive_result.level}

    @staticmethod
    def get_post(
        db: Session,
        post_id: int,
        user: Optional[User] = None,
    ) -> Optional[dict]:
        """Get a post with visibility check."""
        post = db.query(Post).filter(Post.id == post_id).first()
        if not post:
            return None

        # Visibility check
        if post.visibility == POST_VISIBILITY_PRIVATE:
            if not user or (user.uid != post.author_uid and user.role != 1):
                return None

        # Only show normal/pending_review to non-admin
        if post.status == POST_STATUS_DELETED:
            if not user or user.role != 1:
                return None

        # Increment view count
        post.view_count += 1
        db.commit()

        # Get images
        images = (
            db.query(PostImage)
            .filter(PostImage.post_id == post_id)
            .order_by(PostImage.sort_order)
            .all()
        )

        # Get author info
        author = db.query(User).filter(User.uid == post.author_uid).first()

        return {
            "id": post.id,
            "author_uid": post.author_uid,
            "author_name": f"{author.username}#{author.uid}" if author else "未知用户",
            "author_role": author.role if author else 0,
            "title": post.title,
            "content": post.content,
            "visibility": post.visibility,
            "status": post.status,
            "like_count": post.like_count,
            "bookmark_count": post.bookmark_count,
            "comment_count": post.comment_count,
            "view_count": post.view_count,
            "images": [
                {"id": img.id, "url": img.image_url, "sort_order": img.sort_order}
                for img in images
            ],
            "is_author": bool(user and user.uid == post.author_uid),
            "can_edit": bool(user and (user.uid == post.author_uid or user.role == 1)),
            "created_at": post.created_at.isoformat() if post.created_at else None,
            "updated_at": post.updated_at.isoformat() if post.updated_at else None,
        }

    @staticmethod
    def list_posts(
        db: Session,
        user: Optional[User] = None,
        page: int = 1,
        page_size: int = 20,
        keyword: str = "",
        order_by: str = "latest",
        author_uid: Optional[int] = None,
        visibility: Optional[int] = None,
    ) -> dict:
        """List posts with filtering and pagination.

        Guests see only public+normal posts.
        Logged-in users see their own private posts too.
        """
        query = db.query(Post)

        # Default: only show public + normal posts
        query = query.filter(
            Post.visibility == POST_VISIBILITY_PUBLIC,
            Post.status == POST_STATUS_NORMAL,
        )

        # Authors can see their own posts (including private/pending)
        if user and author_uid is None:
            # Show all of user's own posts too
            query = query.filter(
                or_(
                    Post.visibility == POST_VISIBILITY_PUBLIC,
                    Post.author_uid == user.uid,
                ),
                Post.status.in_([POST_STATUS_NORMAL, POST_STATUS_PENDING_REVIEW]),
            )

        if author_uid is not None:
            query = query.filter(Post.author_uid == author_uid)

        if visibility is not None:
            query = query.filter(Post.visibility == visibility)

        if keyword:
            pattern = f"%{keyword}%"
            query = query.filter(
                or_(Post.title.like(pattern), Post.content.like(pattern))
            )

        total = query.count()

        if order_by == "latest":
            posts = query.order_by(Post.created_at.desc())
        elif order_by == "hot":
            posts = query.order_by(Post.like_count.desc(), Post.comment_count.desc())
        else:
            posts = query.order_by(Post.created_at.desc())

        posts = posts.offset((page - 1) * page_size).limit(page_size).all()

        # Get author info
        author_uids = list(set(p.author_uid for p in posts))
        authors = {}
        if author_uids:
            author_records = db.query(User).filter(User.uid.in_(author_uids)).all()
            for u in author_records:
                authors[u.uid] = u

        post_list = []
        for p in posts:
            author = authors.get(p.author_uid)
            post_list.append({
                "id": p.id,
                "title": p.title,
                "content": p.content[:200],
                "author_uid": p.author_uid,
                "author_name": f"{author.username}#{author.uid}" if author else "未知用户",
                "author_role": author.role if author else 0,
                "visibility": p.visibility,
                "status": p.status,
                "like_count": p.like_count,
                "bookmark_count": p.bookmark_count,
                "comment_count": p.comment_count,
                "view_count": p.view_count,
                "is_mine": bool(user and user.uid == p.author_uid),
                "created_at": p.created_at.isoformat() if p.created_at else None,
            })

        return {
            "total": total,
            "page": page,
            "page_size": page_size,
            "posts": post_list,
        }

    @staticmethod
    def delete_post(
        db: Session,
        post_id: int,
        user: User,
    ) -> bool:
        """Soft-delete a post. Only author or admin can delete."""
        post = db.query(Post).filter(Post.id == post_id).first()
        if not post:
            return False

        if user.uid != post.author_uid and user.role != 1:
            return False

        old_status = post.status
        post.status = POST_STATUS_DELETED
        post.updated_at = datetime.utcnow()

        AuditService.log(
            db, user.uid,
            AuditService.ACTION_DELETE_POST,
            "post", post_id,
            before_value={"status": old_status},
            after_value={"status": POST_STATUS_DELETED},
        )
        db.commit()
        return True


# --------------------------------------------------------------------------- #
# Comment Service
# --------------------------------------------------------------------------- #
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
                db, user,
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
                db, user,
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
                    db, post.author_uid,
                    NotificationService.TYPE_COMMENT,
                    f"{user.username}#{user.uid} 评论了你的帖子",
                    related_type="post",
                    related_id=post_id,
                )

        # Notify parent comment author (for replies)
        if parent_id and reply_to_uid and reply_to_uid != user.uid:
            NotificationService.create(
                db, reply_to_uid,
                NotificationService.TYPE_COMMENT,
                f"{user.username}#{user.uid} 回复了你的评论",
                related_type="comment",
                related_id=comment.id,
            )

        AuditService.log(
            db, user.uid,
            AuditService.ACTION_CREATE_COMMENT,
            "comment", comment.id,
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
        root_comments = [c for c in all_comments if c.depth == 0]
        reply_map = {}
        for c in all_comments:
            if c.parent_id:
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
                "replies": [
                    _comment_dict(rc) for rc in reply_map.get(c.id, [])
                ] if c.depth < cls.MAX_DEPTH else [],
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
            db, user.uid,
            AuditService.ACTION_DELETE_COMMENT,
            "comment", comment_id,
            before_value={"status": old_status},
            after_value={"status": COMMENT_STATUS_DELETED},
        )
        return True


# --------------------------------------------------------------------------- #
# Interaction Service (Like / Bookmark)
# --------------------------------------------------------------------------- #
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
        existing = db.query(Like).filter(
            Like.user_uid == user.uid,
            Like.target_type == target_type,
            Like.target_id == target_id,
        ).first()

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
                db, user.uid,
                AuditService.ACTION_UNLIKE,
                target_type, target_id,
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
                            db, post.author_uid,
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
                            db, comment.author_uid,
                            NotificationService.TYPE_LIKE,
                            f"{user.username}#{user.uid} 赞了你的评论",
                            related_type="comment",
                            related_id=target_id,
                        )

            AuditService.log(
                db, user.uid,
                AuditService.ACTION_LIKE,
                target_type, target_id,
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
        return db.query(Like).filter(
            Like.user_uid == user.uid,
            Like.target_type == target_type,
            Like.target_id == target_id,
        ).first() is not None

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

        existing = db.query(Bookmark).filter(
            Bookmark.user_uid == user.uid,
            Bookmark.post_id == post_id,
        ).first()

        if existing:
            db.delete(existing)
            post.bookmark_count = max(0, post.bookmark_count - 1)
            AuditService.log(
                db, user.uid,
                AuditService.ACTION_UNBOOKMARK,
                "post", post_id,
            )
            db.commit()
            return {"bookmarked": False}
        else:
            bookmark = Bookmark(user_uid=user.uid, post_id=post_id)
            db.add(bookmark)
            post.bookmark_count += 1

            if user.uid != post.author_uid:
                NotificationService.create(
                    db, post.author_uid,
                    NotificationService.TYPE_BOOKMARK,
                    f"{user.username}#{user.uid} 收藏了你的帖子",
                    related_type="post",
                    related_id=post_id,
                )

            AuditService.log(
                db, user.uid,
                AuditService.ACTION_BOOKMARK,
                "post", post_id,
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
        bookmarks = query.order_by(Bookmark.created_at.desc()).offset(
            (page - 1) * page_size
        ).limit(page_size).all()

        posts = []
        for bm in bookmarks:
            post = db.query(Post).filter(Post.id == bm.post_id).first()
            if post:
                author = db.query(User).filter(User.uid == post.author_uid).first()
                posts.append({
                    "id": post.id,
                    "title": post.title,
                    "author_name": f"{author.username}#{author.uid}" if author else "未知",
                    "like_count": post.like_count,
                    "comment_count": post.comment_count,
                    "created_at": post.created_at.isoformat() if post.created_at else None,
                })

        return {
            "total": total,
            "page": page,
            "page_size": page_size,
            "posts": posts,
        }


# --------------------------------------------------------------------------- #
# Report Service
# --------------------------------------------------------------------------- #
class ReportService:
    """Business logic for user reports and jury voting."""

    # Severity auto-detection
    @staticmethod
    def determine_severity(
        db: Session,
        target_type: str,
        target_id: int,
        reason: str,
    ) -> int:
        """Auto-determine report severity based on content and history."""
        # Check if target contains high-risk words
        if target_type == "post":
            post = db.query(Post).filter(Post.id == target_id).first()
            if post and SensitiveFilter.contains_high(post.content + " " + post.title):
                return REPORT_SEVERITY_HIGH
        elif target_type == "comment":
            comment = db.query(Comment).filter(Comment.id == target_id).first()
            if comment and SensitiveFilter.contains_high(comment.content):
                return REPORT_SEVERITY_HIGH

        # Count existing reports on this target
        existing_count = db.query(func.count(Report.id)).filter(
            Report.target_type == target_type,
            Report.target_id == target_id,
        ).scalar() or 0
        if existing_count >= 3:
            return REPORT_SEVERITY_HIGH

        return REPORT_SEVERITY_MILD

    @classmethod
    def submit_report(
        cls,
        db: Session,
        user: User,
        target_type: str,
        target_id: int,
        reason: str,
        reason_type: Optional[str] = None,
    ) -> tuple:
        """Submit a report. Returns (report, error_dict)."""

        # Check target exists
        if target_type == "post":
            post = db.query(Post).filter(Post.id == target_id).first()
            if not post or post.status == POST_STATUS_DELETED:
                return None, {"error": "帖子不存在"}
        elif target_type == "comment":
            comment = db.query(Comment).filter(Comment.id == target_id).first()
            if not comment or comment.status == COMMENT_STATUS_DELETED:
                return None, {"error": "评论不存在"}
        else:
            return None, {"error": "无效的举报目标"}

        # Duplicate check: user can't report the same target twice
        existing = db.query(Report).filter(
            Report.reporter_uid == user.uid,
            Report.target_type == target_type,
            Report.target_id == target_id,
            Report.status.in_([REPORT_STATUS_PENDING, REPORT_STATUS_JURY_VOTING, REPORT_STATUS_ADMIN_REVIEW]),
        ).first()
        if existing:
            return None, {"error": "您已举报过该内容"}

        # Determine severity
        severity = cls.determine_severity(db, target_type, target_id, reason)

        # Determine flow
        status = REPORT_STATUS_PENDING
        if severity == REPORT_SEVERITY_HIGH:
            status = REPORT_STATUS_ADMIN_REVIEW
        else:
            status = REPORT_STATUS_JURY_VOTING
            # Setup jury
            vote_count = ReputationService._get_config_value(db, "jury_vote_count", 5)
            deadline_hours = ReputationService._get_config_value(db, "jury_vote_deadline_hours", 48)

        report = Report(
            reporter_uid=user.uid,
            target_type=target_type,
            target_id=target_id,
            reason=reason[:500],
            reason_type=reason_type,
            severity=severity,
            status=status,
        )

        if severity == REPORT_SEVERITY_MILD:
            vote_count = ReputationService._get_config_value(db, "jury_vote_count", 5)
            deadline_hours = ReputationService._get_config_value(db, "jury_vote_deadline_hours", 48)
            report.jury_required_count = vote_count
            report.jury_quorum = vote_count
            report.jury_deadline = datetime.utcnow() + timedelta(hours=deadline_hours)

        db.add(report)
        db.flush()

        AuditService.log(
            db, user.uid,
            AuditService.ACTION_REPORT,
            target_type, target_id,
            after_value={"severity": severity, "status": status},
        )
        db.commit()
        db.refresh(report)
        return report, {"status": "ok", "severity": severity}

    @classmethod
    def get_report(
        cls,
        db: Session,
        report_id: int,
    ) -> Optional[dict]:
        """Get report details."""
        report = db.query(Report).filter(Report.id == report_id).first()
        if not report:
            return None

        reporter = db.query(User).filter(User.uid == report.reporter_uid).first()

        return {
            "id": report.id,
            "reporter_uid": report.reporter_uid,
            "reporter_name": reporter.username if reporter else "未知",
            "target_type": report.target_type,
            "target_id": report.target_id,
            "reason": report.reason,
            "reason_type": report.reason_type,
            "severity": report.severity,
            "status": report.status,
            "jury_yes_count": report.jury_yes_count,
            "jury_no_count": report.jury_no_count,
            "jury_required_count": report.jury_required_count,
            "jury_quorum": report.jury_quorum,
            "jury_deadline": report.jury_deadline.isoformat() if report.jury_deadline else None,
            "admin_decision": report.admin_decision,
            "admin_penalty": report.admin_penalty,
            "admin_note": report.admin_note,
            "resolved_at": report.resolved_at.isoformat() if report.resolved_at else None,
            "created_at": report.created_at.isoformat() if report.created_at else None,
        }

    @classmethod
    def list_reports(
        cls,
        db: Session,
        status: Optional[int] = None,
        severity: Optional[int] = None,
        page: int = 1,
        page_size: int = 20,
    ) -> dict:
        """List reports for admin review."""
        query = db.query(Report)
        if status is not None:
            query = query.filter(Report.status == status)
        if severity is not None:
            query = query.filter(Report.severity == severity)

        total = query.count()
        reports = query.order_by(Report.created_at.desc()).offset(
            (page - 1) * page_size
        ).limit(page_size).all()

        return {
            "total": total,
            "page": page,
            "page_size": page_size,
            "reports": [
                {
                    "id": r.id,
                    "reporter_uid": r.reporter_uid,
                    "target_type": r.target_type,
                    "target_id": r.target_id,
                    "reason": r.reason[:100],
                    "severity": r.severity,
                    "status": r.status,
                    "jury_yes": r.jury_yes_count,
                    "jury_no": r.jury_no_count,
                    "jury_total": r.jury_required_count,
                    "admin_decision": r.admin_decision,
                    "admin_penalty": r.admin_penalty,
                    "admin_note": r.admin_note,
                    "resolved_at": r.resolved_at.isoformat() if r.resolved_at else None,
                    "created_at": r.created_at.isoformat() if r.created_at else None,
                }
                for r in reports
            ],
        }

    # --- Jury Voting ---
    @classmethod
    def assign_jurors(
        cls,
        db: Session,
        report_id: int,
    ) -> list:
        """Assign random eligible jurors to a report."""
        report = db.query(Report).filter(Report.id == report_id).first()
        if not report or report.status != REPORT_STATUS_JURY_VOTING:
            return []

        # Get eligible jurors (jury_eligible users, not the reporter)
        jurors = db.query(User).filter(
            User.jury_eligible == 1,
            User.uid != report.reporter_uid,
            User.status == 1,
        ).all()

        if not jurors:
            # Auto-escalate to admin if no jurors
            report.status = REPORT_STATUS_ADMIN_REVIEW
            db.commit()
            return []

        import random
        vote_count = report.jury_required_count or 5
        selected = random.sample(jurors, min(vote_count, len(jurors)))
        return [j.uid for j in selected]

    @classmethod
    def cast_jury_vote(
        cls,
        db: Session,
        user: User,
        report_id: int,
        vote: int,
    ) -> dict:
        """Cast a jury vote. Returns result."""

        if user.role != 2:
            return {"error": "仅评审员可投票"}

        report = db.query(Report).filter(Report.id == report_id).first()
        if not report:
            return {"error": "举报工单不存在"}

        # Check if already voted
        existing = db.query(JuryVote).filter(
            JuryVote.report_id == report_id,
            JuryVote.juror_uid == user.uid,
        ).first()
        if existing:
            return {"error": "您已投过票"}

        jury_vote = JuryVote(
            report_id=report_id,
            juror_uid=user.uid,
            vote=vote,
        )
        db.add(jury_vote)

        # Update counts
        if vote == 1:
            report.jury_yes_count += 1
        else:
            report.jury_no_count += 1

        total_votes = report.jury_yes_count + report.jury_no_count
        min_votes = ReputationService._get_config_value(db, "jury_min_votes", 3)
        threshold = ReputationService._get_config_value(db, "jury_pass_threshold", 0.6)

        # Check if voting is complete
        quorum_met = total_votes >= (report.jury_quorum or min_votes)
        threshold_met = total_votes > 0 and (report.jury_yes_count / total_votes) >= threshold

        if quorum_met or (report.jury_deadline and datetime.utcnow() > report.jury_deadline):
            report.status = REPORT_STATUS_ADMIN_REVIEW

        AuditService.log(
            db, user.uid,
            AuditService.ACTION_JURY_VOTE,
            "report", report_id,
            after_value={"vote": vote, "yes": report.jury_yes_count, "no": report.jury_no_count},
        )
        db.commit()

        return {
            "status": "ok",
            "yes_count": report.jury_yes_count,
            "no_count": report.jury_no_count,
            "total": total_votes,
            "escalated": report.status == REPORT_STATUS_ADMIN_REVIEW,
        }

    # --- Admin Resolution ---
    @classmethod
    def resolve_report(
        cls,
        db: Session,
        admin: User,
        report_id: int,
        decision: int,
        penalty: str = "",
        note: str = "",
    ) -> dict:
        """Admin resolve a report. decision: 0=not_violation, 1=violation."""

        report = db.query(Report).filter(Report.id == report_id).first()
        if not report:
            return {"error": "举报工单不存在"}

        if admin.role != 1:
            return {"error": "仅管理员可处理举报"}

        report.admin_decision = decision
        report.admin_penalty = penalty
        report.admin_note = note
        report.resolved_at = datetime.utcnow()

        if decision == 1:
            # Violation — apply penalty
            cls._apply_penalty(db, report, penalty)
            report.status = REPORT_STATUS_RESOLVED
        else:
            report.status = REPORT_STATUS_DISMISSED

        # Notify reporter
        NotificationService.create(
            db, report.reporter_uid,
            NotificationService.TYPE_REPORT_HANDLED,
            f"您的举报(#{report_id})已处理：{'违规' if decision == 1 else '未违规'}",
            related_type="report",
            related_id=report_id,
        )

        AuditService.log(
            db, admin.uid,
            AuditService.ACTION_REPORT_RESOLVED,
            "report", report_id,
            after_value={"decision": decision, "penalty": penalty},
        )
        db.commit()

        return {
            "status": "ok",
            "decision": decision,
            "penalty": penalty,
        }

    @staticmethod
    def _apply_penalty(
        db: Session,
        report: Report,
        penalty: str,
    ):
        """Apply penalty to the reported content/user.

        penalty values (from frontend):
            delete_content  — delete the reported content + deduct reputation
            collapse_content — collapse the reported content + deduct reputation
            deduct_points   — only deduct reputation (no content modification)
            ban_user        — ban the user + deduct reputation (heavily)
        """
        # 1. Locate the target content and its author
        target_author_uid = None
        target_content_label = ""

        if report.target_type == "post":
            post = db.query(Post).filter(Post.id == report.target_id).first()
            if post:
                target_author_uid = post.author_uid
                target_content_label = "帖子"
                # Content-level actions
                if penalty in ("delete_content", "ban_user"):
                    post.status = POST_STATUS_DELETED
                elif penalty == "collapse_content":
                    post.status = POST_STATUS_AUTO_COLLAPSED
        elif report.target_type == "comment":
            comment = db.query(Comment).filter(Comment.id == report.target_id).first()
            if comment:
                target_author_uid = comment.author_uid
                target_content_label = "评论"
                # Content-level actions
                if penalty in ("delete_content", "ban_user"):
                    comment.status = COMMENT_STATUS_DELETED
                elif penalty == "collapse_content":
                    comment.status = COMMENT_STATUS_AUTO_COLLAPSED

        if not target_author_uid:
            return

        target_user = db.query(User).filter(User.uid == target_author_uid).first()
        if not target_user:
            return

        # 2. Deduct reputation for all violation penalties
        #    Use a heavier penalty when banning the user
        if penalty == "ban_user":
            ReputationService.add_penalty(
                db, target_user,
                reason=f"{target_content_label}被判定违规(封禁): {report.reason}",
                penalty_type="high_risk",
                related_type="report",
                related_id=report.id,
            )
            # Actually ban the user
            target_user.status = STATUS_BANNED
        elif penalty in ("delete_content", "collapse_content", "deduct_points"):
            ReputationService.add_penalty(
                db, target_user,
                reason=f"{target_content_label}被判定违规: {report.reason}",
                penalty_type="offensive",
                related_type="report",
                related_id=report.id,
            )


# --------------------------------------------------------------------------- #
# User Block Service
# --------------------------------------------------------------------------- #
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

        existing = db.query(BlockedUser).filter(
            BlockedUser.user_uid == user.uid,
            BlockedUser.blocked_uid == target_uid,
        ).first()

        if existing:
            db.delete(existing)
            AuditService.log(
                db, user.uid,
                AuditService.ACTION_UNBLOCK_USER,
                "user", target_uid,
            )
            db.commit()
            return {"blocked": False}
        else:
            block = BlockedUser(user_uid=user.uid, blocked_uid=target_uid)
            db.add(block)
            AuditService.log(
                db, user.uid,
                AuditService.ACTION_BLOCK_USER,
                "user", target_uid,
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
        return db.query(BlockedUser).filter(
            BlockedUser.user_uid == user_uid,
            BlockedUser.blocked_uid == target_uid,
        ).first() is not None

    @staticmethod
    def get_blocked_list(
        db: Session,
        user: User,
    ) -> list:
        """Get user's blocked list."""
        blocks = db.query(BlockedUser).filter(BlockedUser.user_uid == user.uid).all()
        result = []
        for b in blocks:
            target = db.query(User).filter(User.uid == b.blocked_uid).first()
            if target:
                result.append({
                    "uid": target.uid,
                    "username": target.username,
                    "created_at": b.created_at.isoformat() if b.created_at else None,
                })
        return result


# --------------------------------------------------------------------------- #
# Notification Service Wrapper
# --------------------------------------------------------------------------- #
class UserService:
    """User profile / stats service for community."""

    @staticmethod
    def get_user_profile(
        db: Session,
        user: User,
    ) -> dict:
        """Get user's community profile stats."""
        post_count = db.query(func.count(Post.id)).filter(
            Post.author_uid == user.uid,
            Post.status != POST_STATUS_DELETED,
        ).scalar() or 0

        comment_count = db.query(func.count(Comment.id)).filter(
            Comment.author_uid == user.uid,
            Comment.status != COMMENT_STATUS_DELETED,
        ).scalar() or 0

        like_count = db.query(func.count(Like.id)).filter(
            Like.user_uid == user.uid,
        ).scalar() or 0

        bookmark_count = db.query(func.count(Bookmark.id)).filter(
            Bookmark.user_uid == user.uid,
        ).scalar() or 0

        report_count = db.query(func.count(Report.id)).filter(
            Report.reporter_uid == user.uid,
        ).scalar() or 0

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
            db, user,
            page=page, page_size=page_size,
            author_uid=user.uid,
        )