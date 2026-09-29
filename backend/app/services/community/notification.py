# -*- coding: utf-8 -*-
"""Notification service — generates user-facing notifications."""

import logging
from datetime import datetime
from typing import Optional

from sqlalchemy.orm import Session

from app.models.community import Notification

logger = logging.getLogger(__name__)


class NotificationService:
    """Manages user notifications."""

    TYPE_LIKE = "like"
    TYPE_COMMENT = "comment"
    TYPE_BOOKMARK = "bookmark"
    TYPE_REPORT_HANDLED = "report_handled"
    TYPE_REPUTATION_CHANGE = "reputation_change"
    TYPE_JURY_APPLY = "jury_apply"        # 新评审员申请（通知管理员）
    TYPE_JURY_RESULT = "jury_result"      # 评审员申请审核结果（通知申请人）
    TYPE_SYSTEM = "system"

    @classmethod
    def create(
        cls,
        db: Session,
        user_uid: int,
        notification_type: str,
        content: str,
        related_type: Optional[str] = None,
        related_id: Optional[int] = None,
    ) -> Notification:
        """Create a new notification for a user."""
        notif = Notification(
            user_uid=user_uid,
            type=notification_type,
            content=content,
            related_type=related_type,
            related_id=related_id,
        )
        db.add(notif)
        db.commit()
        db.refresh(notif)
        return notif

    @classmethod
    def get_user_notifications(
        cls,
        db: Session,
        user_uid: int,
        unread_only: bool = False,
        limit: int = 50,
    ) -> list:
        """Get notifications for a user."""
        query = db.query(Notification).filter(Notification.user_uid == user_uid)
        if unread_only:
            query = query.filter(Notification.is_read == 0)
        notifications = (
            query.order_by(Notification.created_at.desc())
            .limit(limit)
            .all()
        )
        return [
            {
                "id": n.id,
                "type": n.type,
                "content": n.content,
                "related_type": n.related_type,
                "related_id": n.related_id,
                "is_read": bool(n.is_read),
                "created_at": n.created_at.isoformat() if n.created_at else None,
            }
            for n in notifications
        ]

    @classmethod
    def mark_as_read(
        cls,
        db: Session,
        notification_id: int,
        user_uid: int,
    ) -> bool:
        """Mark a notification as read."""
        notif = db.query(Notification).filter(
            Notification.id == notification_id,
            Notification.user_uid == user_uid,
        ).first()
        if notif:
            notif.is_read = 1
            db.commit()
            return True
        return False

    @classmethod
    def mark_all_as_read(
        cls,
        db: Session,
        user_uid: int,
    ) -> int:
        """Mark all unread notifications as read. Returns count updated."""
        count = db.query(Notification).filter(
            Notification.user_uid == user_uid,
            Notification.is_read == 0,
        ).update({"is_read": 1})
        db.commit()
        return count

    @classmethod
    def get_unread_count(
        cls,
        db: Session,
        user_uid: int,
    ) -> int:
        """Get count of unread notifications."""
        return db.query(Notification).filter(
            Notification.user_uid == user_uid,
            Notification.is_read == 0,
        ).count()