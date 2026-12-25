# -*- coding: utf-8 -*-
"""Admin router — admin-only API endpoints.

Endpoints (prefix /api/v1/admin):
    PUT  /user/credit  — modify a user's credit level
    GET  /user/list    — query user list (paginated, searchable)
    PUT  /user/status  — ban / unban a user
"""

import logging
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session
from sqlalchemy import or_

from app.database import get_db
from app.dependencies import rate_limit, get_admin_user
from app.models.auth import User, ROLE_JURY
from app.schemas.auth import UpdateCreditRequest, UpdateStatusRequest
from app.utils.response import success_response
from app.utils.timeutil import utcnow
from app.utils.exceptions import ErrorCode, raise_error

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/admin", tags=["Admin"])


# --------------------------------------------------------------------------- #
# 1. Modify user credit level
# --------------------------------------------------------------------------- #
@router.put("/user/credit")
async def update_user_credit(
    request: Request,
    body: UpdateCreditRequest,
    current_admin: User = Depends(get_admin_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Admin-only: modify a user's credit level (0=unclassified, 1=high, 2=low)."""
    target = db.query(User).filter(User.uid == body.target_uid).first()
    if target is None:
        raise_error(ErrorCode.UID_NOT_FOUND)

    old_level = target.credit_level
    target.credit_level = body.credit_level
    target.updated_at = utcnow()
    db.commit()
    db.refresh(target)

    logger.info(
        "Admin %s updated user %s credit: %s -> %s",
        current_admin.uid, target.uid, old_level, target.credit_level,
    )

    return success_response(
        msg="诚信等级更新成功",
        data={
            "uid": target.uid,
            "username": target.username,
            "old_credit_level": old_level,
            "new_credit_level": target.credit_level,
        },
    )


# --------------------------------------------------------------------------- #
# 2. Query user list (paginated, searchable)
# --------------------------------------------------------------------------- #
@router.get("/user/list")
async def list_users(
    request: Request,
    page: int = Query(1, ge=1, description="Page number (1-based)"),
    page_size: int = Query(20, ge=1, le=100, description="Items per page"),
    keyword: str = Query("", description="Search keyword (email or username)"),
    current_admin: User = Depends(get_admin_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Admin-only: query user list with pagination and optional keyword search."""
    query = db.query(User)

    if keyword:
        pattern = f"%{keyword}%"
        query = query.filter(
            or_(User.email.like(pattern), User.username.like(pattern))
        )

    total = query.count()
    users = (
        query.order_by(User.uid.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    return success_response(
        msg="success",
        data={
            "total": total,
            "page": page,
            "page_size": page_size,
            "users": [
                {
                    "uid": u.uid,
                    "email": u.email,
                    "username": u.username,
                    "role": u.role,
                    "credit_level": u.credit_level,
                    "status": u.status,
                    "banned": u.status == 0,
                    "is_jury": u.jury_eligible == 1 or u.role == ROLE_JURY,
                    "reputation": u.reputation_score,
                    "created_at": u.created_at.isoformat() if u.created_at else None,
                }
                for u in users
            ],
        },
    )


# --------------------------------------------------------------------------- #
# 3. Ban / unban a user
# --------------------------------------------------------------------------- #
@router.put("/user/status")
async def update_user_status(
    request: Request,
    body: UpdateStatusRequest,
    current_admin: User = Depends(get_admin_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Admin-only: ban (status=0) or unban (status=1) a user.

    Banning a user also invalidates all their existing tokens (token_version++).
    """
    target = db.query(User).filter(User.uid == body.target_uid).first()
    if target is None:
        raise_error(ErrorCode.UID_NOT_FOUND)

    # Prevent admin from banning themselves
    if target.uid == current_admin.uid:
        raise_error(ErrorCode.PERMISSION_DENIED)

    old_status = target.status
    target.status = body.status

    # If banning, invalidate all tokens
    if body.status == 0:
        target.token_version += 1

    target.updated_at = utcnow()
    db.commit()
    db.refresh(target)

    action = "封禁" if body.status == 0 else "解封"
    logger.info("Admin %s %s user %s", current_admin.uid, action, target.uid)

    return success_response(
        msg=f"用户已{action}",
        data={
            "uid": target.uid,
            "username": target.username,
            "old_status": old_status,
            "new_status": target.status,
        },
    )
