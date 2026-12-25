# -*- coding: utf-8 -*-
"""Reputation service — manages user reputation scores and zone-based permissions.

Reputation score range: 0-100 (initial: 100).
Scoring zones determine what actions a user can perform.
Penalties are applied for violations; recovery happens over time.
"""

import logging
from datetime import datetime, timedelta

from app.utils.timeutil import utcnow
from typing import Optional, Dict

from sqlalchemy.orm import Session

from app.models.auth import User
from app.models.community import ReputationLog
from app.services.community.config import (
    get_rep_zone, get_zone_restrictions,
    DEFAULT_PENALTY_POST_SENSITIVE, DEFAULT_PENALTY_COMMENT_SENSITIVE,
    DEFAULT_PENALTY_POST_BANNED, DEFAULT_PENALTY_HIGH_RISK,
    DEFAULT_PENALTY_OFFENSIVE, DEFAULT_RECOVERY_AMOUNT,
    DEFAULT_RECOVERY_INTERVAL_DAYS,
)

logger = logging.getLogger(__name__)


class ReputationService:
    """Manages user reputation scores, zones, and permission checks."""

    # ------------------------------------------------------------------ #
    # Penalty / recovery lookup — can be overridden by system_configs
    # ------------------------------------------------------------------ #
    @staticmethod
    def _get_config_value(db: Session, key: str, default: int) -> int:
        """Get a numeric config value, falling back to default."""
        try:
            from app.models.community import SystemConfig
            cfg = db.query(SystemConfig).filter(SystemConfig.key == key).first()
            if cfg and cfg.value is not None:
                return int(cfg.value)
        except Exception as exc:
            # 配置读取失败回退默认值，不阻断业务
            logger.debug("读取配置 %s 失败，使用默认值 %s: %s", key, default, exc)
        return default

    @classmethod
    def add_penalty(
        cls,
        db: Session,
        user: User,
        reason: str,
        penalty_type: str = "post_sensitive",
        related_type: str = "",
        related_id: Optional[int] = None,
    ) -> int:
        """Apply a penalty to a user's reputation score.

        Returns the new reputation score.
        """
        penalty_map = {
            "post_sensitive": DEFAULT_PENALTY_POST_SENSITIVE,
            "comment_sensitive": DEFAULT_PENALTY_COMMENT_SENSITIVE,
            "post_banned": DEFAULT_PENALTY_POST_BANNED,
            "high_risk": DEFAULT_PENALTY_HIGH_RISK,
            "offensive": DEFAULT_PENALTY_OFFENSIVE,
        }
        amount = penalty_map.get(penalty_type, -5)
        # Try to get from config
        config_key = f"penalty_{penalty_type}"
        cfg_val = cls._get_config_value(db, config_key, amount)
        amount = cfg_val

        new_score = max(0, user.reputation_score + amount)
        user.reputation_score = new_score
        user.last_penalty_time = utcnow()
        user.updated_at = utcnow()

        log = ReputationLog(
            user_uid=user.uid,
            change_type="penalty",
            change_amount=amount,
            reason=reason,
            related_type=related_type,
            related_id=related_id,
        )
        db.add(log)
        db.commit()
        db.refresh(user)

        logger.info(
            "Penalty applied to user %s: %s (penalty_type=%s, amount=%d, score=%d)",
            user.uid, reason, penalty_type, amount, new_score,
        )
        return new_score

    @classmethod
    def add_recovery(
        cls,
        db: Session,
        user: User,
        amount: int,
        reason: str = "auto_recovery",
    ) -> int:
        """Apply a recovery to a user's reputation score."""
        new_score = min(100, user.reputation_score + amount)
        user.reputation_score = new_score
        user.updated_at = utcnow()

        log = ReputationLog(
            user_uid=user.uid,
            change_type="recovery",
            change_amount=amount,
            reason=reason,
        )
        db.add(log)
        db.commit()
        db.refresh(user)

        logger.info("Recovery applied to user %s: +%d (score=%d)", user.uid, amount, new_score)
        return new_score

    @classmethod
    def manual_adjust(
        cls,
        db: Session,
        user: User,
        amount: int,
        reason: str,
    ) -> int:
        """Manually adjust reputation score (admin only)."""
        new_score = max(0, min(100, user.reputation_score + amount))
        user.reputation_score = new_score
        user.updated_at = utcnow()

        log = ReputationLog(
            user_uid=user.uid,
            change_type="manual",
            change_amount=amount,
            reason=reason,
        )
        db.add(log)
        db.commit()
        db.refresh(user)

        logger.info("Manual reputation adjustment for user %s: %+d (score=%d)", user.uid, amount, new_score)
        return new_score

    @classmethod
    def auto_recovery_check(cls, db: Session) -> Dict:
        """Check all users and apply recovery if they've been clean for the interval.

        Returns summary of changes.
        """
        interval_days = cls._get_config_value(
            db, "recovery_interval_days", DEFAULT_RECOVERY_INTERVAL_DAYS
        )
        recovery_amount = cls._get_config_value(
            db, "recovery_amount", DEFAULT_RECOVERY_AMOUNT
        )

        cutoff = utcnow() - timedelta(days=interval_days)
        eligible_users = db.query(User).filter(
            User.reputation_score < 100,
            (User.last_penalty_time.is_(None)) | (User.last_penalty_time < cutoff),
        ).all()

        recovered = []
        for user in eligible_users:
            if user.reputation_score < 100:
                new_score = min(100, user.reputation_score + recovery_amount)
                user.reputation_score = new_score
                user.updated_at = utcnow()

                log = ReputationLog(
                    user_uid=user.uid,
                    change_type="recovery",
                    change_amount=recovery_amount,
                    reason=f"Auto recovery ({interval_days} days clean)",
                )
                db.add(log)
                recovered.append({"uid": user.uid, "new_score": new_score})

        if recovered:
            db.commit()
            logger.info("Auto recovery applied to %d users", len(recovered))

        return {"recovered_count": len(recovered), "recovered": recovered}

    @classmethod
    def get_user_zone(cls, user: User) -> str:
        """Get the reputation zone for a user."""
        return get_rep_zone(user.reputation_score)

    @classmethod
    def get_user_restrictions(cls, user: User) -> dict:
        """Get the permission restrictions for a user."""
        zone = cls.get_user_zone(user)
        return get_zone_restrictions(zone)

    @classmethod
    def check_permission(
        cls,
        user: User,
        action: str,
    ) -> bool:
        """Check if a user has permission to perform an action.

        Args:
            user: The User model instance.
            action: One of: "post", "comment", "like", "bookmark"

        Returns:
            True if allowed, False if denied.
        """
        # Admin always allowed
        if user.role == 1:
            return True

        restrictions = cls.get_user_restrictions(user)
        perm_map = {
            "post": restrictions.get("can_post", False),
            "comment": restrictions.get("can_comment", False),
            "like": restrictions.get("can_like", False),
            "bookmark": restrictions.get("can_bookmark", False),
        }
        return perm_map.get(action, False)

    @classmethod
    def post_needs_review(cls, user: User) -> bool:
        """Check if user's posts need admin review."""
        restrictions = cls.get_user_restrictions(user)
        return restrictions.get("post_needs_review", False)

    @classmethod
    def comment_needs_review(cls, user: User) -> bool:
        """Check if user's comments need admin review."""
        restrictions = cls.get_user_restrictions(user)
        return restrictions.get("comment_needs_review", False)

    @classmethod
    def get_reputation_log(
        cls,
        db: Session,
        user_uid: int,
        limit: int = 30,
    ) -> list:
        """Get reputation change history for a user."""
        logs = (
            db.query(ReputationLog)
            .filter(ReputationLog.user_uid == user_uid)
            .order_by(ReputationLog.created_at.desc())
            .limit(limit)
            .all()
        )
        return [
            {
                "id": l.id,
                "change_type": l.change_type,
                "change_amount": l.change_amount,
                "reason": l.reason,
                "related_type": l.related_type,
                "related_id": l.related_id,
                "created_at": l.created_at.isoformat() if l.created_at else None,
            }
            for l in logs
        ]