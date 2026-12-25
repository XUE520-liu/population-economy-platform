# -*- coding: utf-8 -*-
"""Admin community router — admin-only endpoints for report handling, penalties, config.

Endpoints (prefix /api/v1/admin/community):
    Reports:
        GET    /reports              — list all reports
        GET    /reports/{id}         — get report detail
        POST   /reports/{id}/resolve — resolve report (admin decision)

    Content management:
        DELETE /posts/{id}           — force delete post
        PUT    /posts/{id}/status    — update post status
        DELETE /comments/{id}        — force delete comment
        PUT    /comments/{id}/status — update comment status

    User management:
        PUT    /users/{uid}/reputation — adjust reputation score
        PUT    /users/{uid}/jury     — toggle jury eligibility
        POST   /users/{uid}/ban      — ban/unban user

    System config:
        GET    /configs              — list all configs
        PUT    /configs/{key}        — update config value
        GET    /configs/{key}        — get single config

    Audit:
        GET    /audit-logs           — query audit logs

    Reputation:
        POST   /reputation/auto-recovery — trigger auto recovery check
"""

import logging
from typing import Any, Optional

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field

from app.database import get_db
from app.dependencies import get_admin_user
from app.models.auth import User, ROLE_JURY
from app.models.community import (
    Post, Comment, Report, ReputationLog, AuditLog, SystemConfig, JuryApplication,
    POST_STATUS_DELETED, POST_STATUS_NORMAL, POST_STATUS_AUTO_COLLAPSED,
    POST_STATUS_PENDING_REVIEW,
    COMMENT_STATUS_DELETED, COMMENT_STATUS_NORMAL,
    REPORT_STATUS_RESOLVED, REPORT_STATUS_DISMISSED,
)
from app.services.community.reports import ReportService
from app.utils.timeutil import utcnow
from app.services.community.reputation import ReputationService
from app.services.community.audit import AuditService
from app.services.community.notification import NotificationService
from app.services.community.config import DEFAULT_SYSTEM_CONFIGS
from app.utils.response import success_response
from app.utils.exceptions import AuthException, raise_error

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/admin/community", tags=["Admin Community"])


# --------------------------------------------------------------------------- #
# Request Models
# --------------------------------------------------------------------------- #
class ResolveReportRequest(BaseModel):
    decision: int = Field(..., ge=0, le=1, description="0=not_violation, 1=violation")
    penalty: str = Field("", description="Penalty action: delete/collapse/deduct_points/ban")
    note: str = Field("", max_length=500)


class UpdatePostStatusRequest(BaseModel):
    status: int = Field(...)


class UpdateCommentStatusRequest(BaseModel):
    status: int = Field(...)


class AdjustReputationRequest(BaseModel):
    amount: int = Field(..., description="Positive for recovery, negative for penalty")
    reason: str = Field(..., min_length=1, max_length=500)


class ToggleJuryRequest(BaseModel):
    enable: bool = Field(...)


class BanUserRequest(BaseModel):
    status: int = Field(..., ge=0, le=1)


class UpdateConfigRequest(BaseModel):
    value: str = Field(...)
    description: Optional[str] = None


# --------------------------------------------------------------------------- #
# 1. List Reports
# --------------------------------------------------------------------------- #
@router.get("/reports")
async def list_reports(
    request: Request,
    status: Optional[int] = Query(None),
    severity: Optional[int] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    current_admin: User = Depends(get_admin_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Admin: list all reports."""
    data = ReportService.list_reports(db, status, severity, page, page_size)
    return success_response(data=data)


# --------------------------------------------------------------------------- #
# 2. Get Report Detail
# --------------------------------------------------------------------------- #
@router.get("/reports/{report_id}")
async def get_report(
    request: Request,
    report_id: int,
    current_admin: User = Depends(get_admin_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Admin: get report detail."""
    data = ReportService.get_report(db, report_id)
    if data is None:
        raise AuthException(msg="举报工单不存在", code=404)
    return success_response(data=data)


# --------------------------------------------------------------------------- #
# 3. Resolve Report
# --------------------------------------------------------------------------- #
@router.post("/reports/{report_id}/resolve")
async def resolve_report(
    request: Request,
    report_id: int,
    body: ResolveReportRequest,
    current_admin: User = Depends(get_admin_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Admin: resolve a report with decision and penalty."""
    result = ReportService.resolve_report(
        db, current_admin, report_id,
        body.decision, body.penalty, body.note,
    )
    if "error" in result:
        raise AuthException(msg=result["error"], code=400)
    return success_response(msg="处理成功", data=result)


# --------------------------------------------------------------------------- #
# 4. Force Delete Post
# --------------------------------------------------------------------------- #
@router.delete("/posts/{post_id}")
async def admin_delete_post(
    request: Request,
    post_id: int,
    current_admin: User = Depends(get_admin_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Admin: force delete any post."""
    post = db.query(Post).filter(Post.id == post_id).first()
    if not post:
        raise AuthException(msg="帖子不存在", code=404)

    old_status = post.status
    post.status = POST_STATUS_DELETED
    post.updated_at = utcnow()

    AuditService.log(
        db, current_admin.uid,
        AuditService.ACTION_DELETE_POST,
        "post", post_id,
        before_value={"status": old_status},
        after_value={"status": POST_STATUS_DELETED},
    )
    db.commit()
    return success_response(msg="帖子已删除")


# --------------------------------------------------------------------------- #
# 5. Update Post Status
# --------------------------------------------------------------------------- #
@router.put("/posts/{post_id}/status")
async def admin_update_post_status(
    request: Request,
    post_id: int,
    body: UpdatePostStatusRequest,
    current_admin: User = Depends(get_admin_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Admin: update post status."""
    post = db.query(Post).filter(Post.id == post_id).first()
    if not post:
        raise AuthException(msg="帖子不存在", code=404)

    old_status = post.status
    post.status = body.status
    post.updated_at = utcnow()

    AuditService.log(
        db, current_admin.uid,
        AuditService.ACTION_UPDATE_POST,
        "post", post_id,
        before_value={"status": old_status},
        after_value={"status": body.status},
    )
    db.commit()
    return success_response(msg="状态更新成功")


# --------------------------------------------------------------------------- #
# 6. Force Delete Comment
# --------------------------------------------------------------------------- #
@router.delete("/comments/{comment_id}")
async def admin_delete_comment(
    request: Request,
    comment_id: int,
    current_admin: User = Depends(get_admin_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Admin: force delete any comment."""
    comment = db.query(Comment).filter(Comment.id == comment_id).first()
    if not comment:
        raise AuthException(msg="评论不存在", code=404)

    old_status = comment.status
    comment.status = COMMENT_STATUS_DELETED
    db.commit()

    AuditService.log(
        db, current_admin.uid,
        AuditService.ACTION_DELETE_COMMENT,
        "comment", comment_id,
        before_value={"status": old_status},
        after_value={"status": COMMENT_STATUS_DELETED},
    )
    return success_response(msg="评论已删除")


# --------------------------------------------------------------------------- #
# 7. Update Comment Status
# --------------------------------------------------------------------------- #
@router.put("/comments/{comment_id}/status")
async def admin_update_comment_status(
    request: Request,
    comment_id: int,
    body: UpdateCommentStatusRequest,
    current_admin: User = Depends(get_admin_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Admin: update comment status."""
    comment = db.query(Comment).filter(Comment.id == comment_id).first()
    if not comment:
        raise AuthException(msg="评论不存在", code=404)

    old_status = comment.status
    comment.status = body.status
    db.commit()

    AuditService.log(
        db, current_admin.uid,
        AuditService.ACTION_UPDATE_POST,
        "comment", comment_id,
        before_value={"status": old_status},
        after_value={"status": body.status},
    )
    return success_response(msg="状态更新成功")


# --------------------------------------------------------------------------- #
# 8. Adjust User Reputation
# --------------------------------------------------------------------------- #
@router.put("/users/{target_uid}/reputation")
async def adjust_reputation(
    request: Request,
    target_uid: int,
    body: AdjustReputationRequest,
    current_admin: User = Depends(get_admin_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Admin: manually adjust a user's reputation score."""
    target = db.query(User).filter(User.uid == target_uid).first()
    if not target:
        raise AuthException(msg="用户不存在", code=404)

    new_score = ReputationService.manual_adjust(
        db, target, body.amount, body.reason,
    )
    return success_response(
        msg="信誉分调整成功",
        data={"uid": target_uid, "new_score": new_score},
    )


# --------------------------------------------------------------------------- #
# 9. Toggle Jury Eligibility
# --------------------------------------------------------------------------- #
@router.put("/users/{target_uid}/jury")
async def toggle_jury(
    request: Request,
    target_uid: int,
    body: ToggleJuryRequest,
    current_admin: User = Depends(get_admin_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Admin: toggle a user's jury eligibility."""
    target = db.query(User).filter(User.uid == target_uid).first()
    if not target:
        raise AuthException(msg="用户不存在", code=404)

    target.jury_eligible = 1 if body.enable else 0
    if body.enable:
        target.role = ROLE_JURY
    elif target.role == ROLE_JURY:
        target.role = 0

    target.updated_at = utcnow()
    db.commit()

    AuditService.log(
        db, current_admin.uid,
        AuditService.ACTION_CONFIG_CHANGE,
        "user", target_uid,
        after_value={"jury_eligible": target.jury_eligible},
    )
    return success_response(
        msg=f"评审员资格已{'开启' if body.enable else '关闭'}",
    )


# --------------------------------------------------------------------------- #
# 10. Ban / Unban User
# --------------------------------------------------------------------------- #
@router.post("/users/{target_uid}/ban")
async def admin_ban_user(
    request: Request,
    target_uid: int,
    body: BanUserRequest,
    current_admin: User = Depends(get_admin_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Admin: ban or unban a user (also invalidates tokens)."""
    target = db.query(User).filter(User.uid == target_uid).first()
    if not target:
        raise AuthException(msg="用户不存在", code=404)

    if target.uid == current_admin.uid:
        raise AuthException(msg="不能封禁自己", code=400)

    target.status = body.status
    if body.status == 0:
        target.token_version += 1
    target.updated_at = utcnow()
    db.commit()

    action = "封禁" if body.status == 0 else "解封"
    AuditService.log(
        db, current_admin.uid,
        AuditService.ACTION_PENALTY,
        "user", target_uid,
        after_value={"status": body.status},
    )
    return success_response(msg=f"用户已{action}")


# --------------------------------------------------------------------------- #
# 11. List System Configs
# --------------------------------------------------------------------------- #
@router.get("/configs")
async def list_configs(
    request: Request,
    current_admin: User = Depends(get_admin_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Admin: list all system configs."""
    configs = db.query(SystemConfig).order_by(SystemConfig.key.asc()).all()
    if not configs:
        # Seed defaults
        from app.services.community.config import DEFAULT_SYSTEM_CONFIGS
        for cfg_data in DEFAULT_SYSTEM_CONFIGS:
            cfg = SystemConfig(
                key=cfg_data["key"],
                value=cfg_data["value"],
                description=cfg_data.get("description", ""),
            )
            db.add(cfg)
        db.commit()
        configs = db.query(SystemConfig).order_by(SystemConfig.key.asc()).all()

    return success_response(
        data=[
            {"key": c.key, "value": c.value, "description": c.description}
            for c in configs
        ]
    )


# --------------------------------------------------------------------------- #
# 12. Get Single Config
# --------------------------------------------------------------------------- #
@router.get("/configs/{key}")
async def get_config(
    request: Request,
    key: str,
    current_admin: User = Depends(get_admin_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Admin: get a single config value."""
    cfg = db.query(SystemConfig).filter(SystemConfig.key == key).first()
    if not cfg:
        raise AuthException(msg="配置项不存在", code=404)
    return success_response(data={"key": cfg.key, "value": cfg.value, "description": cfg.description})


# --------------------------------------------------------------------------- #
# 13. Update Config
# --------------------------------------------------------------------------- #
@router.put("/configs/{key}")
async def update_config(
    request: Request,
    key: str,
    body: UpdateConfigRequest,
    current_admin: User = Depends(get_admin_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Admin: update a system config value."""
    cfg = db.query(SystemConfig).filter(SystemConfig.key == key).first()
    old_value = cfg.value if cfg else None

    if cfg:
        cfg.value = body.value
        if body.description is not None:
            cfg.description = body.description
    else:
        cfg = SystemConfig(
            key=key,
            value=body.value,
            description=body.description or "",
        )
        db.add(cfg)

    db.commit()

    AuditService.log(
        db, current_admin.uid,
        AuditService.ACTION_CONFIG_CHANGE,
        "system_config", key,
        before_value={"value": old_value},
        after_value={"value": body.value},
    )
    return success_response(msg="配置更新成功")


# --------------------------------------------------------------------------- #
# 14. Query Audit Logs
# --------------------------------------------------------------------------- #
@router.get("/audit-logs")
async def query_audit_logs(
    request: Request,
    operator_uid: Optional[int] = Query(None),
    action: Optional[str] = Query(None),
    target_type: Optional[str] = Query(None),
    start_time: Optional[str] = Query(None),
    end_time: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    current_admin: User = Depends(get_admin_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Admin: query audit logs."""
    start_dt = None
    end_dt = None
    if start_time:
        try:
            start_dt = __import__("datetime").datetime.fromisoformat(start_time)
        except ValueError:
            # 非法时间格式：忽略该过滤条件，不阻断查询
            logger.debug("忽略非法 start_time: %s", start_time)
    if end_time:
        try:
            end_dt = __import__("datetime").datetime.fromisoformat(end_time)
        except ValueError:
            # 非法时间格式：忽略该过滤条件，不阻断查询
            logger.debug("忽略非法 end_time: %s", end_time)

    data = AuditService.query_logs(
        db, operator_uid, action, target_type,
        start_dt, end_dt, page, page_size,
    )
    return success_response(data=data)


# --------------------------------------------------------------------------- #
# 15. Trigger Auto Recovery
# --------------------------------------------------------------------------- #
@router.post("/reputation/auto-recovery")
async def trigger_auto_recovery(
    request: Request,
    current_admin: User = Depends(get_admin_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Admin: manually trigger auto-recovery check for all users."""
    data = ReputationService.auto_recovery_check(db)
    return success_response(
        msg=f"已处理 {data['recovered_count']} 位用户的信誉回血",
        data=data,
    )


# --------------------------------------------------------------------------- #
# 14. Jury Applications Management
# --------------------------------------------------------------------------- #
@router.get("/jury/applications")
async def list_jury_applications(
    request: Request,
    status: Optional[int] = Query(None, description="0=pending, 1=approved, 2=rejected, 3=withdrawn"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    current_admin: User = Depends(get_admin_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Admin: list all jury applications with optional status filter."""
    query = db.query(JuryApplication)
    if status is not None:
        query = query.filter(JuryApplication.status == status)

    total = query.count()
    applications = query.order_by(JuryApplication.created_at.desc()) \
        .offset((page - 1) * page_size).limit(page_size).all()

    result = []
    status_map = {0: "pending", 1: "approved", 2: "rejected", 3: "withdrawn"}
    # 批量取申请人，避免逐条查询（原 N+1）
    applicant_uids = {app.applicant_uid for app in applications}
    users_map = {}
    if applicant_uids:
        for u in db.query(User).filter(User.uid.in_(applicant_uids)).all():
            users_map[u.uid] = u

    for app in applications:
        user = users_map.get(app.applicant_uid)
        result.append({
            "id": app.id,
            "applicant_uid": app.applicant_uid,
            "applicant_name": user.username if user else "未知用户",
            "applicant_email": user.email if user else None,
            "applicant_reputation": user.reputation_score if user else 0,
            "reason": app.reason,
            "qualification": app.qualification,
            "status": app.status,
            "status_text": status_map.get(app.status, "unknown"),
            "review_note": app.review_note,
            "created_at": app.created_at.isoformat() if app.created_at else None,
            "reviewed_at": app.reviewed_at.isoformat() if app.reviewed_at else None,
        })

    return success_response(data={
        "total": total,
        "page": page,
        "page_size": page_size,
        "applications": result,
    })


class ReviewJuryApplicationRequest(BaseModel):
    action: int = Field(..., description="1=approve, 2=reject")
    note: Optional[str] = Field(None, max_length=500)


@router.post("/jury/applications/{application_id}/review")
async def review_jury_application(
    application_id: int,
    body: ReviewJuryApplicationRequest,
    request: Request,
    current_admin: User = Depends(get_admin_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Admin: approve or reject a jury application.

    Approving grants the user ROLE_JURY and sets jury_eligible=1.
    """
    application = db.query(JuryApplication).filter(
        JuryApplication.id == application_id
    ).first()
    if not application:
        raise AuthException(msg="申请不存在", code=404)

    if application.status != 0:
        raise AuthException(msg="该申请已被处理", code=400)

    from datetime import datetime
    application.status = body.action
    application.reviewed_by = current_admin.uid
    application.review_note = body.note
    application.reviewed_at = utcnow()

    applicant = db.query(User).filter(User.uid == application.applicant_uid).first()
    if not applicant:
        raise AuthException(msg="申请人不存在", code=404)

    if body.action == 1:
        if applicant.reputation_score < 80:
            raise AuthException(msg="申请人信誉分不足 80，无法批准", code=400)
        applicant.role = ROLE_JURY
        applicant.jury_eligible = 1

    db.commit()

    AuditService.log(
        db=db,
        operator_uid=current_admin.uid,
        action="jury_application_review",
        target_type="jury_application",
        target_id=application_id,
        before_value={"status": 0},
        after_value={"status": body.action, "note": body.note},
    )

    # Notify the applicant of the review result.
    if body.action == 1:
        result_content = "您的评审员申请已通过，已获得评审员资格，请在社区中客观公正地参与评审。"
    else:
        result_content = "您的评审员申请未通过审核。{}".format(
            ("原因：" + body.note) if body.note else ""
        )
    NotificationService.create(
        db=db,
        user_uid=application.applicant_uid,
        notification_type=NotificationService.TYPE_JURY_RESULT,
        content=result_content,
        related_type="jury_application",
        related_id=application_id,
    )

    msg = "已批准，用户已获得评审员资格" if body.action == 1 else "已驳回"
    return success_response(msg=msg)