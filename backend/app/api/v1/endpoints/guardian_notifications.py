"""FastAPI endpoints for Guardian Assignment Notification status, retry, WhatsApp
verification, notification preferences, and signed provider delivery webhooks.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import hmac
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import Field

from app.api.dependencies import (
    ActorContext,
    get_app_settings,
    get_current_actor,
    get_db_manager,
    get_email_delivery_service,
    get_whatsapp_delivery_service,
    require_administrator,
    require_teacher,
)
from app.core.config import Settings
from app.integrations.email_delivery import EmailDeliveryProvider
from app.integrations.whatsapp_delivery import (
    WhatsAppDeliveryProvider,
    mask_phone,
    validate_whatsapp_config,
)
from app.persistence import AssignmentRepository, DatabaseManager
from app.persistence.guardian_notification_service import GuardianNotificationService
from app.persistence.portfolio_repository import _write_audit_log
from app.schemas.common import NyayaBaseSchema

router = APIRouter(tags=["Guardian Notifications"])


class WhatsAppVerifyRequestPayload(NyayaBaseSchema):
    whatsapp_phone: str = Field(min_length=7, max_length=32)


class WhatsAppVerifyConfirmPayload(NyayaBaseSchema):
    code: str = Field(min_length=4, max_length=16)


class GuardianPreferencesUpdatePayload(NyayaBaseSchema):
    notify_email: bool | None = None
    notify_whatsapp: bool | None = None
    notify_assignment_published: bool | None = None
    notify_deadline_reminders: bool | None = None
    notify_deadline_changes: bool | None = None


class WhatsAppTestMessageRequest(NyayaBaseSchema):
    recipient_phone: str | None = Field(default=None, min_length=7, max_length=32)


@router.get(
    "/admin/whatsapp/config",
    summary="Validate Meta WhatsApp Cloud API Configuration (Administrator Only)",
)
def get_admin_whatsapp_config_status(
    _admin: ActorContext = Depends(require_administrator),
    settings: Settings = Depends(get_app_settings),
) -> dict[str, Any]:
    """Return secret-free Meta WhatsApp Cloud API configuration validation status."""
    return validate_whatsapp_config(settings).to_safe_dict()


@router.post(
    "/admin/whatsapp/test-message",
    summary="Send Approved Meta 'hello_world' Test Template (Administrator Only)",
)
def send_admin_whatsapp_test_message(
    payload: WhatsAppTestMessageRequest | None = None,
    admin: ActorContext = Depends(require_administrator),
    db: DatabaseManager = Depends(get_db_manager),
    whatsapp_service: WhatsAppDeliveryProvider = Depends(get_whatsapp_delivery_service),
    settings: Settings = Depends(get_app_settings),
) -> dict[str, Any]:
    """Send Meta's approved `hello_world` template to WHATSAPP_TEST_RECIPIENT and record audit metadata."""
    override_phone = payload.recipient_phone if payload is not None else None
    result = whatsapp_service.send_test_hello_world(to_phone_e164=override_phone)

    target_raw = override_phone if override_phone is not None else settings.WHATSAPP_TEST_RECIPIENT
    masked_target = mask_phone(target_raw) if target_raw else None
    now = datetime.now(timezone.utc)
    record_id = f"wa_test_{uuid4().hex[:12]}"

    with db.transaction() as conn:
        _write_audit_log(
            conn,
            entity_type="whatsapp_test_message",
            entity_id=record_id,
            student_profile_id=None,
            actor_id=admin.actor_id,
            action="whatsapp_test_template_dispatched",
            new_value={
                "template_name": "hello_world",
                "status": result.status,
                "provider": result.provider,
                "provider_message_id": result.provider_message_id,
                "error_code": result.error_code,
                "masked_recipient": masked_target,
            },
            now=now,
        )

    return {
        "record_id": record_id,
        "template_name": "hello_world",
        "status": result.status,
        "provider": result.provider,
        "provider_message_id": result.provider_message_id,
        "error_code": result.error_code,
        "masked_recipient": masked_target,
        "message": result.message,
    }


@router.get(
    "/teacher/assignments/{assignment_id}/guardian-notifications",
    summary="Get Guardian Notification Delivery Status for Assignment (Teacher)",
)
def get_assignment_guardian_notifications(
    assignment_id: str,
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    return GuardianNotificationService(db).get_assignment_notification_summary(
        assignment_id, teacher_id=teacher.actor_id
    )


@router.post(
    "/teacher/assignments/{assignment_id}/guardian-notifications/retry",
    summary="Retry Eligible Failed Guardian Notifications (Teacher)",
)
def retry_assignment_guardian_notifications(
    assignment_id: str,
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
    email_service: EmailDeliveryProvider = Depends(get_email_delivery_service),
    whatsapp_service: WhatsAppDeliveryProvider = Depends(get_whatsapp_delivery_service),
    settings: Settings = Depends(get_app_settings),
) -> dict[str, Any]:
    assignment = AssignmentRepository(db).get_by_id(assignment_id)
    if assignment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assignment not found.")
    return GuardianNotificationService(db).retry_failed_notifications(
        assignment,
        teacher_id=teacher.actor_id,
        email_service=email_service,
        whatsapp_service=whatsapp_service,
        frontend_base_url=settings.FRONTEND_BASE_URL,
    )


@router.post(
    "/guardians/{guardian_link_id}/whatsapp/request-verification",
    summary="Stage & Request Verification for Guardian WhatsApp Number",
)
def request_guardian_whatsapp_verification(
    guardian_link_id: str,
    payload: WhatsAppVerifyRequestPayload,
    actor: ActorContext = Depends(get_current_actor),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    summary, _code = GuardianNotificationService(db).request_whatsapp_verification(
        guardian_link_id=guardian_link_id,
        raw_phone=payload.whatsapp_phone,
        actor_id=actor.actor_id,
    )
    return summary


@router.post(
    "/guardians/{guardian_link_id}/whatsapp/confirm",
    summary="Confirm Guardian WhatsApp Number Verification Code",
)
def confirm_guardian_whatsapp_verification(
    guardian_link_id: str,
    payload: WhatsAppVerifyConfirmPayload,
    actor: ActorContext = Depends(get_current_actor),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    return GuardianNotificationService(db).confirm_whatsapp_verification(
        guardian_link_id=guardian_link_id,
        code=payload.code,
        actor_id=actor.actor_id,
    )


@router.patch(
    "/guardians/{guardian_link_id}/preferences",
    summary="Update Guardian Notification Preferences (Opt-In / Opt-Out)",
)
def update_guardian_preferences(
    guardian_link_id: str,
    payload: GuardianPreferencesUpdatePayload,
    actor: ActorContext = Depends(get_current_actor),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    return GuardianNotificationService(db).update_notification_preferences(
        guardian_link_id=guardian_link_id,
        actor_id=actor.actor_id,
        notify_email=payload.notify_email,
        notify_whatsapp=payload.notify_whatsapp,
        notify_assignment_published=payload.notify_assignment_published,
        notify_deadline_reminders=payload.notify_deadline_reminders,
        notify_deadline_changes=payload.notify_deadline_changes,
    )


# ---------------------------------------------------------------------------
# Signed Provider Webhooks (WhatsApp Cloud API & Resend)
# ---------------------------------------------------------------------------


@router.get("/webhooks/whatsapp", summary="Meta WhatsApp Webhook Verification Challenge")
def verify_whatsapp_webhook(
    hub_mode: str = Query(default="", alias="hub.mode"),
    hub_verify_token: str = Query(default="", alias="hub.verify_token"),
    hub_challenge: str = Query(default="", alias="hub.challenge"),
    settings: Settings = Depends(get_app_settings),
) -> Any:
    if (
        settings.WHATSAPP_WEBHOOK_VERIFY_TOKEN is None
        or hub_mode != "subscribe"
        or not hmac.compare_digest(
            hub_verify_token, settings.WHATSAPP_WEBHOOK_VERIFY_TOKEN.get_secret_value()
        )
    ):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid webhook verification token.")
    return int(hub_challenge) if hub_challenge.isdigit() else hub_challenge


@router.post("/webhooks/whatsapp", summary="Meta WhatsApp Cloud API Delivery Status Webhook")
async def receive_whatsapp_webhook(
    request: Request,
    db: DatabaseManager = Depends(get_db_manager),
    settings: Settings = Depends(get_app_settings),
) -> dict[str, Any]:
    raw_body = await request.body()
    if settings.WHATSAPP_APP_SECRET is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="WhatsApp webhook secret not configured.")
    sig_header = request.headers.get("X-Hub-Signature-256", "")
    expected = "sha256=" + hmac.new(
        settings.WHATSAPP_APP_SECRET.get_secret_value().encode("utf-8"),
        raw_body,
        hashlib.sha256,
    ).hexdigest()
    if not sig_header or not hmac.compare_digest(sig_header, expected):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid WhatsApp webhook signature.")

    payload = await request.json()
    svc = GuardianNotificationService(db)
    updated = 0
    for entry in payload.get("entry") or []:
        for change in entry.get("changes") or []:
            val = change.get("value") or {}
            for st in val.get("statuses") or []:
                msg_id = st.get("id")
                raw_st = str(st.get("status") or "").lower()
                if not msg_id:
                    continue
                if raw_st in ("delivered", "read"):
                    if svc.record_webhook_status(provider_message_id=msg_id, delivery_status="DELIVERED"):
                        updated += 1
                elif raw_st == "failed":
                    errs = st.get("errors") or []
                    reason = str(errs[0].get("title")) if errs and isinstance(errs[0], dict) else "WhatsApp delivery failed"
                    if svc.record_webhook_status(
                        provider_message_id=msg_id, delivery_status="FAILED", failure_reason=reason
                    ):
                        updated += 1
    return {"processed": updated}


@router.post("/webhooks/resend", summary="Resend Email Delivery Status Webhook")
async def receive_resend_webhook(
    request: Request,
    db: DatabaseManager = Depends(get_db_manager),
    settings: Settings = Depends(get_app_settings),
) -> dict[str, Any]:
    raw_body = await request.body()
    if settings.RESEND_WEBHOOK_SECRET is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Resend webhook secret not configured.")
    sig_header = request.headers.get("X-Resend-Signature", "")
    expected = hmac.new(
        settings.RESEND_WEBHOOK_SECRET.get_secret_value().encode("utf-8"),
        raw_body,
        hashlib.sha256,
    ).hexdigest()
    if not sig_header or not hmac.compare_digest(sig_header, expected):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid Resend webhook signature.")

    payload = await request.json()
    ev_type = str(payload.get("type") or "").lower()
    data = payload.get("data") or {}
    msg_id = data.get("email_id") or data.get("id")
    updated = 0
    if msg_id:
        svc = GuardianNotificationService(db)
        if ev_type == "email.delivered":
            if svc.record_webhook_status(provider_message_id=str(msg_id), delivery_status="DELIVERED"):
                updated = 1
        elif ev_type in ("email.bounced", "email.delivery_delayed", "email.complained"):
            if svc.record_webhook_status(
                provider_message_id=str(msg_id),
                delivery_status="FAILED",
                failure_reason=f"Resend webhook event: {ev_type}",
            ):
                updated = 1
    return {"processed": updated}
