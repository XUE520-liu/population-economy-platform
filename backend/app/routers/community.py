# -*- coding: utf-8 -*-
"""Community router — all community API endpoints (posts, comments, interactions, reports).

Endpoints (prefix /api/v1/community):
    Posts:
        POST   /posts              — [login] create post
        GET    /posts              — list posts (public)
        GET    /posts/{id}         — get post detail (public + auth)
        PUT    /posts/{id}         — [login] update post
        DELETE /posts/{id}         — [login] delete post
        GET    /posts/my           — [login] my posts

    Comments:
        POST   /comments           — [login] create comment
        GET    /comments/{post_id} — get comments for post

    Interactions:
        POST   /like               — [login] toggle like
        POST   /bookmark           — [login] toggle bookmark
        GET    /bookmarks          — [login] my bookmarks

    Reports:
        POST   /reports            — [login] submit report
        POST   /reports/{id}/vote  — [login,jury] cast jury vote

    Notifications:
        GET    /notifications      — [login] get notifications
        PUT    /notifications/{id}/read — [login] mark as read
        PUT    /notifications/read-all  — [login] mark all as read

    User:
        GET    /users/me           — [login] get my community profile
        GET    /users/me/reputation-log — [login] my reputation history
        GET    /users/me/blocked   — [login] my blocked list
        POST   /users/block        — [login] block/unblock user
"""

import logging
from typing import Any, List, Optional

from fastapi import APIRouter, Depends, Query, Request, UploadFile, File
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field

from app.database import get_db
from app.dependencies import get_current_user, get_optional_user
from app.models.auth import User, ROLE_JURY
from app.models.community import (
    POST_VISIBILITY_PUBLIC, POST_VISIBILITY_PRIVATE,
)
from app.services.community.comments import CommentService
from app.services.community.interactions import InteractionService
from app.services.community.posts import PostService
from app.services.community.reports import ReportService
from app.services.community.users import BlockService, UserService
from app.services.community.reputation import ReputationService
from app.services.community.notification import NotificationService
from app.services.community.config import MAX_POST_IMAGES, MAX_IMAGE_SIZE_MB
from app.utils.response import success_response
from app.utils.timeutil import utcnow
from app.utils.exceptions import AuthException, raise_error

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/community", tags=["Community"])


# --------------------------------------------------------------------------- #
# Request / Response Models
# --------------------------------------------------------------------------- #
class CreatePostRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    content: str = Field(..., min_length=1, max_length=5000)
    visibility: int = Field(POST_VISIBILITY_PUBLIC)
    image_urls: Optional[List[str]] = None


class UpdatePostRequest(BaseModel):
    title: Optional[str] = Field(None, min_length=1, max_length=200)
    content: Optional[str] = Field(None, min_length=1, max_length=5000)
    visibility: Optional[int] = None


class CreateCommentRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=1000)
    parent_id: Optional[int] = None


class ToggleLikeRequest(BaseModel):
    target_type: str = Field(..., pattern="^(post|comment)$")
    target_id: int = Field(..., gt=0)


class ToggleBookmarkRequest(BaseModel):
    post_id: int = Field(..., gt=0)


class SubmitReportRequest(BaseModel):
    target_type: str = Field(..., pattern="^(post|comment)$")
    target_id: int = Field(..., gt=0)
    reason: str = Field(..., min_length=1, max_length=500)
    reason_type: Optional[str] = None


class JuryVoteRequest(BaseModel):
    vote: int = Field(..., ge=0, le=1, description="0=not_violation, 1=violation")


class BlockUserRequest(BaseModel):
    target_uid: int = Field(..., gt=0)


# --------------------------------------------------------------------------- #
# 1. Create Post
# --------------------------------------------------------------------------- #
@router.post("/posts")
async def create_post(
    request: Request,
    body: CreatePostRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Create a new post."""
    image_urls = body.image_urls[:MAX_POST_IMAGES] if body.image_urls else None
    post, result = PostService.create_post(
        db, current_user, body.title, body.content,
        body.visibility, image_urls,
    )
    if post is None:
        raise AuthException(msg=result.get("error", "发帖失败"), code=400)
    return success_response(msg="发帖成功", data={"id": post.id, **result})


# --------------------------------------------------------------------------- #
# 2. List Posts
# --------------------------------------------------------------------------- #
@router.get("/posts")
async def list_posts(
    request: Request,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    keyword: str = Query(""),
    order_by: str = Query("latest", pattern="^(latest|hot)$"),
    cursor: Optional[str] = Query(None, description="游标分页 token；与 page 二选一，传了优先走游标"),
    current_user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """List posts with filtering. Public endpoint.

    支持 offset（page）与游标（cursor）两种分页，响应额外返回
    ``next_cursor`` / ``has_more``，前端可无缝切换。
    """
    data = PostService.list_posts(
        db, current_user, page, page_size, keyword, order_by, cursor=cursor,
    )
    return success_response(data=data)


# --------------------------------------------------------------------------- #
# 3. Get Post Detail
# --------------------------------------------------------------------------- #
@router.get("/posts/{post_id}")
async def get_post(
    request: Request,
    post_id: int,
    current_user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Get post detail with visibility checks."""
    data = PostService.get_post(db, post_id, current_user)
    if data is None:
        raise AuthException(msg="帖子不存在或无权查看", code=404)
    return success_response(data=data)


# --------------------------------------------------------------------------- #
# 4. Update Post
# --------------------------------------------------------------------------- #
@router.put("/posts/{post_id}")
async def update_post(
    request: Request,
    post_id: int,
    body: UpdatePostRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Update a post. Only author or admin can edit."""
    post = db.query(Post).filter(Post.id == post_id).first()
    if not post:
        raise AuthException(msg="帖子不存在", code=404)

    if current_user.uid != post.author_uid and current_user.role != 1:
        raise AuthException(msg="无权编辑该帖子", code=403)

    if post.status == POST_VISIBILITY_PRIVATE or post.status == 0:
        if body.content:
            sensitive_result = __import__(
                "app.utils.sensitive", fromlist=["SensitiveFilter"]
            ).SensitiveFilter.check(body.content)
            if sensitive_result.is_banned:
                raise AuthException(msg="内容包含禁止词汇", code=400)

    old_data = {
        "title": post.title,
        "content": post.content,
        "visibility": post.visibility,
    }

    if body.title is not None:
        post.title = body.title
    if body.content is not None:
        post.content = body.content
    if body.visibility is not None:
        post.visibility = body.visibility

    post.updated_at = utcnow()
    db.commit()

    from app.services.community.audit import AuditService
    AuditService.log(
        db, current_user.uid,
        AuditService.ACTION_UPDATE_POST,
        "post", post_id,
        before_value=old_data,
        after_value={"title": post.title, "content": post.content},
    )

    return success_response(msg="更新成功")


# --------------------------------------------------------------------------- #
# 5. Delete Post
# --------------------------------------------------------------------------- #
@router.delete("/posts/{post_id}")
async def delete_post(
    request: Request,
    post_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Delete a post. Author or admin only."""
    ok = PostService.delete_post(db, post_id, current_user)
    if not ok:
        raise AuthException(msg="无权删除或帖子不存在", code=403)
    return success_response(msg="删除成功")


# --------------------------------------------------------------------------- #
# 6. My Posts
# --------------------------------------------------------------------------- #
@router.get("/posts/my")
async def my_posts(
    request: Request,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Get current user's posts."""
    data = PostService.list_posts(
        db, current_user, page, page_size, author_uid=current_user.uid,
    )
    return success_response(data=data)


# --------------------------------------------------------------------------- #
# 7. Create Comment
# --------------------------------------------------------------------------- #
@router.post("/comments")
async def create_comment(
    request: Request,
    body: CreateCommentRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Create a comment or reply."""
    post_id = request.query_params.get("post_id")
    if not post_id:
        raise AuthException(msg="缺少post_id参数", code=400)
    post_id = int(post_id)

    comment, result = CommentService.create_comment(
        db, current_user, post_id, body.content, body.parent_id,
    )
    if comment is None:
        raise AuthException(msg=result.get("error", "评论失败"), code=400)
    return success_response(msg="评论成功", data={"id": comment.id, **result})


# --------------------------------------------------------------------------- #
# 8. Get Comments
# --------------------------------------------------------------------------- #
@router.get("/comments/{post_id}")
async def get_comments(
    request: Request,
    post_id: int,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    current_user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Get comments for a post (3-level nested tree)."""
    data = CommentService.get_comments(db, post_id, current_user, page, page_size)
    return success_response(data=data)


# --------------------------------------------------------------------------- #
# 9. Toggle Like
# --------------------------------------------------------------------------- #
@router.post("/like")
async def toggle_like(
    request: Request,
    body: ToggleLikeRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Toggle like on a post or comment."""
    result = InteractionService.toggle_like(
        db, current_user, body.target_type, body.target_id,
    )
    if "error" in result:
        raise AuthException(msg=result["error"], code=400)
    return success_response(data=result)


# --------------------------------------------------------------------------- #
# 10. Toggle Bookmark
# --------------------------------------------------------------------------- #
@router.post("/bookmark")
async def toggle_bookmark(
    request: Request,
    body: ToggleBookmarkRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Toggle bookmark on a post."""
    result = InteractionService.toggle_bookmark(db, current_user, body.post_id)
    if "error" in result:
        raise AuthException(msg=result["error"], code=400)
    return success_response(data=result)


# --------------------------------------------------------------------------- #
# 11. My Bookmarks
# --------------------------------------------------------------------------- #
@router.get("/bookmarks")
async def my_bookmarks(
    request: Request,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Get current user's bookmarked posts."""
    data = InteractionService.get_user_bookmarks(db, current_user, page, page_size)
    return success_response(data=data)


# --------------------------------------------------------------------------- #
# 12. Submit Report
# --------------------------------------------------------------------------- #
@router.post("/reports")
async def submit_report(
    request: Request,
    body: SubmitReportRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Submit a report on a post or comment."""
    report, result = ReportService.submit_report(
        db, current_user, body.target_type, body.target_id,
        body.reason, body.reason_type,
    )
    if report is None:
        raise AuthException(msg=result.get("error", "举报失败"), code=400)
    return success_response(msg="举报已提交", data={"id": report.id, **result})


# --------------------------------------------------------------------------- #
# 13. Cast Jury Vote
# --------------------------------------------------------------------------- #
@router.post("/reports/{report_id}/vote")
async def cast_jury_vote(
    request: Request,
    report_id: int,
    body: JuryVoteRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Cast a jury vote on a report. Jury-only."""
    if current_user.role != ROLE_JURY:
        raise AuthException(msg="仅评审员可投票", code=403)
    result = ReportService.cast_jury_vote(db, current_user, report_id, body.vote)
    if "error" in result:
        raise AuthException(msg=result["error"], code=400)
    return success_response(data=result)


# --------------------------------------------------------------------------- #
# 14. Get Notifications
# --------------------------------------------------------------------------- #
@router.get("/notifications")
async def get_notifications(
    request: Request,
    unread_only: bool = Query(False),
    limit: int = Query(50, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Get current user's notifications."""
    data = NotificationService.get_user_notifications(
        db, current_user.uid, unread_only, limit,
    )
    unread_count = NotificationService.get_unread_count(db, current_user.uid)
    return success_response(data={"notifications": data, "unread_count": unread_count})


# --------------------------------------------------------------------------- #
# 15. Mark Notification as Read
# --------------------------------------------------------------------------- #
@router.put("/notifications/{notif_id}/read")
async def mark_notification_read(
    request: Request,
    notif_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Mark a single notification as read."""
    ok = NotificationService.mark_as_read(db, notif_id, current_user.uid)
    if not ok:
        raise AuthException(msg="通知不存在", code=404)
    return success_response(msg="已标记为已读")


# --------------------------------------------------------------------------- #
# 16. Mark All Notifications as Read
# --------------------------------------------------------------------------- #
@router.put("/notifications/read-all")
async def mark_all_read(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Mark all notifications as read."""
    count = NotificationService.mark_all_as_read(db, current_user.uid)
    return success_response(msg=f"已标记 {count} 条通知为已读")


# --------------------------------------------------------------------------- #
# 17. Get My Community Profile
# --------------------------------------------------------------------------- #
@router.get("/users/me")
async def my_profile(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Get current user's community profile."""
    data = UserService.get_user_profile(db, current_user)
    return success_response(data=data)


# --------------------------------------------------------------------------- #
# 18. My Reputation Log
# --------------------------------------------------------------------------- #
@router.get("/users/me/reputation-log")
async def my_reputation_log(
    request: Request,
    limit: int = Query(30, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Get current user's reputation change history."""
    data = ReputationService.get_reputation_log(db, current_user.uid, limit)
    return success_response(data=data)


# --------------------------------------------------------------------------- #
# 19. Get My Blocked List
# --------------------------------------------------------------------------- #
@router.get("/users/me/blocked")
async def my_blocked_list(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Get current user's blocked users list."""
    data = BlockService.get_blocked_list(db, current_user)
    return success_response(data=data)


# --------------------------------------------------------------------------- #
# 20. Block / Unblock User
# --------------------------------------------------------------------------- #
@router.post("/users/block")
async def block_user(
    request: Request,
    body: BlockUserRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Block or unblock a user."""
    result = BlockService.toggle_block(db, current_user, body.target_uid)
    if "error" in result:
        raise AuthException(msg=result["error"], code=400)
    return success_response(data=result)


# --------------------------------------------------------------------------- #
# 21. Upload Image
# --------------------------------------------------------------------------- #
@router.post("/upload-image")
async def upload_image(
    request: Request,
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Upload an image for a post. Returns URL.

    Images are stored in the backend/uploads/community/ directory.
    Returns a relative URL that can be embedded in post content.
    """
    import os
    import uuid
    from pathlib import Path

    # Check file size
    content = await file.read()
    max_size_bytes = MAX_IMAGE_SIZE_MB * 1024 * 1024
    if len(content) > max_size_bytes:
        raise AuthException(msg=f"图片大小不能超过 {MAX_IMAGE_SIZE_MB}MB", code=400)

    # Check file type
    allowed_types = {"image/jpeg", "image/png", "image/gif", "image/webp"}
    if file.content_type not in allowed_types:
        raise AuthException(msg="仅支持 JPG/PNG/GIF/WEBP 格式", code=400)

    # Generate safe filename
    ext = Path(file.filename or "image.jpg").suffix or ".jpg"
    safe_filename = f"{uuid.uuid4().hex}{ext}"

    # Save to uploads directory
    upload_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "uploads", "community")
    os.makedirs(upload_dir, exist_ok=True)
    file_path = os.path.join(upload_dir, safe_filename)

    with open(file_path, "wb") as f:
        f.write(content)

    # Return relative URL
    url = f"/uploads/community/{safe_filename}"
    return success_response(msg="上传成功", data={"url": url})


# --------------------------------------------------------------------------- #
# 22. Apply for Jury Membership
# --------------------------------------------------------------------------- #
class JuryApplyRequest(BaseModel):
    reason: str = Field(..., min_length=10, max_length=500)
    qualification: Optional[str] = Field(None, max_length=500)


@router.post("/jury/apply")
async def apply_jury(
    body: JuryApplyRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Apply to become a Jury member."""
    from app.models.community import JuryApplication

    if current_user.role >= 2:
        raise AuthException(msg="您已经是评审员或管理员", code=400)

    if current_user.reputation_score < 80:
        raise AuthException(msg="信誉分过低，需要至少 80 分才能申请", code=400)

    existing = db.query(JuryApplication).filter(
        JuryApplication.applicant_uid == current_user.uid,
        JuryApplication.status.in_([0, 1]),
    ).first()
    if existing:
        if existing.status == 0:
            raise AuthException(msg="您已有待审核的申请，请耐心等待", code=400)
        if existing.status == 1:
            raise AuthException(msg="您的申请已通过，已获得评审员资格", code=400)

    application = JuryApplication(
        applicant_uid=current_user.uid,
        reason=body.reason,
        qualification=body.qualification,
    )
    db.add(application)
    db.commit()
    db.refresh(application)

    # Notify every administrator so they can review the pending application.
    applicant_display = "{}#{}".format(current_user.username, current_user.uid)
    admins = db.query(User).filter(User.role == 1, User.status == 1).all()
    for admin in admins:
        NotificationService.create(
            db=db,
            user_uid=admin.uid,
            notification_type=NotificationService.TYPE_JURY_APPLY,
            content="用户 {} 申请成为评审员，理由：{}".format(
                applicant_display, (body.reason or "")[:80]
            ),
            related_type="jury_application",
            related_id=application.id,
        )

    return success_response(
        msg="申请已提交，等待管理员审核",
        data={"id": application.id, "status": application.status},
    )


# --------------------------------------------------------------------------- #
# 23. Check My Jury Application Status
# --------------------------------------------------------------------------- #
@router.get("/jury/applications/me")
async def my_jury_application(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Get the current user's jury application status."""
    from app.models.community import JuryApplication

    if current_user.role >= 2:
        return success_response(data={
            "already_jury": True,
            "role": current_user.role,
        })

    application = db.query(JuryApplication).filter(
        JuryApplication.applicant_uid == current_user.uid,
    ).order_by(JuryApplication.created_at.desc()).first()

    if not application:
        return success_response(data={"application": None})

    status_map = {0: "pending", 1: "approved", 2: "rejected", 3: "withdrawn"}
    return success_response(data={
        "application": {
            "id": application.id,
            "reason": application.reason,
            "qualification": application.qualification,
            "status": application.status,
            "status_text": status_map.get(application.status, "unknown"),
            "review_note": application.review_note,
            "created_at": application.created_at.isoformat() if application.created_at else None,
            "reviewed_at": application.reviewed_at.isoformat() if application.reviewed_at else None,
        }
    })