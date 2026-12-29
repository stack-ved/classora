"""Guardian Assignment Notification service (Email via Resend + WhatsApp Cloud API).

Reliability & Privacy Guarantees:
- Strictly one logical notification per (assignment_id, guardian_link_id, channel, notification_type, event_key).
- Never notifies for draft/closed/archived assignments or unenrolled students.
- Never treats email verification as WhatsApp verification (independent flags).
- Respects guardian opt-out preferences (`notify_email`, `notify_whatsapp`, event toggles).
- Notification failures NEVER roll back or fail assignment publication.
- Retries only non-permanent failed notifications (`retry_count < 3`) without duplicating sent ones.
- Never exposes raw guardian emails or phone numbers in teacher summary responses.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import logging
import secrets
from typing import Any
from uuid import uuid4

from app.domain.models import Assignment, AssignmentStatus, DomainRuleViolationError
from app.integrations.email_delivery import EmailDeliveryProvider
from app.integrations.whatsapp_delivery import (
    WhatsAppDeliveryProvider,
    mask_phone,
    normalize_e164_phone,
)
from app.persistence.daily_desk_repository import NEPAL_TZ
from app.persistence.database import (
    DatabaseManager,
    RecordNotFoundError,
    parse_db_bool,
    parse_db_datetime,
)
from app.persistence.guardian_verification_repository import mask_email
from app.persistence.portfolio_repository import _write_audit_log

logger = logging.getLogger("classora.guardian_notifications")

MAX_NOTIFICATION_RETRIES = 3


def _format_nepal_dt(dt: datetime | None) -> str:
    if dt is None:
        return "No deadline set"
    local = dt.astimezone(NEPAL_TZ)
    return local.strftime("%Y-%m-%d %H:%M NPT")


def _hash_code(code: str) -> str:
    return hashlib.sha256(code.strip().encode("utf-8")).hexdigest()


class GuardianNotificationService:
    """Coordinate idempotent guardian assignment notifications across Email and WhatsApp."""

    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    def dispatch_for_assignment(
        self,
        assignment: Assignment,
        *,
        email_service: EmailDeliveryProvider,
        whatsapp_service: WhatsAppDeliveryProvider,
        frontend_base_url: str,
        notification_type: str = "assignment_published",
        event_key: str = "published",
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Send eligible guardian notifications for a published assignment.

        Safe by design: provider errors are captured in `guardian_notifications` and
        never raise to abort assignment publication.
        """
        if assignment.status != AssignmentStatus.OPEN or assignment.classroom_id is None:
            return {"dispatched": 0, "skipped": 0, "failed": 0, "not_configured": 0}

        ts = now or datetime.now(timezone.utc)
        is_deadline_update = notification_type == "assignment_deadline_changed"
        assigned_date_str = _format_nepal_dt(assignment.published_at or assignment.created_at)
        deadline_str = _format_nepal_dt(assignment.due_at)
        assignment_url = f"{frontend_base_url.rstrip('/')}/student/assignments/{assignment.assignment_id}/submit"

        with self._db.read_connection() as conn:
            cls_row = conn.execute(
                "SELECT name, subject, teacher_name FROM classrooms WHERE classroom_id = ?",
                (assignment.classroom_id,),
            ).fetchone()
            if cls_row is None:
                return {"dispatched": 0, "skipped": 0, "failed": 0, "not_configured": 0}
            classroom_name = str(cls_row["name"])
            teacher_name = str(cls_row["teacher_name"] or assignment.teacher_id)
            subject_name = assignment.subject or str(cls_row["subject"] or "Mathematics")

            rows = conn.execute(
                """
                SELECT
                    p.profile_id AS student_profile_id,
                    COALESCE(p.full_name, p.display_name) AS student_name,
                    g.link_id AS guardian_link_id,
                    g.guardian_name,
                    g.guardian_email,
                    g.is_verified AS is_email_verified,
                    g.whatsapp_phone_e164,
                    g.is_whatsapp_verified,
                    g.whatsapp_consent_granted,
                    g.notify_email,
                    g.notify_whatsapp,
                    g.notify_assignment_published,
                    g.notify_deadline_reminders,
                    g.notify_deadline_changes
                FROM classroom_memberships m
                JOIN student_profiles p ON p.profile_id = m.student_profile_id
                JOIN student_guardian_links g ON g.student_profile_id = p.profile_id
                WHERE m.classroom_id = ? AND m.status = 'active'
                """,
                (assignment.classroom_id,),
            ).fetchall()

        counts = {"dispatched": 0, "skipped": 0, "failed": 0, "not_configured": 0}

        for r in rows:
            if is_deadline_update:
                event_enabled = parse_db_bool(r["notify_deadline_changes"])
            elif notification_type in ("assignment_deadline_reminder", "assignment_overdue"):
                event_enabled = parse_db_bool(r["notify_deadline_reminders"])
            else:
                event_enabled = parse_db_bool(r["notify_assignment_published"])

            # ---- Channel 1: Email (via existing Resend/SMTP provider) ----
            email_masked = mask_email(r["guardian_email"]) or "hidden@email"
            email_notif_id = self._claim_notification_slot(
                assignment_id=assignment.assignment_id,
                student_profile_id=r["student_profile_id"],
                guardian_link_id=r["guardian_link_id"],
                channel="email",
                recipient_ref=email_masked,
                notification_type=notification_type,
                event_key=event_key,
                now=ts,
            )
            if email_notif_id is not None:
                if not event_enabled or not parse_db_bool(r["notify_email"]):
                    self._finalize_notification(
                        email_notif_id,
                        status="SKIPPED",
                        failure_reason="Guardian opted out of email notifications.",
                        now=ts,
                    )
                    counts["skipped"] += 1
                elif not parse_db_bool(r["is_email_verified"]):
                    self._finalize_notification(
                        email_notif_id,
                        status="SKIPPED",
                        failure_reason="Guardian email address is not verified.",
                        now=ts,
                    )
                    counts["skipped"] += 1
                else:
                    try:
                        res = email_service.send_assignment_published_email(
                            to_email=r["guardian_email"],
                            guardian_name=r["guardian_name"],
                            student_name=r["student_name"],
                            assignment_title=assignment.title,
                            subject_name=subject_name,
                            classroom_name=classroom_name,
                            description=assignment.description,
                            assigned_date=assigned_date_str,
                            deadline_display=deadline_str,
                            teacher_name=teacher_name,
                            assignment_url=assignment_url,
                            is_deadline_update=is_deadline_update,
                        )
                    except Exception:
                        logger.error("Unexpected error sending guardian assignment email.")
                        self._finalize_notification(
                            email_notif_id,
                            status="FAILED",
                            provider_name="email",
                            failure_reason="Unexpected provider error during email send.",
                            is_permanent_failure=False,
                            now=ts,
                        )
                        counts["failed"] += 1
                    else:
                        if res.provider == "not_configured":
                            self._finalize_notification(
                                email_notif_id,
                                status="NOT_CONFIGURED",
                                provider_name=res.provider,
                                failure_reason=res.message,
                                now=ts,
                            )
                            counts["not_configured"] += 1
                        elif res.delivered:
                            self._finalize_notification(
                                email_notif_id,
                                status="ACCEPTED",
                                provider_name=res.provider,
                                provider_message_id=res.provider_message_id,
                                sent_at=ts,
                                now=ts,
                            )
                            counts["dispatched"] += 1
                        else:
                            self._finalize_notification(
                                email_notif_id,
                                status="FAILED",
                                provider_name=res.provider,
                                failure_reason=res.message,
                                is_permanent_failure=res.is_permanent_error,
                                now=ts,
                            )
                            counts["failed"] += 1

            # ---- Channel 2: WhatsApp (via Official WhatsApp Cloud API) ----
            wa_phone = r["whatsapp_phone_e164"]
            wa_masked = mask_phone(wa_phone) or "unverified_whatsapp"
            wa_notif_id = self._claim_notification_slot(
                assignment_id=assignment.assignment_id,
                student_profile_id=r["student_profile_id"],
                guardian_link_id=r["guardian_link_id"],
                channel="whatsapp",
                recipient_ref=wa_masked,
                notification_type=notification_type,
                event_key=event_key,
                now=ts,
            )
            if wa_notif_id is not None:
                if not parse_db_bool(r["whatsapp_consent_granted"]):
                    self._finalize_notification(
                        wa_notif_id,
                        status="SKIPPED",
                        failure_reason="Guardian has not granted WhatsApp notification consent.",
                        now=ts,
                    )
                    counts["skipped"] += 1
                elif not event_enabled or not parse_db_bool(r["notify_whatsapp"]):
                    self._finalize_notification(
                        wa_notif_id,
                        status="SKIPPED",
                        failure_reason="Guardian opted out of WhatsApp notifications.",
                        now=ts,
                    )
                    counts["skipped"] += 1
                elif not parse_db_bool(r["is_whatsapp_verified"]) or not wa_phone:
                    self._finalize_notification(
                        wa_notif_id,
                        status="SKIPPED",
                        failure_reason="Guardian WhatsApp number is not verified.",
                        now=ts,
                    )
                    counts["skipped"] += 1
                else:
                    try:
                        wres = whatsapp_service.send_assignment_notification(
                            to_phone_e164=wa_phone,
                            guardian_name=r["guardian_name"],
                            student_name=r["student_name"],
                            subject_name=subject_name,
                            assignment_title=assignment.title,
                            classroom_name=classroom_name,
                            deadline_display=deadline_str,
                            assignment_url=assignment_url,
                            is_deadline_update=is_deadline_update,
                        )
                    except Exception:
                        logger.error("Unexpected error sending guardian WhatsApp notification.")
                        self._finalize_notification(
                            wa_notif_id,
                            status="FAILED",
                            provider_name="whatsapp_cloud_api",
                            failure_reason="Unexpected provider error during WhatsApp send.",
                            is_permanent_failure=False,
                            now=ts,
                        )
                        counts["failed"] += 1
                    else:
                        if wres.status == "NOT_CONFIGURED":
                            self._finalize_notification(
                                wa_notif_id,
                                status="NOT_CONFIGURED",
                                provider_name=wres.provider,
                                failure_reason=wres.message,
                                now=ts,
                            )
                            counts["not_configured"] += 1
                        elif wres.status == "ACCEPTED":
                            self._finalize_notification(
                                wa_notif_id,
                                status="ACCEPTED",
                                provider_name=wres.provider,
                                provider_message_id=wres.provider_message_id,
                                sent_at=ts,
                                now=ts,
                            )
                            counts["dispatched"] += 1
                        else:
                            self._finalize_notification(
                                wa_notif_id,
                                status="FAILED",
                                provider_name=wres.provider,
                                failure_reason=wres.message,
                                is_permanent_failure=wres.is_permanent_error,
                                now=ts,
                            )
                            counts["failed"] += 1

        return counts

    def _claim_notification_slot(
        self,
        *,
        assignment_id: str,
        student_profile_id: str,
        guardian_link_id: str,
        channel: str,
        recipient_ref: str,
        notification_type: str,
        event_key: str,
        now: datetime,
    ) -> str | None:
        """Atomically insert a PROCESSING row with UNIQUE idempotency protection.

        Returns the new `notification_id` if claimed, or `None` if this logical
        notification already exists (preventing duplicate sends!).
        """
        nid = f"gn_{uuid4().hex[:12]}"
        with self._db.transaction() as conn:
            cursor = conn.execute(
                """
                INSERT INTO guardian_notifications (
                    notification_id, assignment_id, student_profile_id,
                    guardian_link_id, channel, recipient_ref,
                    notification_type, event_key, status,
                    failure_reason, is_permanent_failure, retry_count,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'PROCESSING', '', ?, 0, ?, ?)
                ON CONFLICT (assignment_id, guardian_link_id, channel, notification_type, event_key)
                DO NOTHING
                """,
                (
                    nid,
                    assignment_id,
                    student_profile_id,
                    guardian_link_id,
                    channel,
                    recipient_ref,
                    notification_type,
                    event_key,
                    conn.bool_param(False),
                    now.isoformat(),
                    now.isoformat(),
                ),
            )
            if cursor.rowcount == 0:
                return None
        return nid

    def _finalize_notification(
        self,
        notification_id: str,
        *,
        status: str,
        provider_name: str | None = None,
        provider_message_id: str | None = None,
        failure_reason: str = "",
        is_permanent_failure: bool = False,
        sent_at: datetime | None = None,
        increment_retry: bool = False,
        now: datetime,
    ) -> None:
        with self._db.transaction() as conn:
            retry_sql = "retry_count = retry_count + 1," if increment_retry else ""
            conn.execute(
                f"""
                UPDATE guardian_notifications
                SET status = ?,
                    provider_name = COALESCE(?, provider_name),
                    provider_message_id = COALESCE(?, provider_message_id),
                    failure_reason = ?,
                    is_permanent_failure = ?,
                    {retry_sql}
                    sent_at = COALESCE(?, sent_at),
                    updated_at = ?
                WHERE notification_id = ?
                """,
                (
                    status,
                    provider_name,
                    provider_message_id,
                    failure_reason[:500],
                    conn.bool_param(is_permanent_failure),
                    sent_at.isoformat() if sent_at else None,
                    now.isoformat(),
                    notification_id,
                ),
            )

    def get_assignment_notification_summary(
        self,
        assignment_id: str,
        *,
        teacher_id: str,
    ) -> dict[str, Any]:
        """Return teacher-safe aggregate & per-channel notification status (no raw PII)."""
        with self._db.read_connection() as conn:
            a_row = conn.execute(
                "SELECT assignment_id, teacher_id, title FROM assignments WHERE assignment_id = ?",
                (assignment_id,),
            ).fetchone()
            if a_row is None:
                raise RecordNotFoundError(f"Assignment '{assignment_id}' not found.")
            if a_row["teacher_id"] != teacher_id:
                raise DomainRuleViolationError(
                    "classroom_owner_mismatch",
                    "Not authorized to view notification status for another teacher's assignment.",
                )

            rows = conn.execute(
                """
                SELECT notification_id, channel, notification_type, status,
                       provider_name, provider_message_id, failure_reason,
                       is_permanent_failure, retry_count, created_at, sent_at, delivered_at
                FROM guardian_notifications
                WHERE assignment_id = ?
                ORDER BY created_at DESC
                """,
                (assignment_id,),
            ).fetchall()

        channels: dict[str, dict[str, int]] = {
            "email": {
                "total": 0,
                "sent": 0,
                "delivered": 0,
                "pending": 0,
                "failed": 0,
                "retryable_failed": 0,
                "not_configured": 0,
                "skipped": 0,
            },
            "whatsapp": {
                "total": 0,
                "sent": 0,
                "delivered": 0,
                "pending": 0,
                "failed": 0,
                "retryable_failed": 0,
                "not_configured": 0,
                "skipped": 0,
            },
        }
        totals = {
            "total": 0,
            "sent": 0,
            "delivered": 0,
            "pending": 0,
            "failed": 0,
            "retryable_failed": 0,
            "not_configured": 0,
            "skipped": 0,
        }

        items: list[dict[str, Any]] = []
        for r in rows:
            ch = r["channel"]
            st = r["status"]
            bucket = channels[ch]
            bucket["total"] += 1
            totals["total"] += 1
            if st == "DELIVERED":
                bucket["delivered"] += 1
                bucket["sent"] += 1
                totals["delivered"] += 1
                totals["sent"] += 1
            elif st == "ACCEPTED":
                bucket["sent"] += 1
                totals["sent"] += 1
            elif st in ("PENDING", "PROCESSING"):
                bucket["pending"] += 1
                totals["pending"] += 1
            elif st == "FAILED":
                bucket["failed"] += 1
                totals["failed"] += 1
                if not parse_db_bool(r["is_permanent_failure"]) and int(r["retry_count"]) < MAX_NOTIFICATION_RETRIES:
                    bucket["retryable_failed"] += 1
                    totals["retryable_failed"] += 1
            elif st == "NOT_CONFIGURED":
                bucket["not_configured"] += 1
                totals["not_configured"] += 1
            elif st == "SKIPPED":
                bucket["skipped"] += 1
                totals["skipped"] += 1

            items.append(
                {
                    "notification_id": r["notification_id"],
                    "channel": ch,
                    "notification_type": r["notification_type"],
                    "status": st,
                    "provider_name": r["provider_name"],
                    "provider_message_id": r["provider_message_id"],
                    "failure_reason": r["failure_reason"],
                    "retry_count": int(r["retry_count"]),
                    "can_retry": (
                        st == "FAILED"
                        and not parse_db_bool(r["is_permanent_failure"])
                        and int(r["retry_count"]) < MAX_NOTIFICATION_RETRIES
                    ),
                }
            )

        return {
            "assignment_id": assignment_id,
            "assignment_title": a_row["title"],
            "totals": totals,
            "channels": channels,
            "items": items,
        }

    def retry_failed_notifications(
        self,
        assignment: Assignment,
        *,
        teacher_id: str,
        email_service: EmailDeliveryProvider,
        whatsapp_service: WhatsAppDeliveryProvider,
        frontend_base_url: str,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Retry ONLY eligible non-permanent FAILED notifications without duplicating sent ones."""
        if assignment.teacher_id != teacher_id:
            raise DomainRuleViolationError(
                "classroom_owner_mismatch",
                "Only the owning teacher may retry notifications for this assignment.",
            )
        ts = now or datetime.now(timezone.utc)
        assigned_date_str = _format_nepal_dt(assignment.published_at or assignment.created_at)
        deadline_str = _format_nepal_dt(assignment.due_at)
        assignment_url = f"{frontend_base_url.rstrip('/')}/student/assignments/{assignment.assignment_id}/submit"

        with self._db.read_connection() as conn:
            cls_row = conn.execute(
                "SELECT name, subject, teacher_name FROM classrooms WHERE classroom_id = ?",
                (assignment.classroom_id,),
            ).fetchone()
            classroom_name = str(cls_row["name"]) if cls_row else "Classroom"
            teacher_name = str(cls_row["teacher_name"] or assignment.teacher_id) if cls_row else assignment.teacher_id
            subject_name = assignment.subject or (str(cls_row["subject"]) if cls_row else "Mathematics")

            failed_rows = conn.execute(
                """
                SELECT
                    n.notification_id, n.channel, n.notification_type, n.retry_count,
                    COALESCE(p.full_name, p.display_name) AS student_name,
                    g.guardian_name, g.guardian_email, g.whatsapp_phone_e164
                FROM guardian_notifications n
                JOIN student_profiles p ON p.profile_id = n.student_profile_id
                JOIN student_guardian_links g ON g.link_id = n.guardian_link_id
                WHERE n.assignment_id = ?
                  AND n.status = 'FAILED'
                  AND n.is_permanent_failure = ?
                  AND n.retry_count < ?
                """,
                (assignment.assignment_id, conn.bool_param(False), MAX_NOTIFICATION_RETRIES),
            ).fetchall()

        retried = 0
        succeeded = 0
        still_failed = 0

        for r in failed_rows:
            retried += 1
            is_update = r["notification_type"] == "assignment_deadline_changed"
            if r["channel"] == "email":
                res = email_service.send_assignment_published_email(
                    to_email=r["guardian_email"],
                    guardian_name=r["guardian_name"],
                    student_name=r["student_name"],
                    assignment_title=assignment.title,
                    subject_name=subject_name,
                    classroom_name=classroom_name,
                    description=assignment.description,
                    assigned_date=assigned_date_str,
                    deadline_display=deadline_str,
                    teacher_name=teacher_name,
                    assignment_url=assignment_url,
                    is_deadline_update=is_update,
                )
                if res.delivered:
                    self._finalize_notification(
                        r["notification_id"],
                        status="ACCEPTED",
                        provider_name=res.provider,
                        provider_message_id=res.provider_message_id,
                        sent_at=ts,
                        increment_retry=True,
                        now=ts,
                    )
                    succeeded += 1
                else:
                    self._finalize_notification(
                        r["notification_id"],
                        status="FAILED",
                        provider_name=res.provider,
                        failure_reason=res.message,
                        is_permanent_failure=res.is_permanent_error,
                        increment_retry=True,
                        now=ts,
                    )
                    still_failed += 1
            else:
                wres = whatsapp_service.send_assignment_notification(
                    to_phone_e164=r["whatsapp_phone_e164"],
                    guardian_name=r["guardian_name"],
                    student_name=r["student_name"],
                    subject_name=subject_name,
                    assignment_title=assignment.title,
                    classroom_name=classroom_name,
                    deadline_display=deadline_str,
                    assignment_url=assignment_url,
                    is_deadline_update=is_update,
                )
                if wres.status == "ACCEPTED":
                    self._finalize_notification(
                        r["notification_id"],
                        status="ACCEPTED",
                        provider_name=wres.provider,
                        provider_message_id=wres.provider_message_id,
                        sent_at=ts,
                        increment_retry=True,
                        now=ts,
                    )
                    succeeded += 1
                else:
                    self._finalize_notification(
                        r["notification_id"],
                        status="FAILED",
                        provider_name=wres.provider,
                        failure_reason=wres.message,
                        is_permanent_failure=wres.is_permanent_error,
                        increment_retry=True,
                        now=ts,
                    )
                    still_failed += 1

        with self._db.transaction() as conn:
            _write_audit_log(
                conn,
                entity_type="guardian_notifications",
                entity_id=assignment.assignment_id,
                student_profile_id=None,
                actor_id=teacher_id,
                action="guardian_notifications_retried",
                new_value={"retried": retried, "succeeded": succeeded, "still_failed": still_failed},
                now=ts,
            )

        return {"retried": retried, "succeeded": succeeded, "still_failed": still_failed}

    # ------------------------------------------------------------------
    # Guardian WhatsApp Verification & Notification Preferences
    # ------------------------------------------------------------------

    def request_whatsapp_verification(
        self,
        *,
        guardian_link_id: str,
        raw_phone: str,
        actor_id: str,
        now: datetime | None = None,
    ) -> tuple[dict[str, Any], str]:
        """Stage a new E.164 WhatsApp number without overwriting an existing verified number."""
        normalized = normalize_e164_phone(raw_phone)
        ts = now or datetime.now(timezone.utc)
        code = f"{secrets.randbelow(900000) + 100000}"
        code_hash = _hash_code(code)
        expires_at = ts + timedelta(hours=24)

        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM student_guardian_links WHERE link_id = ?",
                (guardian_link_id,),
            ).fetchone()
            if row is None:
                raise RecordNotFoundError(f"Guardian link '{guardian_link_id}' not found.")

            conn.execute(
                """
                UPDATE student_guardian_links
                SET pending_whatsapp_phone_e164 = ?,
                    whatsapp_verification_code_hash = ?,
                    whatsapp_verification_expires_at = ?
                WHERE link_id = ?
                """,
                (normalized, code_hash, expires_at.isoformat(), guardian_link_id),
            )
            _write_audit_log(
                conn,
                entity_type="guardian_whatsapp",
                entity_id=guardian_link_id,
                student_profile_id=row["student_profile_id"],
                actor_id=actor_id,
                action="whatsapp_verification_requested",
                new_value={"masked_phone": mask_phone(normalized)},
                now=ts,
            )
        return (
            {
                "link_id": guardian_link_id,
                "pending_masked_phone": mask_phone(normalized),
                "expires_at": expires_at.isoformat(),
                "is_whatsapp_verified": parse_db_bool(row["is_whatsapp_verified"]),
            },
            code,
        )

    def confirm_whatsapp_verification(
        self,
        *,
        guardian_link_id: str,
        code: str,
        actor_id: str,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        ts = now or datetime.now(timezone.utc)
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM student_guardian_links WHERE link_id = ?",
                (guardian_link_id,),
            ).fetchone()
            if row is None:
                raise RecordNotFoundError(f"Guardian link '{guardian_link_id}' not found.")
            if not row["pending_whatsapp_phone_e164"] or not row["whatsapp_verification_code_hash"]:
                raise DomainRuleViolationError(
                    "whatsapp_verification_not_pending",
                    "No pending WhatsApp verification found for this guardian.",
                )
            if parse_db_datetime(row["whatsapp_verification_expires_at"]) < ts:
                raise DomainRuleViolationError(
                    "whatsapp_verification_expired",
                    "WhatsApp verification code has expired.",
                )
            if not secrets.compare_digest(_hash_code(code), row["whatsapp_verification_code_hash"]):
                raise DomainRuleViolationError(
                    "whatsapp_verification_invalid",
                    "Invalid WhatsApp verification code.",
                )

            verified_phone = row["pending_whatsapp_phone_e164"]
            conn.execute(
                """
                UPDATE student_guardian_links
                SET whatsapp_phone_e164 = ?,
                    is_whatsapp_verified = ?,
                    pending_whatsapp_phone_e164 = NULL,
                    whatsapp_verification_code_hash = NULL,
                    whatsapp_verification_expires_at = NULL
                WHERE link_id = ?
                """,
                (verified_phone, conn.bool_param(True), guardian_link_id),
            )
            _write_audit_log(
                conn,
                entity_type="guardian_whatsapp",
                entity_id=guardian_link_id,
                student_profile_id=row["student_profile_id"],
                actor_id=actor_id,
                action="whatsapp_verified",
                new_value={"masked_phone": mask_phone(verified_phone)},
                now=ts,
            )
        return {
            "link_id": guardian_link_id,
            "masked_phone": mask_phone(verified_phone),
            "is_whatsapp_verified": True,
        }

    def update_notification_preferences(
        self,
        *,
        guardian_link_id: str,
        actor_id: str,
        notify_email: bool | None = None,
        notify_whatsapp: bool | None = None,
        notify_assignment_published: bool | None = None,
        notify_deadline_reminders: bool | None = None,
        notify_deadline_changes: bool | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        ts = now or datetime.now(timezone.utc)
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM student_guardian_links WHERE link_id = ?",
                (guardian_link_id,),
            ).fetchone()
            if row is None:
                raise RecordNotFoundError(f"Guardian link '{guardian_link_id}' not found.")

            new_email = notify_email if notify_email is not None else parse_db_bool(row["notify_email"])
            new_wa = notify_whatsapp if notify_whatsapp is not None else parse_db_bool(row["notify_whatsapp"])
            new_pub = (
                notify_assignment_published
                if notify_assignment_published is not None
                else parse_db_bool(row["notify_assignment_published"])
            )
            new_rem = (
                notify_deadline_reminders
                if notify_deadline_reminders is not None
                else parse_db_bool(row["notify_deadline_reminders"])
            )
            new_chg = (
                notify_deadline_changes
                if notify_deadline_changes is not None
                else parse_db_bool(row["notify_deadline_changes"])
            )

            conn.execute(
                """
                UPDATE student_guardian_links
                SET notify_email = ?,
                    notify_whatsapp = ?,
                    notify_assignment_published = ?,
                    notify_deadline_reminders = ?,
                    notify_deadline_changes = ?
                WHERE link_id = ?
                """,
                (
                    conn.bool_param(new_email),
                    conn.bool_param(new_wa),
                    conn.bool_param(new_pub),
                    conn.bool_param(new_rem),
                    conn.bool_param(new_chg),
                    guardian_link_id,
                ),
            )
            _write_audit_log(
                conn,
                entity_type="guardian_preferences",
                entity_id=guardian_link_id,
                student_profile_id=row["student_profile_id"],
                actor_id=actor_id,
                action="preferences_updated",
                new_value={
                    "notify_email": new_email,
                    "notify_whatsapp": new_wa,
                    "notify_assignment_published": new_pub,
                    "notify_deadline_reminders": new_rem,
                    "notify_deadline_changes": new_chg,
                },
                now=ts,
            )
        return {
            "link_id": guardian_link_id,
            "notify_email": new_email,
            "notify_whatsapp": new_wa,
            "notify_assignment_published": new_pub,
            "notify_deadline_reminders": new_rem,
            "notify_deadline_changes": new_chg,
        }

    def record_webhook_status(
        self,
        *,
        provider_message_id: str,
        delivery_status: str,
        failure_reason: str = "",
        now: datetime | None = None,
    ) -> bool:
        """Update delivery status (`DELIVERED` / `FAILED`) from a verified provider webhook."""
        ts = now or datetime.now(timezone.utc)
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT notification_id FROM guardian_notifications WHERE provider_message_id = ?",
                (provider_message_id,),
            ).fetchone()
            if row is None:
                return False
            conn.execute(
                """
                UPDATE guardian_notifications
                SET status = ?,
                    delivered_at = CASE WHEN ? = 'DELIVERED' THEN ? ELSE delivered_at END,
                    failure_reason = CASE WHEN ? != '' THEN ? ELSE failure_reason END,
                    updated_at = ?
                WHERE notification_id = ?
                """,
                (
                    delivery_status,
                    delivery_status,
                    ts.isoformat(),
                    failure_reason[:500],
                    failure_reason[:500],
                    ts.isoformat(),
                    row["notification_id"],
                ),
            )
        return True
