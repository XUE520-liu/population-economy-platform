# -*- coding: utf-8 -*-
"""举报服务 — 举报提交、评审团投票、管理员处置与处罚执行。"""

import random
from datetime import datetime, timedelta

from app.utils.timeutil import utcnow
from typing import Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.auth import STATUS_BANNED, User
from app.models.community import (
    Comment,
    JuryVote,
    Post,
    Report,
    COMMENT_STATUS_AUTO_COLLAPSED,
    COMMENT_STATUS_DELETED,
    POST_STATUS_AUTO_COLLAPSED,
    POST_STATUS_DELETED,
    REPORT_SEVERITY_HIGH,
    REPORT_SEVERITY_MILD,
    REPORT_STATUS_ADMIN_REVIEW,
    REPORT_STATUS_DISMISSED,
    REPORT_STATUS_JURY_VOTING,
    REPORT_STATUS_PENDING,
    REPORT_STATUS_RESOLVED,
)
from app.services.community.audit import AuditService
from app.services.community.notification import NotificationService
from app.services.community.reputation import ReputationService
from app.utils.sensitive import SensitiveFilter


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
        existing_count = (
            db.query(func.count(Report.id))
            .filter(
                Report.target_type == target_type,
                Report.target_id == target_id,
            )
            .scalar()
            or 0
        )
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
        existing = (
            db.query(Report)
            .filter(
                Report.reporter_uid == user.uid,
                Report.target_type == target_type,
                Report.target_id == target_id,
                Report.status.in_(
                    [REPORT_STATUS_PENDING, REPORT_STATUS_JURY_VOTING, REPORT_STATUS_ADMIN_REVIEW]
                ),
            )
            .first()
        )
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
            report.jury_deadline = utcnow() + timedelta(hours=deadline_hours)

        db.add(report)
        db.flush()

        AuditService.log(
            db,
            user.uid,
            AuditService.ACTION_REPORT,
            target_type,
            target_id,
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
        reports = (
            query.order_by(Report.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
        )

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
        jurors = (
            db.query(User)
            .filter(
                User.jury_eligible == 1,
                User.uid != report.reporter_uid,
                User.status == 1,
            )
            .all()
        )

        if not jurors:
            # Auto-escalate to admin if no jurors
            report.status = REPORT_STATUS_ADMIN_REVIEW
            db.commit()
            return []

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
        existing = (
            db.query(JuryVote)
            .filter(
                JuryVote.report_id == report_id,
                JuryVote.juror_uid == user.uid,
            )
            .first()
        )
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

        if quorum_met or (report.jury_deadline and utcnow() > report.jury_deadline):
            report.status = REPORT_STATUS_ADMIN_REVIEW

        AuditService.log(
            db,
            user.uid,
            AuditService.ACTION_JURY_VOTE,
            "report",
            report_id,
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
        report.resolved_at = utcnow()

        if decision == 1:
            # Violation — apply penalty
            cls._apply_penalty(db, report, penalty)
            report.status = REPORT_STATUS_RESOLVED
        else:
            report.status = REPORT_STATUS_DISMISSED

        # Notify reporter
        NotificationService.create(
            db,
            report.reporter_uid,
            NotificationService.TYPE_REPORT_HANDLED,
            f"您的举报(#{report_id})已处理：{'违规' if decision == 1 else '未违规'}",
            related_type="report",
            related_id=report_id,
        )

        AuditService.log(
            db,
            admin.uid,
            AuditService.ACTION_REPORT_RESOLVED,
            "report",
            report_id,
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
                db,
                target_user,
                reason=f"{target_content_label}被判定违规(封禁): {report.reason}",
                penalty_type="high_risk",
                related_type="report",
                related_id=report.id,
            )
            # Actually ban the user
            target_user.status = STATUS_BANNED
        elif penalty in ("delete_content", "collapse_content", "deduct_points"):
            ReputationService.add_penalty(
                db,
                target_user,
                reason=f"{target_content_label}被判定违规: {report.reason}",
                penalty_type="offensive",
                related_type="report",
                related_id=report.id,
            )
