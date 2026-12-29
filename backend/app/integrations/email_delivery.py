"""Real email delivery service for Classora guardian verification (EmailJS, Resend, or SMTP TLS).

Security guarantees:
- Never logs raw verification tokens, URLs containing tokens, recipient email addresses, or API/SMTP credentials.
- Never exposes private keys (such as EMAILJS_PRIVATE_KEY) to browser/frontend code.
- Never silently fakes delivery when no real provider is configured; returns an explicit
  `EmailDeliveryResult` with `delivery_status="NOT_CONFIGURED"` and `delivered=False`.
- Never claims inbox delivery solely from an HTTP 200 response (`delivery_status="ACCEPTED"`).
- Never falls back across providers after an uncertain timeout when `EMAIL_PROVIDER=emailjs`.
"""

from __future__ import annotations

from dataclasses import dataclass
from email.message import EmailMessage
import logging
import re
import smtplib
import ssl
import threading
import time
from typing import Literal, Protocol

import httpx

from app.core.config import Settings

logger = logging.getLogger("classora.email")

EmailDeliveryStatus = Literal["NOT_CONFIGURED", "PENDING", "ACCEPTED", "FAILED"]

_BASIC_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
_EMAILJS_RATE_LOCK = threading.Lock()
_EMAILJS_LAST_SEND_MONOTONIC: float = 0.0


@dataclass(frozen=True)
class EmailDeliveryResult:
    delivered: bool
    provider: str  # "emailjs" | "smtp" | "resend" | "not_configured" | "mock"
    message: str
    provider_message_id: str | None = None
    is_permanent_error: bool = False
    delivery_status: EmailDeliveryStatus | None = None

    def __post_init__(self) -> None:
        if self.delivery_status is None:
            if self.provider == "not_configured":
                inferred: EmailDeliveryStatus = "NOT_CONFIGURED"
            elif self.delivered:
                inferred = "ACCEPTED"
            else:
                inferred = "FAILED"
            object.__setattr__(self, "delivery_status", inferred)


class EmailDeliveryProvider(Protocol):
    def send_guardian_verification_email(
        self,
        *,
        to_email: str,
        guardian_name: str,
        student_name: str,
        verification_url: str,
        expires_hours: int,
    ) -> EmailDeliveryResult: ...

    def send_assignment_published_email(
        self,
        *,
        to_email: str,
        guardian_name: str,
        student_name: str,
        assignment_title: str,
        subject_name: str,
        classroom_name: str,
        description: str,
        assigned_date: str,
        deadline_display: str,
        teacher_name: str,
        assignment_url: str,
        is_deadline_update: bool = False,
    ) -> EmailDeliveryResult: ...

    def send_assignment_reminder_email(
        self,
        *,
        to_email: str,
        guardian_name: str,
        student_name: str,
        assignment_title: str,
        subject_name: str,
        teacher_name: str,
        deadline_display: str,
        reminder_type: Literal["before_deadline", "after_deadline"],
    ) -> EmailDeliveryResult: ...

    def send_approved_feedback_ready_email(
        self,
        *,
        to_email: str,
        guardian_name: str,
        student_name: str,
        assignment_title: str,
        final_marks: float,
        max_marks: float,
        report_url: str,
    ) -> EmailDeliveryResult: ...


def build_assignment_reminder_email(
    *,
    student_name: str,
    assignment_title: str,
    subject_name: str,
    teacher_name: str,
    deadline_display: str,
    reminder_type: Literal["before_deadline", "after_deadline"],
) -> tuple[str, str]:
    """Build exact subject and plain-text body for missing-assignment guardian reminders."""
    if reminder_type == "after_deadline":
        subject = f"Overdue Assignment: {assignment_title} – {student_name}"
        body = (
            "Dear Parent/Guardian,\n\n"
            f"Our records indicate that {student_name} has not yet submitted the following assignment:\n\n"
            f"Assignment: {assignment_title}\n"
            f"Subject: {subject_name}\n"
            f"Original deadline: {deadline_display}\n\n"
            "Please contact your child and encourage them to complete the assignment.\n\n"
            "If the assignment has already been submitted, please allow the system to update.\n\n"
            "Thank you,\n"
            "Classora"
        )
        return subject, body

    subject = f"Reminder: Assignment pending for {student_name}"
    body = (
        "Dear Parent/Guardian,\n\n"
        "This is a friendly reminder from Classora.\n\n"
        f"Your child, {student_name}, has not yet submitted the following assignment:\n\n"
        f"Assignment: {assignment_title}\n"
        f"Subject: {subject_name}\n"
        f"Teacher: {teacher_name}\n"
        f"Deadline: {deadline_display}\n\n"
        "Please remind your child to complete and submit the assignment before the deadline.\n\n"
        "Thank you,\n"
        "Classora – A smarter way to teach. A better way to learn."
    )
    return subject, body


def _build_verification_email_bodies(
    *,
    guardian_name: str,
    student_name: str,
    verification_url: str,
    expires_hours: int,
) -> tuple[str, str, str]:
    subject = f"Classora: Verify Guardian Email for {student_name}"
    text_body = (
        f"Hello {guardian_name},\n\n"
        f"{student_name} has registered a student account on Classora and listed your email "
        f"address as their guardian contact.\n\n"
        f"Please confirm that you control this email address by opening the verification link below:\n"
        f"{verification_url}\n\n"
        f"This single-use link expires in {expires_hours} hours.\n\n"
        f"Note: Confirming this email verifies control of this address so you can receive "
        f"teacher-approved academic progress reports. If you did not expect this request, "
        f"you can safely ignore this message.\n\n"
        f"— Classora Academic Platform"
    )
    html_body = (
        f"<div style='font-family:Inter,Arial,sans-serif;max-width:560px;margin:0 auto;padding:24px;color:#0f172a;'>"
        f"<h2 style='margin:0 0 12px;color:#0f3d6e;'>Classora — Guardian Email Verification</h2>"
        f"<p>Hello <strong>{guardian_name}</strong>,</p>"
        f"<p><strong>{student_name}</strong> listed your email address during student registration on Classora.</p>"
        f"<p>Please verify your email address before their student onboarding can be completed:</p>"
        f"<p style='margin:20px 0;'>"
        f"<a href='{verification_url}' style='display:inline-block;padding:12px 20px;background:#0f52ba;"
        f"color:#ffffff;text-decoration:none;border-radius:8px;font-weight:600;'>Verify Guardian Email</a>"
        f"</p>"
        f"<p style='font-size:13px;color:#475569;'>This single-use verification link expires in {expires_hours} hours. "
        f"Email verification confirms control of this address for future progress reports.</p>"
        f"</div>"
    )
    return subject, text_body, html_body


class RealEmailDeliveryService:
    """Real email delivery via configured EmailJS, Resend HTTPS API, or SMTP (STARTTLS/SSL)."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    @property
    def _has_complete_emailjs_config(self) -> bool:
        return bool(
            self._settings.EMAILJS_SERVICE_ID
            and self._settings.EMAILJS_TEMPLATE_ID
            and self._settings.EMAILJS_PUBLIC_KEY
            and self._settings.EMAILJS_PRIVATE_KEY is not None
        )

    @property
    def configured_provider(self) -> str:
        mode = self._settings.EMAIL_PROVIDER
        if mode == "emailjs":
            return "emailjs" if self._has_complete_emailjs_config else "not_configured"
        if mode == "resend":
            return (
                "resend"
                if (self._settings.RESEND_API_KEY is not None and self._settings.SMTP_FROM_EMAIL)
                else "not_configured"
            )
        if mode == "smtp":
            return (
                "smtp"
                if (self._settings.SMTP_HOST and self._settings.SMTP_FROM_EMAIL)
                else "not_configured"
            )
        # mode == "auto"
        if self._has_complete_emailjs_config:
            return "emailjs"
        if self._settings.RESEND_API_KEY is not None and self._settings.SMTP_FROM_EMAIL:
            return "resend"
        if self._settings.SMTP_HOST and self._settings.SMTP_FROM_EMAIL:
            return "smtp"
        return "not_configured"

    def send_guardian_verification_email(
        self,
        *,
        to_email: str,
        guardian_name: str,
        student_name: str,
        verification_url: str,
        expires_hours: int = 24,
    ) -> EmailDeliveryResult:
        mode = self._settings.EMAIL_PROVIDER

        # Explicit EmailJS mode — NEVER fall back to Resend or SMTP (prevents duplicate emails)
        if mode == "emailjs":
            return self._send_guardian_via_emailjs(
                to_email=to_email,
                guardian_name=guardian_name,
                verification_url=verification_url,
            )

        if mode == "auto" and self._has_complete_emailjs_config:
            return self._send_guardian_via_emailjs(
                to_email=to_email,
                guardian_name=guardian_name,
                verification_url=verification_url,
            )

        subject, text_body, html_body = _build_verification_email_bodies(
            guardian_name=guardian_name,
            student_name=student_name,
            verification_url=verification_url,
            expires_hours=expires_hours,
        )

        # Explicit or auto Resend
        if mode in ("auto", "resend") and self._settings.RESEND_API_KEY is not None and self._settings.SMTP_FROM_EMAIL:
            return self._send_via_resend(
                to_email=to_email,
                subject=subject,
                text_body=text_body,
                html_body=html_body,
            )

        # Explicit or auto SMTP
        if mode in ("auto", "smtp") and self._settings.SMTP_HOST and self._settings.SMTP_FROM_EMAIL:
            return self._send_via_smtp(
                to_email=to_email,
                subject=subject,
                text_body=text_body,
                html_body=html_body,
            )

        logger.warning("Guardian verification email skipped: no email provider configured.")
        return EmailDeliveryResult(
            delivered=False,
            provider="not_configured",
            delivery_status="NOT_CONFIGURED",
            message=(
                "No real email delivery provider is configured on the backend. "
                "Configure EmailJS (EMAILJS_SERVICE_ID, EMAILJS_TEMPLATE_ID, EMAILJS_PUBLIC_KEY, EMAILJS_PRIVATE_KEY), "
                "RESEND_API_KEY, or SMTP_* in backend/.env."
            ),
        )

    def _respect_emailjs_rate_limit(self) -> None:
        """Enforce EmailJS's 1 request/second rate limit across concurrent calls."""
        global _EMAILJS_LAST_SEND_MONOTONIC
        min_interval = self._settings.EMAILJS_MIN_INTERVAL_SECONDS
        if min_interval <= 0:
            return
        with _EMAILJS_RATE_LOCK:
            now = time.monotonic()
            elapsed = now - _EMAILJS_LAST_SEND_MONOTONIC
            if _EMAILJS_LAST_SEND_MONOTONIC > 0 and elapsed < min_interval:
                time.sleep(min_interval - elapsed)
            _EMAILJS_LAST_SEND_MONOTONIC = time.monotonic()

    def _send_guardian_via_emailjs(
        self,
        *,
        to_email: str,
        guardian_name: str,
        verification_url: str,
    ) -> EmailDeliveryResult:
        """Send guardian verification email via EmailJS official REST API.

        Template parameters match the saved EmailJS template exactly:
        - guardian_name
        - guardian_email
        - verification_link
        """
        clean_recipient = (to_email or "").strip().lower()
        if not clean_recipient or not _BASIC_EMAIL_RE.fullmatch(clean_recipient) or len(clean_recipient) > 160:
            logger.warning("EmailJS guardian verification aborted: invalid recipient format.")
            return EmailDeliveryResult(
                delivered=False,
                provider="emailjs",
                delivery_status="FAILED",
                message="Invalid guardian recipient email address.",
                is_permanent_error=True,
            )

        missing_fields: list[str] = []
        if not self._settings.EMAILJS_SERVICE_ID:
            missing_fields.append("EMAILJS_SERVICE_ID")
        if not self._settings.EMAILJS_TEMPLATE_ID:
            missing_fields.append("EMAILJS_TEMPLATE_ID")
        if not self._settings.EMAILJS_PUBLIC_KEY:
            missing_fields.append("EMAILJS_PUBLIC_KEY")
        if self._settings.EMAILJS_PRIVATE_KEY is None:
            missing_fields.append("EMAILJS_PRIVATE_KEY")

        if missing_fields:
            logger.warning(
                "EmailJS guardian verification skipped: missing configuration fields (%s).",
                ", ".join(missing_fields),
            )
            return EmailDeliveryResult(
                delivered=False,
                provider="emailjs",
                delivery_status="NOT_CONFIGURED",
                message=(
                    "EmailJS email delivery is not fully configured on the backend. "
                    f"Missing required environment setting(s): {', '.join(missing_fields)}."
                ),
                is_permanent_error=True,
            )

        assert self._settings.EMAILJS_PRIVATE_KEY is not None
        payload = {
            "service_id": self._settings.EMAILJS_SERVICE_ID,
            "template_id": self._settings.EMAILJS_TEMPLATE_ID,
            "user_id": self._settings.EMAILJS_PUBLIC_KEY,
            "accessToken": self._settings.EMAILJS_PRIVATE_KEY.get_secret_value(),
            "template_params": {
                "guardian_name": guardian_name.strip(),
                "guardian_email": clean_recipient,
                "verification_link": verification_url,
            },
        }
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "Classora/1.0",
        }

        self._respect_emailjs_rate_limit()

        try:
            resp = httpx.post(
                self._settings.EMAILJS_API_URL,
                json=payload,
                headers=headers,
                timeout=self._settings.EMAILJS_TIMEOUT_SECONDS,
            )
        except httpx.TimeoutException:
            logger.error("EmailJS request timed out while sending guardian verification email.")
            return EmailDeliveryResult(
                delivered=False,
                provider="emailjs",
                delivery_status="FAILED",
                message=(
                    "EmailJS request timed out. Please wait a moment and try resending "
                    "the verification email."
                ),
                is_permanent_error=False,
            )
        except httpx.HTTPError:
            logger.error("EmailJS network error while sending guardian verification email.")
            return EmailDeliveryResult(
                delivered=False,
                provider="emailjs",
                delivery_status="FAILED",
                message="Network error communicating with EmailJS. Please try resending.",
                is_permanent_error=False,
            )
        except Exception:
            logger.error("Unexpected error communicating with EmailJS.")
            return EmailDeliveryResult(
                delivered=False,
                provider="emailjs",
                delivery_status="FAILED",
                message="Unexpected error while contacting EmailJS.",
                is_permanent_error=False,
            )

        if resp.status_code == 200:
            body_text = (resp.text or "").strip()
            if body_text and body_text.upper() != "OK":
                # EmailJS normally returns plain text "OK"; accept valid JSON 200 too,
                # but guard against unexpected HTML error pages masquerading as 200.
                if body_text.startswith("<"):
                    logger.error("EmailJS returned malformed HTML response on HTTP 200.")
                    return EmailDeliveryResult(
                        delivered=False,
                        provider="emailjs",
                        delivery_status="FAILED",
                        message="EmailJS returned an unexpected response format.",
                        is_permanent_error=False,
                    )
            logger.info("Guardian verification email accepted by EmailJS (HTTP 200).")
            return EmailDeliveryResult(
                delivered=True,
                provider="emailjs",
                delivery_status="ACCEPTED",
                message=(
                    "Verification email accepted by EmailJS for delivery. "
                    "Guardian verification will complete only after opening the verification link."
                ),
            )

        if resp.status_code == 403:
            logger.error("EmailJS rejected guardian verification request with HTTP 403.")
            return EmailDeliveryResult(
                delivered=False,
                provider="emailjs",
                delivery_status="FAILED",
                message=(
                    "EmailJS rejected the request (HTTP 403). Verify EmailJS private key "
                    "and server-side API access settings."
                ),
                is_permanent_error=True,
            )

        if resp.status_code in (400, 422):
            logger.error("EmailJS rejected guardian verification request with HTTP %s.", resp.status_code)
            return EmailDeliveryResult(
                delivered=False,
                provider="emailjs",
                delivery_status="FAILED",
                message=(
                    f"EmailJS rejected the verification request (HTTP {resp.status_code}). "
                    "Verify EmailJS service ID, template ID, and template parameters."
                ),
                is_permanent_error=True,
            )

        if resp.status_code == 429:
            logger.warning("EmailJS rate limit exceeded (HTTP 429).")
            return EmailDeliveryResult(
                delivered=False,
                provider="emailjs",
                delivery_status="FAILED",
                message="EmailJS rate limit reached. Please wait a few seconds and try resending.",
                is_permanent_error=False,
            )

        is_perm = 400 <= resp.status_code < 500
        logger.error("EmailJS returned unexpected HTTP %s for guardian verification.", resp.status_code)
        return EmailDeliveryResult(
            delivered=False,
            provider="emailjs",
            delivery_status="FAILED",
            message=f"EmailJS failed to accept the verification email (HTTP {resp.status_code}).",
            is_permanent_error=is_perm,
        )

    def send_assignment_reminder_email(
        self,
        *,
        to_email: str,
        guardian_name: str,
        student_name: str,
        assignment_title: str,
        subject_name: str,
        teacher_name: str,
        deadline_display: str,
        reminder_type: Literal["before_deadline", "after_deadline"],
    ) -> EmailDeliveryResult:
        """Send a missing-assignment guardian reminder email reusing existing EmailJS config."""
        clean_recipient = (to_email or "").strip().lower()
        if not clean_recipient or not _BASIC_EMAIL_RE.fullmatch(clean_recipient) or len(clean_recipient) > 160:
            return EmailDeliveryResult(
                delivered=False,
                provider="emailjs",
                delivery_status="FAILED",
                message="Invalid guardian recipient email address.",
                is_permanent_error=True,
            )

        subject, body_text = build_assignment_reminder_email(
            student_name=student_name,
            assignment_title=assignment_title,
            subject_name=subject_name,
            teacher_name=teacher_name,
            deadline_display=deadline_display,
            reminder_type=reminder_type,
        )

        mode = self._settings.EMAIL_PROVIDER
        if mode == "emailjs" or (mode == "auto" and self._settings.EMAILJS_SERVICE_ID):
            missing: list[str] = []
            if not self._settings.EMAILJS_SERVICE_ID:
                missing.append("EMAILJS_SERVICE_ID")
            if not self._settings.EMAILJS_REMINDER_TEMPLATE_ID:
                missing.append("EMAILJS_REMINDER_TEMPLATE_ID")
            if not self._settings.EMAILJS_PUBLIC_KEY:
                missing.append("EMAILJS_PUBLIC_KEY")
            if self._settings.EMAILJS_PRIVATE_KEY is None:
                missing.append("EMAILJS_PRIVATE_KEY")

            if missing:
                logger.warning(
                    "EmailJS reminder skipped: missing required setting(s) (%s).",
                    ", ".join(missing),
                )
                return EmailDeliveryResult(
                    delivered=False,
                    provider="emailjs",
                    delivery_status="NOT_CONFIGURED",
                    message=(
                        "EmailJS reminder template is not configured on the backend. "
                        f"Set {', '.join(missing)} in backend/.env."
                    ),
                    is_permanent_error=True,
                )

            assert self._settings.EMAILJS_PRIVATE_KEY is not None
            payload = {
                "service_id": self._settings.EMAILJS_SERVICE_ID,
                "template_id": self._settings.EMAILJS_REMINDER_TEMPLATE_ID,
                "user_id": self._settings.EMAILJS_PUBLIC_KEY,
                "accessToken": self._settings.EMAILJS_PRIVATE_KEY.get_secret_value(),
                "template_params": {
                    "guardian_email": clean_recipient,
                    "guardian_name": guardian_name.strip(),
                    "student_name": student_name.strip(),
                    "assignment_title": assignment_title.strip(),
                    "subject_name": subject_name.strip(),
                    "teacher_name": teacher_name.strip(),
                    "deadline": deadline_display,
                    "reminder_type": reminder_type,
                    "subject": subject,
                    "message_body": body_text,
                },
            }
            headers = {
                "Content-Type": "application/json",
                "User-Agent": "Classora/1.0",
            }
            self._respect_emailjs_rate_limit()
            try:
                resp = httpx.post(
                    self._settings.EMAILJS_API_URL,
                    json=payload,
                    headers=headers,
                    timeout=self._settings.EMAILJS_TIMEOUT_SECONDS,
                )
            except httpx.TimeoutException:
                logger.error("EmailJS request timed out while sending assignment reminder.")
                return EmailDeliveryResult(
                    delivered=False,
                    provider="emailjs",
                    delivery_status="FAILED",
                    message="EmailJS request timed out while sending reminder.",
                    is_permanent_error=False,
                )
            except httpx.HTTPError:
                logger.error("EmailJS network error while sending assignment reminder.")
                return EmailDeliveryResult(
                    delivered=False,
                    provider="emailjs",
                    delivery_status="FAILED",
                    message="Network error communicating with EmailJS.",
                    is_permanent_error=False,
                )
            except Exception:
                logger.error("Unexpected error contacting EmailJS for reminder.")
                return EmailDeliveryResult(
                    delivered=False,
                    provider="emailjs",
                    delivery_status="FAILED",
                    message="Unexpected error contacting EmailJS.",
                    is_permanent_error=False,
                )

            if resp.status_code == 200:
                logger.info("Assignment reminder email accepted by EmailJS (HTTP 200).")
                return EmailDeliveryResult(
                    delivered=True,
                    provider="emailjs",
                    delivery_status="ACCEPTED",
                    message="Assignment reminder email accepted by EmailJS for delivery.",
                )

            is_perm = 400 <= resp.status_code < 500 and resp.status_code != 429
            logger.error("EmailJS rejected assignment reminder with HTTP %s.", resp.status_code)
            return EmailDeliveryResult(
                delivered=False,
                provider="emailjs",
                delivery_status="FAILED",
                message=f"EmailJS rejected assignment reminder (HTTP {resp.status_code}).",
                is_permanent_error=is_perm,
            )

        html_body = (
            "<div style='font-family:Inter,Arial,sans-serif;max-width:580px;margin:0 auto;padding:24px;color:#0f172a;'>"
            + "".join(f"<p>{line}</p>" if line else "<br/>" for line in body_text.splitlines())
            + "</div>"
        )
        if mode in ("auto", "resend") and self._settings.RESEND_API_KEY is not None and self._settings.SMTP_FROM_EMAIL:
            return self._send_via_resend(
                to_email=clean_recipient,
                subject=subject,
                text_body=body_text,
                html_body=html_body,
            )
        if mode in ("auto", "smtp") and self._settings.SMTP_HOST and self._settings.SMTP_FROM_EMAIL:
            return self._send_via_smtp(
                to_email=clean_recipient,
                subject=subject,
                text_body=body_text,
                html_body=html_body,
            )
        return EmailDeliveryResult(
            delivered=False,
            provider="not_configured",
            delivery_status="NOT_CONFIGURED",
            message="No email delivery provider configured for reminders.",
            is_permanent_error=True,
        )

    def send_approved_feedback_ready_email(
        self,
        *,
        to_email: str,
        guardian_name: str,
        student_name: str,
        assignment_title: str,
        final_marks: float,
        max_marks: float,
        report_url: str,
    ) -> EmailDeliveryResult:
        """Notify a verified guardian ONLY after teacher approval & publication of feedback."""
        subject = f"Teacher-Approved Feedback Ready — {assignment_title} ({student_name})"
        body_text = (
            f"Dear {guardian_name},\n\n"
            f"The teacher has reviewed, approved, and published feedback for {student_name}'s assignment.\n\n"
            f"Assignment: {assignment_title}\n"
            f"Teacher-Approved Marks: {final_marks} / {max_marks}\n\n"
            f"View the complete approved report and personalized learning plan in Classora:\n"
            f"{report_url}\n\n"
            "Thank you,\n"
            "Classora – A smarter way to teach. A better way to learn."
        )
        mode = self._settings.EMAIL_PROVIDER
        if mode == "emailjs" or (mode == "auto" and self._settings.EMAILJS_SERVICE_ID):
            if not (
                self._settings.EMAILJS_SERVICE_ID
                and self._settings.EMAILJS_REMINDER_TEMPLATE_ID
                and self._settings.EMAILJS_PUBLIC_KEY
                and self._settings.EMAILJS_PRIVATE_KEY is not None
            ):
                return EmailDeliveryResult(
                    delivered=False,
                    provider="emailjs",
                    delivery_status="NOT_CONFIGURED",
                    message="EmailJS notification template (EMAILJS_REMINDER_TEMPLATE_ID) is not configured.",
                    is_permanent_error=True,
                )
            payload = {
                "service_id": self._settings.EMAILJS_SERVICE_ID,
                "template_id": self._settings.EMAILJS_REMINDER_TEMPLATE_ID,
                "user_id": self._settings.EMAILJS_PUBLIC_KEY,
                "accessToken": self._settings.EMAILJS_PRIVATE_KEY.get_secret_value(),
                "template_params": {
                    "guardian_email": to_email.strip().lower(),
                    "guardian_name": guardian_name.strip(),
                    "student_name": student_name.strip(),
                    "assignment_title": assignment_title.strip(),
                    "subject": subject,
                    "message_body": body_text,
                    "report_url": report_url,
                },
            }
            self._respect_emailjs_rate_limit()
            try:
                resp = httpx.post(
                    self._settings.EMAILJS_API_URL,
                    json=payload,
                    headers={"Content-Type": "application/json", "User-Agent": "Classora/1.0"},
                    timeout=self._settings.EMAILJS_TIMEOUT_SECONDS,
                )
                if resp.status_code == 200:
                    return EmailDeliveryResult(
                        delivered=True,
                        provider="emailjs",
                        delivery_status="ACCEPTED",
                        message="Guardian feedback notification accepted by EmailJS.",
                    )
                return EmailDeliveryResult(
                    delivered=False,
                    provider="emailjs",
                    delivery_status="FAILED",
                    message=f"EmailJS rejected feedback notification (HTTP {resp.status_code}).",
                    is_permanent_error=400 <= resp.status_code < 500 and resp.status_code != 429,
                )
            except Exception:
                return EmailDeliveryResult(
                    delivered=False,
                    provider="emailjs",
                    delivery_status="FAILED",
                    message="Network error sending guardian feedback notification via EmailJS.",
                    is_permanent_error=False,
                )

        html_body = (
            "<div style='font-family:Inter,Arial,sans-serif;max-width:580px;margin:0 auto;padding:24px;color:#0f172a;'>"
            + "".join(f"<p>{line}</p>" if line else "<br/>" for line in body_text.splitlines())
            + "</div>"
        )
        if mode in ("auto", "resend") and self._settings.RESEND_API_KEY is not None and self._settings.SMTP_FROM_EMAIL:
            return self._send_via_resend(
                to_email=to_email.strip().lower(),
                subject=subject,
                text_body=body_text,
                html_body=html_body,
            )
        if mode in ("auto", "smtp") and self._settings.SMTP_HOST and self._settings.SMTP_FROM_EMAIL:
            return self._send_via_smtp(
                to_email=to_email.strip().lower(),
                subject=subject,
                text_body=body_text,
                html_body=html_body,
            )
        return EmailDeliveryResult(
            delivered=False,
            provider="not_configured",
            delivery_status="NOT_CONFIGURED",
            message="No email provider configured for guardian feedback notifications.",
            is_permanent_error=True,
        )

    def send_assignment_published_email(
        self,
        *,
        to_email: str,
        guardian_name: str,
        student_name: str,
        assignment_title: str,
        subject_name: str,
        classroom_name: str,
        description: str,
        assigned_date: str,
        deadline_display: str,
        teacher_name: str,
        assignment_url: str,
        is_deadline_update: bool = False,
    ) -> EmailDeliveryResult:
        """Send an assignment publication or deadline update email via the existing Resend/SMTP provider."""
        if is_deadline_update:
            subject = f"Assignment Deadline Updated — {assignment_title}"
            intro = f"The submission deadline has been updated for {student_name}'s assignment."
        else:
            subject = f"New Assignment from Classora — {assignment_title}"
            intro = f"A new assignment has been published for {student_name}."

        desc_text = description.strip()[:600] if description else "See full instructions in Classora."
        text_body = (
            f"Hello {guardian_name},\n\n"
            f"{intro}\n\n"
            f"Assignment: {assignment_title}\n"
            f"Subject: {subject_name}\n"
            f"Class: {classroom_name}\n"
            f"Description: {desc_text}\n"
            f"Assigned Date: {assigned_date}\n"
            f"Submission Deadline: {deadline_display}\n"
            f"Teacher: {teacher_name}\n\n"
            f"Please encourage your child to complete and submit the assignment before the deadline.\n\n"
            f"Your child can view the assignment by signing in to Classora:\n"
            f"{assignment_url}\n\n"
            f"Regards,\n"
            f"Classora Education Platform"
        )
        html_body = (
            f"<div style='font-family:Inter,Arial,sans-serif;max-width:600px;margin:0 auto;padding:24px;color:#0f172a;background:#f8fafc;'>"
            f"<div style='background:#ffffff;border:1px solid #e2e8f0;border-radius:14px;padding:24px;'>"
            f"<h2 style='margin:0 0 12px;color:#0f3d6e;'>{subject}</h2>"
            f"<p>Hello <strong>{guardian_name}</strong>,</p>"
            f"<p>{intro}</p>"
            f"<table style='width:100%;border-collapse:collapse;margin:16px 0;font-size:14px;'>"
            f"<tr><td style='padding:6px 0;color:#475569;width:150px;'>Assignment</td><td style='padding:6px 0;'><strong>{assignment_title}</strong></td></tr>"
            f"<tr><td style='padding:6px 0;color:#475569;'>Subject</td><td style='padding:6px 0;'>{subject_name}</td></tr>"
            f"<tr><td style='padding:6px 0;color:#475569;'>Class</td><td style='padding:6px 0;'>{classroom_name}</td></tr>"
            f"<tr><td style='padding:6px 0;color:#475569;'>Description</td><td style='padding:6px 0;'>{desc_text}</td></tr>"
            f"<tr><td style='padding:6px 0;color:#475569;'>Assigned Date</td><td style='padding:6px 0;'>{assigned_date}</td></tr>"
            f"<tr><td style='padding:6px 0;color:#475569;'>Submission Deadline</td><td style='padding:6px 0;'><strong>{deadline_display}</strong></td></tr>"
            f"<tr><td style='padding:6px 0;color:#475569;'>Teacher</td><td style='padding:6px 0;'>{teacher_name}</td></tr>"
            f"</table>"
            f"<p>Please encourage your child to complete and submit the assignment before the deadline. "
            f"Your child can view the assignment by signing in to Classora.</p>"
            f"<p style='margin:20px 0;'>"
            f"<a href='{assignment_url}' style='display:inline-block;padding:12px 20px;background:#0f52ba;"
            f"color:#ffffff;text-decoration:none;border-radius:8px;font-weight:600;'>View Assignment</a>"
            f"</p>"
            f"<p style='font-size:12px;color:#64748b;margin-top:20px;'>Regards,<br/>Classora Education Platform</p>"
            f"</div></div>"
        )

        if self._settings.RESEND_API_KEY is not None and self._settings.SMTP_FROM_EMAIL:
            return self._send_via_resend(
                to_email=to_email,
                subject=subject,
                text_body=text_body,
                html_body=html_body,
            )
        if self._settings.SMTP_HOST and self._settings.SMTP_FROM_EMAIL:
            return self._send_via_smtp(
                to_email=to_email,
                subject=subject,
                text_body=text_body,
                html_body=html_body,
            )
        return EmailDeliveryResult(
            delivered=False,
            provider="not_configured",
            message="No email delivery provider configured.",
        )

    def _send_via_smtp(
        self,
        *,
        to_email: str,
        subject: str,
        text_body: str,
        html_body: str,
    ) -> EmailDeliveryResult:
        assert self._settings.SMTP_HOST and self._settings.SMTP_FROM_EMAIL
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = self._settings.SMTP_FROM_EMAIL
        msg["To"] = to_email
        msg.set_content(text_body)
        msg.add_alternative(html_body, subtype="html")

        try:
            if self._settings.SMTP_PORT == 465:
                context = ssl.create_default_context()
                with smtplib.SMTP_SSL(
                    self._settings.SMTP_HOST,
                    self._settings.SMTP_PORT,
                    timeout=self._settings.SMTP_TIMEOUT_SECONDS,
                    context=context,
                ) as server:
                    if self._settings.SMTP_USERNAME and self._settings.SMTP_PASSWORD:
                        server.login(
                            self._settings.SMTP_USERNAME,
                            self._settings.SMTP_PASSWORD.get_secret_value(),
                        )
                    server.send_message(msg)
            else:
                with smtplib.SMTP(
                    self._settings.SMTP_HOST,
                    self._settings.SMTP_PORT,
                    timeout=self._settings.SMTP_TIMEOUT_SECONDS,
                ) as server:
                    server.ehlo()
                    if self._settings.SMTP_USE_TLS:
                        server.starttls(context=ssl.create_default_context())
                        server.ehlo()
                    if self._settings.SMTP_USERNAME and self._settings.SMTP_PASSWORD:
                        server.login(
                            self._settings.SMTP_USERNAME,
                            self._settings.SMTP_PASSWORD.get_secret_value(),
                        )
                    server.send_message(msg)
            logger.info("Guardian verification email delivered via SMTP.")
            return EmailDeliveryResult(
                delivered=True,
                provider="smtp",
                message="Verification email sent to the guardian's email address.",
            )
        except Exception:
            logger.error("SMTP delivery failed while sending guardian verification email.")
            return EmailDeliveryResult(
                delivered=False,
                provider="smtp",
                message="Email delivery failed via SMTP. Check SMTP configuration and try resending.",
            )

    def _send_via_resend(
        self,
        *,
        to_email: str,
        subject: str,
        text_body: str,
        html_body: str,
    ) -> EmailDeliveryResult:
        assert self._settings.RESEND_API_KEY and self._settings.SMTP_FROM_EMAIL
        payload = {
            "from": self._settings.SMTP_FROM_EMAIL,
            "to": [to_email],
            "subject": subject,
            "text": text_body,
            "html": html_body,
        }
        headers = {
            "Authorization": f"Bearer {self._settings.RESEND_API_KEY.get_secret_value()}",
            "Content-Type": "application/json",
            "User-Agent": "Classora/1.0",
        }
        try:
            resp = httpx.post(
                "https://api.resend.com/emails",
                json=payload,
                headers=headers,
                timeout=self._settings.SMTP_TIMEOUT_SECONDS,
            )
            if 200 <= resp.status_code < 300:
                msg_id: str | None = None
                try:
                    msg_id = resp.json().get("id")
                except Exception:
                    msg_id = None
                logger.info("Email accepted by Resend API (provider_message_id=%s).", msg_id)
                return EmailDeliveryResult(
                    delivered=True,
                    provider="resend",
                    message="Email accepted by Resend.",
                    provider_message_id=msg_id,
                )
            is_perm = 400 <= resp.status_code < 500 and resp.status_code != 429
            err_detail = f"Resend API rejected email with HTTP {resp.status_code}."
            try:
                body_msg = resp.json().get("message")
                if isinstance(body_msg, str) and body_msg.strip():
                    err_detail = f"Resend HTTP {resp.status_code}: {body_msg.strip()[:220]}"
            except Exception:
                pass
            logger.error("Resend API rejected email with HTTP %s.", resp.status_code)
            return EmailDeliveryResult(
                delivered=False,
                provider="resend",
                message=err_detail,
                is_permanent_error=is_perm,
            )
        except Exception:
            logger.error("Resend API network error while sending email.")
        return EmailDeliveryResult(
            delivered=False,
            provider="resend",
            message="Temporary network error communicating with Resend API.",
            is_permanent_error=False,
        )
