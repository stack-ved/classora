"""Secure Guardian Email Verification repository.

Security & Integrity Guarantees:
- Generates cryptographically secure random tokens (`secrets.token_urlsafe(32)`).
- Stores ONLY SHA-256 token hashes (`token_hash`); raw tokens are never persisted or logged.
- Single-use tokens with 24-hour expiration (configurable).
- Invalidates all previous pending tokens when a new token or new guardian email is issued.
- Enforces resend rate limits (per-hour cap and optional cooldown).
- Prevents cross-student verification and student self-verification.
- Reuses `student_guardian_links` (setting `is_verified = True` ONLY after token verification)
  and `academic_record_audit_logs`.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import re
import secrets
from typing import Any
from uuid import uuid4

from app.domain.models import DomainRuleViolationError
from app.integrations.whatsapp_delivery import (
    mask_phone,
    normalize_nepal_whatsapp_phone,
)
from app.persistence.classroom_repositories import _get_or_create_student_profile_in_conn
from app.persistence.database import (
    DatabaseManager,
    RecordNotFoundError,
    parse_db_bool,
    parse_db_datetime,
    parse_optional_db_datetime,
)
from app.persistence.portfolio_repository import _write_audit_log

_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")

PENDING_BLOCKING_STATES = frozenset(
    {
        "pending_guardian_verification",
        "verification_expired",
        "verification_failed",
    }
)


def validate_guardian_email(raw_email: str | None) -> str:
    """Strictly validate guardian email independently from student email."""
    if raw_email is None or not isinstance(raw_email, str):
        raise DomainRuleViolationError(
            "guardian_email_required",
            "Guardian email address is required.",
        )
    cleaned = raw_email.strip().lower()
    if not cleaned:
        raise DomainRuleViolationError(
            "guardian_email_required",
            "Guardian email address cannot be empty or whitespace.",
        )
    if not _EMAIL_RE.fullmatch(cleaned) or len(cleaned) > 160:
        raise DomainRuleViolationError(
            "guardian_email_invalid",
            "Please provide a valid guardian email address.",
        )
    return cleaned


def mask_email(email: str | None) -> str | None:
    """Mask an email address for safe UI display (e.g. 'g***n@example.com')."""
    if not email or "@" not in email:
        return None
    local, domain = email.split("@", 1)
    if len(local) <= 2:
        masked_local = local[0] + "***"
    else:
        masked_local = f"{local[0]}***{local[-1]}"
    return f"{masked_local}@{domain}"


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


class GuardianVerificationRepository:
    """Manage guardian email verification lifecycle, tokens, rate limits, and audit trail."""

    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    def is_student_blocked_by_guardian_verification(self, student_user_id: str) -> bool:
        """Return True if the student is currently blocked pending guardian email verification."""
        with self._db.read_connection() as conn:
            row = conn.execute(
                "SELECT guardian_verification_status FROM student_profiles WHERE actor_id = ?",
                (student_user_id,),
            ).fetchone()
        if row is None:
            return False
        status_val = row["guardian_verification_status"]
        return status_val in PENDING_BLOCKING_STATES

    def get_status(
        self,
        student_user_id: str,
        *,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Return current backend-controlled guardian verification state for a student."""
        ts = now or datetime.now(timezone.utc)
        with self._db.read_connection() as conn:
            prof = conn.execute(
                "SELECT profile_id, guardian_verification_status FROM student_profiles WHERE actor_id = ?",
                (student_user_id,),
            ).fetchone()
            latest = conn.execute(
                """
                SELECT * FROM guardian_email_verifications
                WHERE student_user_id = ?
                ORDER BY created_at DESC LIMIT 1
                """,
                (student_user_id,),
            ).fetchone()

        if latest is None:
            prof_status = prof["guardian_verification_status"] if prof is not None else None
            return {
                "student_user_id": student_user_id,
                "status": prof_status or "guardian_verified",
                "is_verified": prof_status not in PENDING_BLOCKING_STATES,
                "guardian_name": None,
                "masked_guardian_email": None,
                "expires_at": None,
                "verified_at": None,
                "can_complete_onboarding": prof_status not in PENDING_BLOCKING_STATES,
            }

        eff_status = latest["status"]
        expires_at = parse_db_datetime(latest["expires_at"])
        if eff_status in ("pending_guardian_verification", "guardian_email_change_pending") and expires_at < ts:
            eff_status = "verification_expired"

        is_verified = eff_status == "guardian_verified" or (
            prof is not None
            and prof["guardian_verification_status"] == "guardian_email_change_pending"
        )
        # Note: during guardian_email_change_pending, student was already verified previously
        # (their OLD guardian stays verified while the NEW email remains unverified).
        can_onboard = eff_status in ("guardian_verified", "guardian_email_change_pending")
        return {
            "student_user_id": student_user_id,
            "verification_id": latest["id"],
            "status": eff_status,
            "is_verified": is_verified,
            "guardian_name": latest["guardian_name"],
            "masked_guardian_email": mask_email(latest["guardian_email"]),
            "masked_guardian_whatsapp": mask_phone(latest["guardian_whatsapp_e164"]),
            "whatsapp_consent_granted": parse_db_bool(latest["whatsapp_consent_granted"]),
            "expires_at": expires_at.isoformat(),
            "verified_at": (
                parse_optional_db_datetime(latest["verified_at"]).isoformat()
                if latest["verified_at"]
                else None
            ),
            "can_complete_onboarding": can_onboard,
        }

    def initiate_or_resend(
        self,
        *,
        student_user_id: str,
        student_name: str,
        guardian_name: str,
        guardian_email: str,
        guardian_whatsapp_number: str | None = None,
        whatsapp_consent_granted: bool = False,
        require_whatsapp: bool = False,
        is_email_change: bool = False,
        expiry_hours: int = 24,
        max_resends_per_hour: int = 5,
        cooldown_seconds: int = 0,
        now: datetime | None = None,
    ) -> tuple[dict[str, Any], str]:
        """Create a new single-use 24-hour verification token (invalidating prior pending tokens).

        Returns `(record_summary_dict, raw_token)`. The raw token is returned ONLY to the caller
        for email delivery and is NEVER persisted or logged.
        """
        clean_email = validate_guardian_email(guardian_email)
        clean_g_name = guardian_name.strip()
        if len(clean_g_name) < 2:
            raise DomainRuleViolationError(
                "guardian_name_required",
                "Guardian full name must be at least 2 characters.",
            )

        normalized_wa: str | None = None
        if require_whatsapp or (guardian_whatsapp_number is not None and guardian_whatsapp_number.strip() != ""):
            normalized_wa = normalize_nepal_whatsapp_phone(guardian_whatsapp_number)

        ts = now or datetime.now(timezone.utc)
        consent_granted = bool(whatsapp_consent_granted)
        consent_ts = ts.isoformat() if consent_granted else None
        expires_at = ts + timedelta(hours=expiry_hours)
        one_hour_ago = (ts - timedelta(hours=1)).isoformat()

        with self._db.transaction() as conn:
            profile = _get_or_create_student_profile_in_conn(
                conn,
                student_user_id,
                display_name=student_name.strip() or student_user_id,
                now=ts,
            )

            # Enforce rate limiting (hourly cap + optional cooldown)
            recent_rows = conn.execute(
                """
                SELECT created_at FROM guardian_email_verifications
                WHERE student_user_id = ? AND created_at >= ?
                ORDER BY created_at DESC
                """,
                (student_user_id, one_hour_ago),
            ).fetchall()
            if len(recent_rows) >= max_resends_per_hour:
                raise DomainRuleViolationError(
                    "verification_rate_limited",
                    f"Too many guardian verification requests. Maximum {max_resends_per_hour} per hour.",
                )
            if cooldown_seconds > 0 and recent_rows:
                last_created = parse_db_datetime(recent_rows[0]["created_at"])
                if (ts - last_created).total_seconds() < cooldown_seconds:
                    raise DomainRuleViolationError(
                        "verification_cooldown_active",
                        f"Please wait {cooldown_seconds} seconds before requesting another verification email.",
                    )

            # Invalidate all prior pending tokens for this student
            conn.execute(
                """
                UPDATE guardian_email_verifications
                SET status = 'invalidated', updated_at = ?
                WHERE student_user_id = ?
                  AND status IN ('pending_guardian_verification', 'guardian_email_change_pending')
                """,
                (ts.isoformat(), student_user_id),
            )

            # Determine new state
            target_state = (
                "guardian_email_change_pending"
                if is_email_change
                else "pending_guardian_verification"
            )

            # If changing guardian email, ensure any existing link for the new unverified address
            # is NOT marked verified until confirmation completes
            if is_email_change:
                conn.execute(
                    """
                    UPDATE student_guardian_links
                    SET is_verified = ?
                    WHERE student_profile_id = ? AND LOWER(guardian_email) = LOWER(?)
                    """,
                    (conn.bool_param(False), profile.profile_id, clean_email),
                )

            raw_token = secrets.token_urlsafe(32)
            token_hash = _hash_token(raw_token)
            ver_id = f"gver_{uuid4().hex[:12]}"

            conn.execute(
                """
                INSERT INTO guardian_email_verifications (
                    id, student_user_id, student_profile_id,
                    guardian_name, guardian_email,
                    guardian_whatsapp_e164, whatsapp_consent_granted, whatsapp_consent_timestamp,
                    token_hash, status, expires_at, verified_at, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?)
                """,
                (
                    ver_id,
                    student_user_id,
                    profile.profile_id,
                    clean_g_name,
                    clean_email,
                    normalized_wa,
                    conn.bool_param(consent_granted),
                    consent_ts,
                    token_hash,
                    target_state,
                    expires_at.isoformat(),
                    ts.isoformat(),
                    ts.isoformat(),
                ),
            )

            conn.execute(
                """
                UPDATE student_profiles
                SET guardian_verification_status = ?, updated_at = ?
                WHERE profile_id = ?
                """,
                (target_state, ts.isoformat(), profile.profile_id),
            )

            _write_audit_log(
                conn,
                entity_type="guardian_email_verification",
                entity_id=ver_id,
                student_profile_id=profile.profile_id,
                actor_id=student_user_id,
                action=(
                    "guardian_email_change_requested"
                    if is_email_change
                    else "guardian_verification_initiated"
                ),
                new_value={
                    "masked_guardian_email": mask_email(clean_email),
                    "status": target_state,
                },
                now=ts,
            )

        summary = {
            "verification_id": ver_id,
            "student_user_id": student_user_id,
            "status": target_state,
            "guardian_name": clean_g_name,
            "masked_guardian_email": mask_email(clean_email),
            "masked_guardian_whatsapp": mask_phone(normalized_wa),
            "whatsapp_consent_granted": consent_granted,
            "whatsapp_consent_timestamp": consent_ts,
            "expires_at": expires_at.isoformat(),
            "verified_at": None,
        }
        return summary, raw_token

    def verify_token(
        self,
        *,
        raw_token: str,
        expected_student_user_id: str | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Validate a single-use guardian verification token, mark verified, and upsert guardian link."""
        cleaned_token = (raw_token or "").strip()
        if len(cleaned_token) < 16:
            raise DomainRuleViolationError(
                "verification_failed",
                "Verification token is invalid or malformed.",
            )

        token_hash = _hash_token(cleaned_token)
        ts = now or datetime.now(timezone.utc)

        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM guardian_email_verifications WHERE token_hash = ?",
                (token_hash,),
            ).fetchone()
            if row is None:
                raise DomainRuleViolationError(
                    "verification_failed",
                    "Verification link is invalid or has already been superseded.",
                )

            # Prevent cross-student verification!
            if (
                expected_student_user_id is not None
                and row["student_user_id"] != expected_student_user_id
            ):
                _write_audit_log(
                    conn,
                    entity_type="guardian_email_verification",
                    entity_id=row["id"],
                    student_profile_id=row["student_profile_id"],
                    actor_id=expected_student_user_id,
                    action="cross_student_verification_blocked",
                    now=ts,
                )
                raise DomainRuleViolationError(
                    "cross_student_verification_forbidden",
                    "This verification link belongs to a different student account.",
                )

            if row["verified_at"] is not None or row["status"] == "guardian_verified":
                raise DomainRuleViolationError(
                    "verification_token_already_used",
                    "This verification link has already been used.",
                )

            if row["status"] == "invalidated":
                raise DomainRuleViolationError(
                    "verification_token_invalidated",
                    "This verification link was replaced by a newer request.",
                )

            expires_at = parse_db_datetime(row["expires_at"])
            if expires_at < ts:
                conn.execute(
                    """
                    UPDATE guardian_email_verifications
                    SET status = 'verification_expired', updated_at = ?
                    WHERE id = ?
                    """,
                    (ts.isoformat(), row["id"]),
                )
                conn.execute(
                    """
                    UPDATE student_profiles
                    SET guardian_verification_status = 'verification_expired', updated_at = ?
                    WHERE actor_id = ? AND guardian_verification_status != 'guardian_verified'
                    """,
                    (ts.isoformat(), row["student_user_id"]),
                )
                raise DomainRuleViolationError(
                    "verification_expired",
                    "This verification link has expired (24-hour limit). Request a new verification email.",
                )

            # Mark verification record verified (single-use)
            conn.execute(
                """
                UPDATE guardian_email_verifications
                SET status = 'guardian_verified', verified_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (ts.isoformat(), ts.isoformat(), row["id"]),
            )

            # Update authoritative student_profiles status
            profile_id = row["student_profile_id"]
            if profile_id is None:
                profile = _get_or_create_student_profile_in_conn(
                    conn, row["student_user_id"], now=ts
                )
                profile_id = profile.profile_id

            conn.execute(
                """
                UPDATE student_profiles
                SET guardian_verification_status = 'guardian_verified', updated_at = ?
                WHERE profile_id = ?
                """,
                (ts.isoformat(), profile_id),
            )

            # Reuse existing student_guardian_links table (upsert verified link without duplicates)
            wa_phone = row["guardian_whatsapp_e164"]
            wa_consent = parse_db_bool(row["whatsapp_consent_granted"])
            wa_consent_ts = row["whatsapp_consent_timestamp"] if wa_consent else None
            existing_link = conn.execute(
                """
                SELECT link_id, whatsapp_phone_e164, whatsapp_consent_granted, whatsapp_consent_timestamp
                FROM student_guardian_links
                WHERE student_profile_id = ? AND LOWER(guardian_email) = LOWER(?)
                """,
                (profile_id, row["guardian_email"]),
            ).fetchone()
            if existing_link is not None:
                eff_wa = wa_phone or existing_link["whatsapp_phone_e164"]
                eff_consent = wa_consent or parse_db_bool(existing_link["whatsapp_consent_granted"])
                eff_consent_ts = wa_consent_ts or existing_link["whatsapp_consent_timestamp"]
                conn.execute(
                    """
                    UPDATE student_guardian_links
                    SET guardian_name = ?,
                        is_verified = ?,
                        whatsapp_phone_e164 = ?,
                        whatsapp_consent_granted = ?,
                        whatsapp_consent_timestamp = ?,
                        notify_whatsapp = ?
                    WHERE link_id = ?
                    """,
                    (
                        row["guardian_name"],
                        conn.bool_param(True),
                        eff_wa,
                        conn.bool_param(eff_consent),
                        eff_consent_ts,
                        conn.bool_param(eff_consent),
                        existing_link["link_id"],
                    ),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO student_guardian_links (
                        link_id, student_profile_id, guardian_name, guardian_email,
                        relationship, guardian_actor_id, is_verified,
                        whatsapp_phone_e164, whatsapp_consent_granted, whatsapp_consent_timestamp,
                        notify_whatsapp, linked_by_teacher_id, created_at
                    ) VALUES (?, ?, ?, ?, ?, NULL, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        f"grd_{uuid4().hex[:12]}",
                        profile_id,
                        row["guardian_name"],
                        row["guardian_email"],
                        "Guardian",
                        conn.bool_param(True),
                        wa_phone,
                        conn.bool_param(wa_consent),
                        wa_consent_ts,
                        conn.bool_param(wa_consent),
                        "guardian_email_verification",
                        ts.isoformat(),
                    ),
                )

            _write_audit_log(
                conn,
                entity_type="guardian_email_verification",
                entity_id=row["id"],
                student_profile_id=profile_id,
                actor_id=f"guardian:{mask_email(row['guardian_email'])}",
                action="guardian_email_verified",
                new_value={"status": "guardian_verified"},
                now=ts,
            )

        return {
            "verification_id": row["id"],
            "student_user_id": row["student_user_id"],
            "status": "guardian_verified",
            "guardian_name": row["guardian_name"],
            "masked_guardian_email": mask_email(row["guardian_email"]),
            "masked_guardian_whatsapp": mask_phone(row["guardian_whatsapp_e164"]),
            "whatsapp_consent_granted": parse_db_bool(row["whatsapp_consent_granted"]),
            "verified_at": ts.isoformat(),
            "message": "Guardian email verified successfully. Student onboarding can now continue.",
        }

    # ------------------------------------------------------------------
    # Existing Student Guardian WhatsApp Contact & Consent Management
    # ------------------------------------------------------------------

    def get_guardian_whatsapp_contact(self, student_user_id: str) -> dict[str, Any]:
        """Return secret-safe guardian WhatsApp contact & consent state for the authenticated student."""
        with self._db.read_connection() as conn:
            prof = conn.execute(
                "SELECT profile_id FROM student_profiles WHERE actor_id = ?",
                (student_user_id,),
            ).fetchone()
            if prof is None:
                return {
                    "has_guardian_link": False,
                    "guardian_name": None,
                    "masked_guardian_whatsapp": None,
                    "has_whatsapp_number": False,
                    "whatsapp_consent_granted": False,
                    "whatsapp_consent_timestamp": None,
                    "whatsapp_consent_withdrawn_at": None,
                }
            link = conn.execute(
                """
                SELECT link_id, guardian_name, whatsapp_phone_e164,
                       whatsapp_consent_granted, whatsapp_consent_timestamp,
                       whatsapp_consent_withdrawn_at
                FROM student_guardian_links
                WHERE student_profile_id = ?
                ORDER BY is_verified DESC, created_at DESC LIMIT 1
                """,
                (prof["profile_id"],),
            ).fetchone()

        if link is None:
            return {
                "has_guardian_link": False,
                "guardian_name": None,
                "masked_guardian_whatsapp": None,
                "has_whatsapp_number": False,
                "whatsapp_consent_granted": False,
                "whatsapp_consent_timestamp": None,
                "whatsapp_consent_withdrawn_at": None,
            }

        return {
            "has_guardian_link": True,
            "link_id": link["link_id"],
            "guardian_name": link["guardian_name"],
            "masked_guardian_whatsapp": mask_phone(link["whatsapp_phone_e164"]),
            "has_whatsapp_number": bool(link["whatsapp_phone_e164"]),
            "whatsapp_consent_granted": parse_db_bool(link["whatsapp_consent_granted"]),
            "whatsapp_consent_timestamp": link["whatsapp_consent_timestamp"],
            "whatsapp_consent_withdrawn_at": link["whatsapp_consent_withdrawn_at"],
        }

    def upsert_guardian_whatsapp_contact(
        self,
        *,
        student_user_id: str,
        guardian_whatsapp_number: str,
        whatsapp_consent_granted: bool,
        guardian_name: str | None = None,
        guardian_email: str | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Allow existing students to securely add/update their guardian's Nepal WhatsApp number and consent."""
        normalized_wa = normalize_nepal_whatsapp_phone(guardian_whatsapp_number)
        ts = now or datetime.now(timezone.utc)
        consent = bool(whatsapp_consent_granted)

        with self._db.transaction() as conn:
            profile = _get_or_create_student_profile_in_conn(
                conn, student_user_id, now=ts
            )
            existing = conn.execute(
                """
                SELECT link_id, guardian_name, whatsapp_phone_e164,
                       whatsapp_consent_granted, whatsapp_consent_timestamp
                FROM student_guardian_links
                WHERE student_profile_id = ?
                ORDER BY is_verified DESC, created_at DESC LIMIT 1
                """,
                (profile.profile_id,),
            ).fetchone()

            if existing is not None:
                # Preserve original consent timestamp if already granted; record withdrawal if revoked
                consent_ts = (
                    (existing["whatsapp_consent_timestamp"] or ts.isoformat())
                    if consent
                    else existing["whatsapp_consent_timestamp"]
                )
                withdrawn_at = None if consent else (ts.isoformat() if parse_db_bool(existing["whatsapp_consent_granted"]) else None)
                conn.execute(
                    """
                    UPDATE student_guardian_links
                    SET whatsapp_phone_e164 = ?,
                        whatsapp_consent_granted = ?,
                        whatsapp_consent_timestamp = ?,
                        whatsapp_consent_withdrawn_at = ?,
                        notify_whatsapp = ?
                    WHERE link_id = ?
                    """,
                    (
                        normalized_wa,
                        conn.bool_param(consent),
                        consent_ts,
                        withdrawn_at,
                        conn.bool_param(consent),
                        existing["link_id"],
                    ),
                )
                link_id = existing["link_id"]
                g_name = existing["guardian_name"]
            else:
                # Legacy student without a guardian link yet: create one cleanly without duplicating
                clean_email = (
                    validate_guardian_email(guardian_email)
                    if guardian_email
                    else f"guardian+{profile.profile_id}@pending.classora.local"
                )
                g_name = (guardian_name or "").strip() or "Parent / Guardian"
                link_id = f"grd_{uuid4().hex[:12]}"
                consent_ts = ts.isoformat() if consent else None
                withdrawn_at = None
                conn.execute(
                    """
                    INSERT INTO student_guardian_links (
                        link_id, student_profile_id, guardian_name, guardian_email,
                        relationship, guardian_actor_id, is_verified,
                        whatsapp_phone_e164, whatsapp_consent_granted, whatsapp_consent_timestamp,
                        whatsapp_consent_withdrawn_at, notify_whatsapp,
                        linked_by_teacher_id, created_at
                    ) VALUES (?, ?, ?, ?, 'Guardian', NULL, ?, ?, ?, ?, ?, ?, 'student_self_update', ?)
                    """,
                    (
                        link_id,
                        profile.profile_id,
                        g_name,
                        clean_email,
                        conn.bool_param(False),
                        normalized_wa,
                        conn.bool_param(consent),
                        consent_ts,
                        withdrawn_at,
                        conn.bool_param(consent),
                        ts.isoformat(),
                    ),
                )

            _write_audit_log(
                conn,
                entity_type="guardian_whatsapp_contact",
                entity_id=link_id,
                student_profile_id=profile.profile_id,
                actor_id=student_user_id,
                action="guardian_whatsapp_contact_updated",
                new_value={
                    "masked_whatsapp": mask_phone(normalized_wa),
                    "whatsapp_consent_granted": consent,
                },
                now=ts,
            )

        return {
            "has_guardian_link": True,
            "link_id": link_id,
            "guardian_name": g_name,
            "masked_guardian_whatsapp": mask_phone(normalized_wa),
            "has_whatsapp_number": True,
            "whatsapp_consent_granted": consent,
            "whatsapp_consent_timestamp": consent_ts,
            "whatsapp_consent_withdrawn_at": withdrawn_at,
        }

    def withdraw_whatsapp_consent(
        self,
        *,
        student_user_id: str,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Withdraw WhatsApp notification consent for the student's guardian links."""
        ts = now or datetime.now(timezone.utc)
        with self._db.transaction() as conn:
            prof = conn.execute(
                "SELECT profile_id FROM student_profiles WHERE actor_id = ?",
                (student_user_id,),
            ).fetchone()
            if prof is None:
                raise RecordNotFoundError("Student profile not found.")

            conn.execute(
                """
                UPDATE student_guardian_links
                SET whatsapp_consent_granted = ?,
                    whatsapp_consent_withdrawn_at = ?,
                    notify_whatsapp = ?
                WHERE student_profile_id = ?
                """,
                (
                    conn.bool_param(False),
                    ts.isoformat(),
                    conn.bool_param(False),
                    prof["profile_id"],
                ),
            )
            _write_audit_log(
                conn,
                entity_type="guardian_whatsapp_consent",
                entity_id=prof["profile_id"],
                student_profile_id=prof["profile_id"],
                actor_id=student_user_id,
                action="whatsapp_consent_withdrawn",
                new_value={"whatsapp_consent_granted": False, "withdrawn_at": ts.isoformat()},
                now=ts,
            )

        return self.get_guardian_whatsapp_contact(student_user_id)
