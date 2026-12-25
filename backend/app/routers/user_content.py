# -*- coding: utf-8 -*-
"""Account-level favorites and feedback endpoints.

Favorite data is scoped to the logged-in account so mini program and web
share the same state. Feedback accepts anonymous submissions but only
logged-in users can list their history.
"""

from typing import Any, Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_user, get_optional_user, rate_limit
from app.models.auth import User
from app.models.user_content import Feedback, UserFavorite
from app.utils.response import success_response

router = APIRouter()


class FavoriteToggleRequest(BaseModel):
    item_type: str = Field(default="news", max_length=20)
    item_id: str = Field(..., min_length=1, max_length=64)


class FeedbackCreateRequest(BaseModel):
    content: str = Field(..., min_length=5, max_length=1000)


def _fmt(dt: Any) -> Optional[str]:
    return dt.isoformat() if dt else None


# --------------------------------------------------------------------------- #
# Favorites
# --------------------------------------------------------------------------- #
@router.get("/favorites")
async def list_favorites(
    item_type: str = Query("news", max_length=20),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """List current user's favorites of one content type."""
    rows = (
        db.query(UserFavorite)
        .filter(
            UserFavorite.user_uid == current_user.uid,
            UserFavorite.item_type == item_type,
        )
        .order_by(UserFavorite.created_at.desc())
        .all()
    )
    return success_response(
        data={
            "items": [
                {"item_id": row.item_id, "created_at": _fmt(row.created_at)}
                for row in rows
            ]
        }
    )


@router.post("/favorites/toggle")
async def toggle_favorite(
    body: FavoriteToggleRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Add or remove a favorite; returns the resulting state."""
    item_id = body.item_id.strip()
    existing = (
        db.query(UserFavorite)
        .filter(
            UserFavorite.user_uid == current_user.uid,
            UserFavorite.item_type == body.item_type,
            UserFavorite.item_id == item_id,
        )
        .first()
    )
    if existing:
        db.delete(existing)
        db.commit()
        return success_response(
            msg="已取消收藏",
            data={"favorited": False, "item_id": item_id},
        )

    db.add(
        UserFavorite(
            user_uid=current_user.uid,
            item_type=body.item_type,
            item_id=item_id,
        )
    )
    db.commit()
    return success_response(
        msg="收藏成功",
        data={"favorited": True, "item_id": item_id},
    )


# --------------------------------------------------------------------------- #
# Feedback
# --------------------------------------------------------------------------- #
@router.post("/feedback")
async def create_feedback(
    body: FeedbackCreateRequest,
    current_user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
    _: None = Depends(rate_limit),
) -> dict[str, Any]:
    """Submit feedback. Anonymous submissions get no uid but are still stored."""
    row = Feedback(
        user_uid=current_user.uid if current_user else None,
        email=current_user.email if current_user else None,
        content=body.content.strip(),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return success_response(
        msg="反馈已提交",
        data={"id": row.id, "created_at": _fmt(row.created_at)},
    )


@router.get("/feedback/mine")
async def my_feedback(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """List the current user's latest feedback entries."""
    rows = (
        db.query(Feedback)
        .filter(Feedback.user_uid == current_user.uid)
        .order_by(Feedback.created_at.desc())
        .limit(20)
        .all()
    )
    return success_response(
        data={
            "items": [
                {
                    "id": row.id,
                    "content": row.content,
                    "status": row.status,
                    "created_at": _fmt(row.created_at),
                }
                for row in rows
            ]
        }
    )
