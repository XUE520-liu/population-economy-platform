# -*- coding: utf-8 -*-
"""Audit logging service — immutable operation trail for key actions."""

import json
import logging
from datetime import datetime
from typing import Optional, Any

from sqlalchemy.orm import Session

from app.models.community import AuditLog

logger = logging.getLogger(__name__)


class AuditService:
    """Records immutable audit logs for community module operations."""

    ACTION_CREATE_POST = "create_post"
    ACTION_UPDATE_POST = "update_post"
    ACTION_DELETE_POST = "delete_post"
    ACTION_CREATE_COMMENT = "create_comment"
    ACTION_DELETE_COMMENT = "delete_comment"
    ACTION_COLLAPSE_COMMENT = "collapse_comment"
    ACTION_RESTORE_COMMENT = "restore_comment"
    ACTION_LIKE = "like"
    ACTION_UNLIKE = "unlike"
    ACTION_BOOKMARK = "bookmark"
    ACTION_UNBOOKMARK = "unbookmark"
    ACTION_REPORT = "report"
    ACTION_REPORT_RESOLVED = "report_resolved"
    ACTION_JURY_VOTE = "jury_vote"
    ACTION_PENALTY = "penalty"
    ACTION_REPUTATION_CHANGE = "reputation_change"
    ACTION_CONFIG_CHANGE = "config_change"
    ACTION_BLOCK_USER = "block_user"
    ACTION_UNBLOCK_USER = "unblock_user"
    ACTION_SEND_NOTIFICATION = "send_notification"

    @classmethod
    def log(
        cls,
        db: Session,
        operator_uid: int,
        action: str,
        target_type: str,
        target_id: int,
        before_value: Optional[Any] = None,
        after_value: Optional[Any] = None,
        ip_address: Optional[str] = None,
    ) -> AuditLog:
        """Create an audit log entry.

        Args:
            db: SQLAlchemy session.
            operator_uid: UID of the user performing the action.
            action: Action type constant.
            target_type: Type of the target (post/comment/report/etc).
            target_id: ID of the target entity.
            before_value: State before the change (dict/object).
            after_value: State after the change (dict/object).
            ip_address: Request IP for traceability.

        Returns:
            The created AuditLog record.
        """
        log = AuditLog(
            operator_uid=operator_uid,
            action=action,
            target_type=target_type,
            target_id=target_id,
            before_value=json.dumps(before_value, ensure_ascii=False) if before_value else None,
            after_value=json.dumps(after_value, ensure_ascii=False) if after_value else None,
            ip_address=ip_address,
        )
        db.add(log)
        db.commit()
        db.refresh(log)

        logger.info(
            "AUDIT: user=%s action=%s target=%s:%s",
            operator_uid, action, target_type, target_id,
        )
        return log

    @classmethod
    def query_logs(
        cls,
        db: Session,
        operator_uid: Optional[int] = None,
        action: Optional[str] = None,
        target_type: Optional[str] = None,
        start_time: Optional[datetime] = None,
        end_time: Optional[datetime] = None,
        page: int = 1,
        page_size: int = 50,
    ) -> dict:
        """Query audit logs with optional filters.

        Returns paginated results.
        """
        query = db.query(AuditLog)

        if operator_uid is not None:
            query = query.filter(AuditLog.operator_uid == operator_uid)
        if action is not None:
            query = query.filter(AuditLog.action == action)
        if target_type is not None:
            query = query.filter(AuditLog.target_type == target_type)
        if start_time is not None:
            query = query.filter(AuditLog.created_at >= start_time)
        if end_time is not None:
            query = query.filter(AuditLog.created_at <= end_time)

        total = query.count()
        logs = (
            query.order_by(AuditLog.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
            .all()
        )

        return {
            "total": total,
            "page": page,
            "page_size": page_size,
            "logs": [
                {
                    "id": l.id,
                    "operator_uid": l.operator_uid,
                    "action": l.action,
                    "target_type": l.target_type,
                    "target_id": l.target_id,
                    "before_value": json.loads(l.before_value) if l.before_value else None,
                    "after_value": json.loads(l.after_value) if l.after_value else None,
                    "ip_address": l.ip_address,
                    "created_at": l.created_at.isoformat() if l.created_at else None,
                }
                for l in logs
            ],
        }