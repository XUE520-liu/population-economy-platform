# -*- coding: utf-8 -*-
"""帖子服务 — 发帖、详情、列表、软删除。

从原 ``service.py`` 拆分而来，对外函数签名与返回契约保持不变。
"""

from datetime import datetime, timedelta

from app.utils.timeutil import utcnow
from typing import List, Optional

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.models.auth import User
from app.models.community import (
    Post,
    PostImage,
    Report,
    POST_STATUS_DELETED,
    POST_STATUS_NORMAL,
    POST_STATUS_PENDING_REVIEW,
    POST_VISIBILITY_PRIVATE,
    POST_VISIBILITY_PUBLIC,
    REPORT_SEVERITY_HIGH,
    REPORT_STATUS_ADMIN_REVIEW,
)
from app.services.community.audit import AuditService
from app.services.community.config import (
    MAX_POST_CONTENT_LENGTH,
    MAX_POST_IMAGES,
    MAX_POST_TITLE_LENGTH,
)
from app.services.community.reputation import ReputationService
from app.services.community.sanitize import sanitize_html
from app.utils.sensitive import SensitiveFilter
from app.utils.pagination import decode_cursor, encode_cursor, keyset_condition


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
        if ReputationService._get_config_value(db, "enable_new_user_limit", "true") == "true":
            cooldown_hours = ReputationService._get_config_value(db, "new_user_cooldown_hours", 24)
            if user.created_at and (utcnow() - user.created_at < timedelta(hours=cooldown_hours)):
                max_posts = ReputationService._get_config_value(db, "new_user_max_posts_daily", 3)
                today_start = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
                today_count = (
                    db.query(func.count(Post.id))
                    .filter(
                        Post.author_uid == user.uid,
                        Post.created_at >= today_start,
                    )
                    .scalar()
                    or 0
                )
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
                db,
                user,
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
                db,
                user.uid,
                AuditService.ACTION_CREATE_POST,
                "post",
                post.id,
                after_value={"title": title, "status": "pending_review"},
            )
            db.commit()
            return post, {"status": "pending_review", "sensitive_level": "high"}

        # Normal sensitive words — allow publish with masked text
        final_content = safe_content
        if sensitive_result.is_normal:
            final_content = sanitize_html(sensitive_result.masked_text)
            ReputationService.add_penalty(
                db,
                user,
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
            db,
            user.uid,
            AuditService.ACTION_CREATE_POST,
            "post",
            post.id,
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
        images = db.query(PostImage).filter(PostImage.post_id == post_id).order_by(PostImage.sort_order).all()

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
            "images": [{"id": img.id, "url": img.image_url, "sort_order": img.sort_order} for img in images],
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
        cursor: Optional[str] = None,
    ) -> dict:
        """List posts with filtering and pagination.

        Guests see only public+normal posts.
        Logged-in users see their own private posts too.

        分页支持两种方式，返回结构保持兼容：
            * ``page``：传统 offset 分页（保留，前端旧逻辑不变）；
            * ``cursor``：游标分页，深翻页成本恒定，翻页时不会重复/遗漏。
        两种方式都会返回 ``next_cursor`` 与 ``has_more``。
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
            query = query.filter(or_(Post.title.like(pattern), Post.content.like(pattern)))

        total = query.count()

        # 游标分页仅用于 "latest"（按时间倒序）；"hot" 排序键为计数，继续走 offset
        cursor_data = decode_cursor(cursor) if cursor else None
        use_keyset = cursor_data is not None and order_by == "latest"

        if use_keyset:
            rows = (
                query.filter(keyset_condition(Post, cursor_data))
                .order_by(Post.created_at.desc(), Post.id.desc())
                .limit(page_size + 1)
                .all()
            )
            has_more = len(rows) > page_size
            posts = rows[:page_size]
        else:
            if order_by == "latest":
                # 同一秒发布的多条帖子用 id 兜底，保证顺序稳定
                posts_q = query.order_by(Post.created_at.desc(), Post.id.desc())
            elif order_by == "hot":
                posts_q = query.order_by(
                    Post.like_count.desc(), Post.comment_count.desc(), Post.id.desc()
                )
            else:
                posts_q = query.order_by(Post.created_at.desc(), Post.id.desc())
            posts = posts_q.offset((page - 1) * page_size).limit(page_size).all()
            has_more = len(posts) == page_size

        next_cursor = (
            encode_cursor(posts[-1].created_at, posts[-1].id)
            if posts and has_more
            else None
        )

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
            post_list.append(
                {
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
                }
            )

        return {
            "total": total,
            "page": page,
            "page_size": page_size,
            "posts": post_list,
            "next_cursor": next_cursor,
            "has_more": has_more,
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
        post.updated_at = utcnow()

        AuditService.log(
            db,
            user.uid,
            AuditService.ACTION_DELETE_POST,
            "post",
            post_id,
            before_value={"status": old_status},
            after_value={"status": POST_STATUS_DELETED},
        )
        db.commit()
        return True
