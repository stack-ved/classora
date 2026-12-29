"""Lightweight database-backed scheduled reminder service for missing assignments.

Guarantees:
- Schedules two reminders per (published assignment, enrolled student):
  1. `before_deadline` (24 hours before deadline)
  2. `after_deadline` (24 hours after deadline)
- Deterministic unique `idempotency_key = f"{assignment_id}:{student_profile_id}:{reminder_type}"`
  prevents duplicate reminders across edits, retries, and server restarts.
- Rechecks all eligibility rules immediately before sending (published/active, not submitted,
  not excused, verified guardian email present).
- Never assigns zero marks for missing submissions (No Silent Zero preserved).
- Cancels pending reminders immediately upon submission or assignment cancellation.
- Reschedules pending reminders cleanly when an assignment deadline is extended.
- Formats deadlines in `Asia/Kathmandu` (NPT).
- Uses EmailJS (or configured email provider) ONLY — zero WhatsApp usage.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import logging
from typing import Any
from uuid import uuid4

from app.domain.models import Assignment, AssignmentStatus, DomainRuleViolationError
from app.integrations.email_delivery import EmailDeliveryProvider
from app.persistence.daily_desk_repository import NEPAL_TZ
from app.persistence.database import (
    DatabaseManager,
    RecordNotFoundError,
    parse_db_bool,
    parse_db_datetime,
)
from app.persistence.guardian_verification_repository import mask_email

logger = logging.getLogger("classora.assignment_reminders")

MAX_REMINDER_RETRIES = 3


def _format_nepal_deadline(dt: datetime | None) -> str:
    if dt is None:
        return "No deadline set"
    local = dt.astimezone(NEPAL_TZ)
    return local.strftime("%Y-%m-%d %I:%M %p NPT")


class AssignmentReminderService:
    """Database-backed missing-assignment reminder scheduler and processor."""

    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    def recover_stale_processing(self, *, now: datetime | None = None) -> int:
        """Reset any reminders left in `processing` after an abrupt server restart back to `pending`."""
        ts = (now or datetime.now(timezone.utc)).isoformat()
        with self._db.transaction() as conn:
            cur = conn.execute(
                """
                UPDATE assignment_reminders
                SET status = 'pending', updated_at = ?
                WHERE status = 'processing'
                """,
                (ts,),
            )
            return int(cur.rowcount or 0)

    def schedule_for_assignment(
        self,
        assignment: Assignment,
        *,
        now: datetime | None = None,
    ) -> dict[str, int]:
        """Schedule or reschedule before/after-deadline reminders for enrolled students."""
        if (
            assignment.status != AssignmentStatus.OPEN
            or assignment.classroom_id is None
            or assignment.due_at is None
        ):
            return {"scheduled": 0, "rescheduled": 0}

        ts = now or datetime.now(timezone.utc)
        ts_iso = ts.isoformat()
        due_utc = assignment.due_at.astimezone(timezone.utc)
        before_iso = (due_utc - timedelta(hours=24)).isoformat()
        after_iso = (due_utc + timedelta(hours=24)).isoformat()

        scheduled = 0
        rescheduled = 0

        with self._db.transaction() as conn:
            members = conn.execute(
                """
                SELECT p.profile_id, p.actor_id
                FROM classroom_memberships m
                JOIN student_profiles p ON p.profile_id = m.student_profile_id
                WHERE m.classroom_id = ? AND m.status = 'active'
                """,
                (assignment.classroom_id,),
            ).fetchall()

            submitted_actors = {
                r["student_id"]
                for r in conn.execute(
                    "SELECT DISTINCT student_id FROM submissions WHERE assignment_id = ?",
                    (assignment.assignment_id,),
                ).fetchall()
            }

            for m in members:
                if m["actor_id"] in submitted_actors:
                    continue

                # Find primary verified (or latest) guardian link for metadata
                g_row = conn.execute(
                    """
                    SELECT link_id, guardian_email
                    FROM student_guardian_links
                    WHERE student_profile_id = ?
                    ORDER BY is_verified DESC, created_at DESC LIMIT 1
                    """,
                    (m["profile_id"],),
                ).fetchone()
                g_link_id = g_row["link_id"] if g_row is not None else None
                masked_email = mask_email(g_row["guardian_email"]) if g_row is not None else None

                for r_type, sched_iso in (
                    ("before_deadline", before_iso),
                    ("after_deadline", after_iso),
                ):
                    idem_key = f"{assignment.assignment_id}:{m['profile_id']}:{r_type}"
                    existing = conn.execute(
                        "SELECT reminder_id, status, scheduled_for FROM assignment_reminders WHERE idempotency_key = ?",
                        (idem_key,),
                    ).fetchone()
                    if existing is None:
                        conn.execute(
                            """
                            INSERT INTO assignment_reminders (
                                reminder_id, idempotency_key, assignment_id,
                                student_profile_id, student_actor_id, guardian_link_id,
                                reminder_type, scheduled_for, status, is_excused,
                                recipient_masked, created_at, updated_at
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?)
                            """,
                            (
                                f"rem_{uuid4().hex[:12]}",
                                idem_key,
                                assignment.assignment_id,
                                m["profile_id"],
                                m["actor_id"],
                                g_link_id,
                                r_type,
                                sched_iso,
                                conn.bool_param(False),
                                masked_email,
                                ts_iso,
                                ts_iso,
                            ),
                        )
                        scheduled += 1
                    elif existing["status"] in ("pending", "failed") and existing["scheduled_for"] != sched_iso:
                        conn.execute(
                            """
                            UPDATE assignment_reminders
                            SET scheduled_for = ?, status = 'pending', updated_at = ?
                            WHERE reminder_id = ?
                            """,
                            (sched_iso, ts_iso, existing["reminder_id"]),
                        )
                        rescheduled += 1

        return {"scheduled": scheduled, "rescheduled": rescheduled}

    def reschedule_for_deadline_change(
        self,
        assignment_id: str,
        *,
        teacher_id: str,
        new_due_at: datetime,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Update an assignment's deadline and reschedule all pending reminders without duplicates."""
        if new_due_at.tzinfo is None:
            raise DomainRuleViolationError(
                "invalid_deadline", "New deadline must be timezone-aware."
            )
        ts = now or datetime.now(timezone.utc)
        due_utc = new_due_at.astimezone(timezone.utc)
        before_iso = (due_utc - timedelta(hours=24)).isoformat()
        after_iso = (due_utc + timedelta(hours=24)).isoformat()
        ts_iso = ts.isoformat()

        with self._db.transaction() as conn:
            a_row = conn.execute(
                "SELECT assignment_id, teacher_id, status FROM assignments WHERE assignment_id = ?",
                (assignment_id,),
            ).fetchone()
            if a_row is None:
                raise RecordNotFoundError(f"Assignment '{assignment_id}' not found.")
            if a_row["teacher_id"] != teacher_id:
                raise DomainRuleViolationError(
                    "assignment_owner_mismatch",
                    "Only the owning teacher may update this assignment's deadline.",
                )

            conn.execute(
                "UPDATE assignments SET due_at = ? WHERE assignment_id = ?",
                (due_utc.isoformat(), assignment_id),
            )
            c1 = conn.execute(
                """
                UPDATE assignment_reminders
                SET scheduled_for = ?, status = 'pending', updated_at = ?
                WHERE assignment_id = ?
                  AND reminder_type = 'before_deadline'
                  AND status IN ('pending', 'failed')
                  AND is_permanent_failure = ?
                """,
                (before_iso, ts_iso, assignment_id, conn.bool_param(False)),
            )
            c2 = conn.execute(
                """
                UPDATE assignment_reminders
                SET scheduled_for = ?, status = 'pending', updated_at = ?
                WHERE assignment_id = ?
                  AND reminder_type = 'after_deadline'
                  AND status IN ('pending', 'failed')
                  AND is_permanent_failure = ?
                """,
                (after_iso, ts_iso, assignment_id, conn.bool_param(False)),
            )
            rescheduled_count = int(c1.rowcount or 0) + int(c2.rowcount or 0)

        return {
            "assignment_id": assignment_id,
            "due_at": due_utc.isoformat(),
            "rescheduled_reminders": rescheduled_count,
        }

    def cancel_pending_for_submission(
        self,
        assignment_id: str,
        student_actor_id: str,
        *,
        now: datetime | None = None,
    ) -> int:
        """Immediately cancel any pending or retryable reminders when a student submits."""
        ts_iso = (now or datetime.now(timezone.utc)).isoformat()
        with self._db.transaction() as conn:
            cur = conn.execute(
                """
                UPDATE assignment_reminders
                SET status = 'cancelled',
                    failure_reason = 'Cancelled: student submitted assignment.',
                    updated_at = ?
                WHERE assignment_id = ?
                  AND student_actor_id = ?
                  AND status IN ('pending', 'failed')
                """,
                (ts_iso, assignment_id, student_actor_id),
            )
            return int(cur.rowcount or 0)

    def cancel_for_assignment(
        self,
        assignment_id: str,
        *,
        reason: str = "Assignment closed or cancelled.",
        now: datetime | None = None,
    ) -> int:
        """Cancel pending reminders when an assignment is closed, archived, or cancelled."""
        ts_iso = (now or datetime.now(timezone.utc)).isoformat()
        with self._db.transaction() as conn:
            cur = conn.execute(
                """
                UPDATE assignment_reminders
                SET status = 'cancelled', failure_reason = ?, updated_at = ?
                WHERE assignment_id = ? AND status IN ('pending', 'failed')
                """,
                (reason, ts_iso, assignment_id),
            )
            return int(cur.rowcount or 0)

    def excuse_student_assignment(
        self,
        assignment_id: str,
        student_profile_id: str,
        *,
        teacher_id: str,
        excused: bool = True,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Mark a student's assignment reminders excused so no reminders are sent."""
        ts_iso = (now or datetime.now(timezone.utc)).isoformat()
        with self._db.transaction() as conn:
            a_row = conn.execute(
                "SELECT teacher_id FROM assignments WHERE assignment_id = ?",
                (assignment_id,),
            ).fetchone()
            if a_row is None:
                raise RecordNotFoundError(f"Assignment '{assignment_id}' not found.")
            if a_row["teacher_id"] != teacher_id:
                raise DomainRuleViolationError(
                    "assignment_owner_mismatch",
                    "Only the owning teacher may excuse students for this assignment.",
                )
            if excused:
                conn.execute(
                    """
                    UPDATE assignment_reminders
                    SET is_excused = ?,
                        status = CASE WHEN status IN ('pending', 'failed') THEN 'skipped' ELSE status END,
                        failure_reason = CASE WHEN status IN ('pending', 'failed') THEN 'Assignment excused for student.' ELSE failure_reason END,
                        updated_at = ?
                    WHERE assignment_id = ? AND student_profile_id = ?
                    """,
                    (conn.bool_param(True), ts_iso, assignment_id, student_profile_id),
                )
            else:
                conn.execute(
                    """
                    UPDATE assignment_reminders
                    SET is_excused = ?, updated_at = ?
                    WHERE assignment_id = ? AND student_profile_id = ?
                    """,
                    (conn.bool_param(False), ts_iso, assignment_id, student_profile_id),
                )
        return {
            "assignment_id": assignment_id,
            "student_profile_id": student_profile_id,
            "is_excused": excused,
        }

    def process_due_reminders(
        self,
        *,
        email_service: EmailDeliveryProvider,
        now: datetime | None = None,
        max_retries: int = MAX_REMINDER_RETRIES,
    ) -> dict[str, int]:
        """Process all due reminders with atomic claim + live eligibility recheck."""
        ts = now or datetime.now(timezone.utc)
        ts_iso = ts.isoformat()

        with self._db.read_connection() as conn:
            candidates = conn.execute(
                """
                SELECT reminder_id
                FROM assignment_reminders
                WHERE scheduled_for <= ?
                  AND (
                      status = 'pending'
                      OR (status = 'failed' AND is_permanent_failure = ? AND retry_count < ?)
                  )
                ORDER BY scheduled_for ASC
                """,
                (ts_iso, conn.bool_param(False), max_retries),
            ).fetchall()

        counts = {"processed": 0, "sent": 0, "skipped": 0, "cancelled": 0, "failed": 0}

        for cand in candidates:
            rem_id = cand["reminder_id"]
            # Atomically claim the row -> prevents duplicate sends across concurrent runs
            with self._db.transaction() as conn:
                cur = conn.execute(
                    """
                    UPDATE assignment_reminders
                    SET status = 'processing', updated_at = ?
                    WHERE reminder_id = ?
                      AND (
                          status = 'pending'
                          OR (status = 'failed' AND is_permanent_failure = ? AND retry_count < ?)
                      )
                    """,
                    (ts_iso, rem_id, conn.bool_param(False), max_retries),
                )
                if not cur.rowcount:
                    continue

                rem = conn.execute(
                    "SELECT * FROM assignment_reminders WHERE reminder_id = ?",
                    (rem_id,),
                ).fetchone()

            counts["processed"] += 1

            # Recheck live eligibility right before sending
            with self._db.read_connection() as conn:
                a_row = conn.execute(
                    """
                    SELECT a.assignment_id, a.title, a.subject, a.teacher_id, a.classroom_id,
                           a.due_at, a.status, c.name AS classroom_name, c.teacher_name
                    FROM assignments a
                    LEFT JOIN classrooms c ON c.classroom_id = a.classroom_id
                    WHERE a.assignment_id = ?
                    """,
                    (rem["assignment_id"],),
                ).fetchone()

                if a_row is None or a_row["status"] != AssignmentStatus.OPEN.value or not a_row["due_at"]:
                    self._finalize(rem_id, status="cancelled", reason="Assignment is no longer active.", now_iso=ts_iso)
                    counts["cancelled"] += 1
                    continue

                if parse_db_bool(rem["is_excused"]):
                    self._finalize(rem_id, status="skipped", reason="Assignment is excused for this student.", now_iso=ts_iso)
                    counts["skipped"] += 1
                    continue

                # Check student submission right now
                sub_row = conn.execute(
                    "SELECT submission_id FROM submissions WHERE assignment_id = ? AND student_id = ? LIMIT 1",
                    (rem["assignment_id"], rem["student_actor_id"]),
                ).fetchone()
                if sub_row is not None:
                    self._finalize(rem_id, status="cancelled", reason="Student already submitted assignment.", now_iso=ts_iso)
                    counts["cancelled"] += 1
                    continue

                # Check active enrollment
                if a_row["classroom_id"]:
                    mem_row = conn.execute(
                        """
                        SELECT status FROM classroom_memberships
                        WHERE classroom_id = ? AND student_profile_id = ? AND status = 'active'
                        """,
                        (a_row["classroom_id"], rem["student_profile_id"]),
                    ).fetchone()
                    if mem_row is None:
                        self._finalize(rem_id, status="cancelled", reason="Student is no longer enrolled in classroom.", now_iso=ts_iso)
                        counts["cancelled"] += 1
                        continue

                prof_row = conn.execute(
                    "SELECT COALESCE(full_name, display_name) AS student_name FROM student_profiles WHERE profile_id = ?",
                    (rem["student_profile_id"],),
                ).fetchone()
                student_name = str(prof_row["student_name"]) if prof_row else rem["student_actor_id"]

                # Fetch guardian link (prefer verified)
                g_row = conn.execute(
                    """
                    SELECT link_id, guardian_name, guardian_email, is_verified, notify_email, notify_deadline_reminders
                    FROM student_guardian_links
                    WHERE student_profile_id = ?
                    ORDER BY is_verified DESC, created_at DESC LIMIT 1
                    """,
                    (rem["student_profile_id"],),
                ).fetchone()

            if g_row is None or not (g_row["guardian_email"] or "").strip():
                self._finalize(rem_id, status="skipped", reason="Guardian email address is missing.", now_iso=ts_iso)
                counts["skipped"] += 1
                continue

            masked = mask_email(g_row["guardian_email"])
            if not parse_db_bool(g_row["is_verified"]):
                self._finalize(
                    rem_id,
                    status="skipped",
                    reason="Guardian email address is not verified.",
                    masked_recipient=masked,
                    now_iso=ts_iso,
                )
                counts["skipped"] += 1
                continue

            if not parse_db_bool(g_row["notify_email"]) or not parse_db_bool(g_row["notify_deadline_reminders"]):
                self._finalize(
                    rem_id,
                    status="skipped",
                    reason="Guardian opted out of deadline reminder emails.",
                    masked_recipient=masked,
                    now_iso=ts_iso,
                )
                counts["skipped"] += 1
                continue

            deadline_dt = parse_db_datetime(a_row["due_at"])
            deadline_str = _format_nepal_deadline(deadline_dt)
            teacher_name = str(a_row["teacher_name"] or a_row["teacher_id"])
            subject_name = str(a_row["subject"] or "Mathematics")

            try:
                delivery = email_service.send_assignment_reminder_email(
                    to_email=str(g_row["guardian_email"]),
                    guardian_name=str(g_row["guardian_name"]),
                    student_name=student_name,
                    assignment_title=str(a_row["title"]),
                    subject_name=subject_name,
                    teacher_name=teacher_name,
                    deadline_display=deadline_str,
                    reminder_type=rem["reminder_type"],
                )
            except Exception:
                logger.error("Unexpected error sending missing-assignment reminder email.")
                self._finalize(
                    rem_id,
                    status="failed",
                    reason="Unexpected error contacting email provider.",
                    masked_recipient=masked,
                    is_permanent=False,
                    increment_retry=True,
                    now_iso=ts_iso,
                )
                counts["failed"] += 1
                continue

            if delivery.delivered:
                self._finalize(
                    rem_id,
                    status="sent",
                    provider_name=delivery.provider,
                    masked_recipient=masked,
                    sent_at_iso=ts_iso,
                    now_iso=ts_iso,
                )
                counts["sent"] += 1
            else:
                self._finalize(
                    rem_id,
                    status="failed",
                    provider_name=delivery.provider,
                    reason=delivery.message,
                    masked_recipient=masked,
                    is_permanent=delivery.is_permanent_error,
                    increment_retry=True,
                    now_iso=ts_iso,
                )
                counts["failed"] += 1

        return counts

    def _finalize(
        self,
        reminder_id: str,
        *,
        status: str,
        now_iso: str,
        provider_name: str | None = None,
        reason: str | None = None,
        masked_recipient: str | None = None,
        is_permanent: bool = False,
        increment_retry: bool = False,
        sent_at_iso: str | None = None,
    ) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                """
                UPDATE assignment_reminders
                SET status = ?,
                    provider_name = COALESCE(?, provider_name),
                    failure_reason = ?,
                    recipient_masked = COALESCE(?, recipient_masked),
                    is_permanent_failure = ?,
                    retry_count = retry_count + ?,
                    sent_at = COALESCE(?, sent_at),
                    updated_at = ?
                WHERE reminder_id = ?
                """,
                (
                    status,
                    provider_name,
                    reason,
                    masked_recipient,
                    conn.bool_param(is_permanent),
                    1 if increment_retry else 0,
                    sent_at_iso,
                    now_iso,
                    reminder_id,
                ),
            )

    def list_reminder_history(
        self,
        *,
        actor_id: str,
        is_admin: bool = False,
        assignment_id: str | None = None,
    ) -> dict[str, Any]:
        """Return teacher- or administrator-scoped reminder history with masked guardian emails."""
        params: list[Any] = []
        where: list[str] = []
        if not is_admin:
            where.append("a.teacher_id = ?")
            params.append(actor_id)
        if assignment_id:
            where.append("r.assignment_id = ?")
            params.append(assignment_id)
        where_sql = f"WHERE {' AND '.join(where)}" if where else ""

        with self._db.read_connection() as conn:
            rows = conn.execute(
                f"""
                SELECT
                    r.reminder_id,
                    r.assignment_id,
                    a.title AS assignment_title,
                    r.student_profile_id,
                    COALESCE(p.full_name, p.display_name) AS student_name,
                    r.recipient_masked,
                    r.reminder_type,
                    r.scheduled_for,
                    r.sent_at,
                    r.status,
                    r.provider_name,
                    r.failure_reason,
                    r.retry_count,
                    r.is_excused
                FROM assignment_reminders r
                JOIN assignments a ON a.assignment_id = r.assignment_id
                JOIN student_profiles p ON p.profile_id = r.student_profile_id
                {where_sql}
                ORDER BY r.scheduled_for DESC, r.updated_at DESC
                LIMIT 200
                """,
                tuple(params),
            ).fetchall()

        items = [
            {
                "reminder_id": r["reminder_id"],
                "assignment_id": r["assignment_id"],
                "assignment_title": r["assignment_title"],
                "student_profile_id": r["student_profile_id"],
                "student_name": r["student_name"],
                "masked_guardian_email": r["recipient_masked"],
                "reminder_type": r["reminder_type"],
                "scheduled_for": r["scheduled_for"],
                "sent_at": r["sent_at"],
                "status": r["status"],
                "provider_name": r["provider_name"],
                "failure_reason": r["failure_reason"],
                "retry_count": int(r["retry_count"]),
                "is_excused": parse_db_bool(r["is_excused"]),
            }
            for r in rows
        ]
        return {"items": items, "total": len(items)}
