"""FastAPI endpoints for mandatory guardian email verification during student registration."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import Field

from app.api.dependencies import (
    ActorRole,
    AuthenticatedUser,
    get_app_settings,
    get_db_manager,
    get_email_delivery_service,
    require_authenticated_user,
)
from app.core.config import Settings
from app.integrations.email_delivery import EmailDeliveryProvider
from app.integrations.whatsapp_delivery import (
    normalize_nepal_whatsapp_phone,
    validate_whatsapp_config,
)
from app.persistence import DatabaseManager
from app.persistence.guardian_verification_repository import (
    GuardianVerificationRepository,
    validate_guardian_email,
)
from app.schemas.common import NyayaBaseSchema

router = APIRouter(prefix="/guardian-verification", tags=["Guardian Verification"])


class GuardianVerificationInitiateRequest(NyayaBaseSchema):
    student_name: str = Field(min_length=2, max_length=120)
    guardian_name: str = Field(min_length=2, max_length=120)
    guardian_email: str = Field(min_length=1, max_length=160)
    guardian_whatsapp_number: str | None = Field(default=None, max_length=32)
    whatsapp_consent_granted: bool = False


class GuardianWhatsAppContactUpdateRequest(NyayaBaseSchema):
    guardian_whatsapp_number: str = Field(min_length=1, max_length=32)
    whatsapp_consent_granted: bool = False
    guardian_name: str | None = Field(default=None, min_length=2, max_length=120)
    guardian_email: str | None = Field(default=None, min_length=1, max_length=160)


class GuardianEmailChangeRequest(NyayaBaseSchema):
    guardian_name: str = Field(min_length=2, max_length=120)
    guardian_email: str = Field(min_length=1, max_length=160)


class GuardianVerificationConfirmRequest(NyayaBaseSchema):
    token: str = Field(min_length=16, max_length=256)
    student_user_id: str | None = Field(default=None, max_length=128)


def _require_student_or_pending_student(user: AuthenticatedUser) -> AuthenticatedUser:
    if user.role is not None and user.role != ActorRole.STUDENT:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Guardian email verification applies only to student accounts.",
        )
    return user


def _build_verification_url(
    base_url: str,
    *,
    raw_token: str,
    student_user_id: str,
) -> str:
    clean_base = base_url.rstrip("/")
    query = urlencode({"token": raw_token, "student": student_user_id})
    return f"{clean_base}/verify-guardian?{query}"


@router.get(
    "/status",
    summary="Get Current Guardian Email Verification Status",
)
def get_guardian_verification_status(
    user: AuthenticatedUser = Depends(require_authenticated_user),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    """Return authoritative backend guardian verification status (accessible to pending students)."""
    _require_student_or_pending_student(user)
    return GuardianVerificationRepository(db).get_status(user.actor_id)


def _whatsapp_activation_meta(settings: Settings) -> dict[str, Any]:
    cfg = validate_whatsapp_config(settings)
    prod_ready = bool(cfg.is_valid and settings.WHATSAPP_ASSIGNMENT_TEMPLATE_NAME)
    if prod_ready:
        notice = "WhatsApp notifications are configured and active for consented guardians."
    elif cfg.is_valid:
        notice = (
            "Your guardian's WhatsApp number and consent are saved. Automatic template-based "
            "WhatsApp delivery is not yet activated for production."
        )
    else:
        notice = (
            "Your guardian's WhatsApp number and consent are saved. WhatsApp delivery is not "
            "yet activated on this server."
        )
    return {
        "whatsapp_service_active": prod_ready,
        "whatsapp_status_notice": notice,
    }


@router.get(
    "/whatsapp-contact",
    summary="Get Guardian WhatsApp Contact & Consent Status (Authenticated Student)",
)
def get_guardian_whatsapp_contact(
    user: AuthenticatedUser = Depends(require_authenticated_user),
    db: DatabaseManager = Depends(get_db_manager),
    settings: Settings = Depends(get_app_settings),
) -> dict[str, Any]:
    """Return masked guardian WhatsApp number and consent state for existing or new students."""
    _require_student_or_pending_student(user)
    contact = GuardianVerificationRepository(db).get_guardian_whatsapp_contact(user.actor_id)
    return {**contact, **_whatsapp_activation_meta(settings)}


@router.put(
    "/whatsapp-contact",
    summary="Add or Update Guardian Nepal WhatsApp Number & Consent (Authenticated Student)",
)
def update_guardian_whatsapp_contact(
    payload: GuardianWhatsAppContactUpdateRequest,
    user: AuthenticatedUser = Depends(require_authenticated_user),
    db: DatabaseManager = Depends(get_db_manager),
    settings: Settings = Depends(get_app_settings),
) -> dict[str, Any]:
    """Allow existing student accounts without a guardian WhatsApp number to save one securely."""
    _require_student_or_pending_student(user)
    normalized_wa = normalize_nepal_whatsapp_phone(payload.guardian_whatsapp_number)
    updated = GuardianVerificationRepository(db).upsert_guardian_whatsapp_contact(
        student_user_id=user.actor_id,
        guardian_whatsapp_number=normalized_wa,
        whatsapp_consent_granted=payload.whatsapp_consent_granted,
        guardian_name=payload.guardian_name,
        guardian_email=payload.guardian_email,
    )
    return {**updated, **_whatsapp_activation_meta(settings)}


@router.post(
    "/whatsapp-consent/withdraw",
    summary="Withdraw Guardian WhatsApp Notification Consent (Authenticated Student)",
)
def withdraw_guardian_whatsapp_consent(
    user: AuthenticatedUser = Depends(require_authenticated_user),
    db: DatabaseManager = Depends(get_db_manager),
    settings: Settings = Depends(get_app_settings),
) -> dict[str, Any]:
    """Withdraw WhatsApp consent immediately and record withdrawal timestamp."""
    _require_student_or_pending_student(user)
    updated = GuardianVerificationRepository(db).withdraw_whatsapp_consent(
        student_user_id=user.actor_id,
    )
    return {**updated, **_whatsapp_activation_meta(settings)}


@router.post(
    "/initiate",
    status_code=status.HTTP_201_CREATED,
    summary="Initiate Mandatory Guardian Email Verification",
)
def initiate_guardian_verification(
    payload: GuardianVerificationInitiateRequest,
    user: AuthenticatedUser = Depends(require_authenticated_user),
    db: DatabaseManager = Depends(get_db_manager),
    email_service: EmailDeliveryProvider = Depends(get_email_delivery_service),
    settings: Settings = Depends(get_app_settings),
) -> dict[str, Any]:
    """Validate guardian email, store hashed single-use 24h token, and send verification email."""
    _require_student_or_pending_student(user)
    clean_email = validate_guardian_email(payload.guardian_email)
    raw_wa = (payload.guardian_whatsapp_number or "").strip()
    normalized_wa = normalize_nepal_whatsapp_phone(raw_wa) if raw_wa else None

    repo = GuardianVerificationRepository(db)
    summary, raw_token = repo.initiate_or_resend(
        student_user_id=user.actor_id,
        student_name=payload.student_name,
        guardian_name=payload.guardian_name,
        guardian_email=clean_email,
        guardian_whatsapp_number=normalized_wa,
        whatsapp_consent_granted=payload.whatsapp_consent_granted,
        require_whatsapp=False,
        is_email_change=False,
        expiry_hours=settings.GUARDIAN_VERIFICATION_EXPIRY_HOURS,
        max_resends_per_hour=settings.GUARDIAN_VERIFICATION_MAX_RESENDS_PER_HOUR,
        cooldown_seconds=settings.GUARDIAN_VERIFICATION_RESEND_COOLDOWN_SECONDS,
    )
    verification_url = _build_verification_url(
        settings.FRONTEND_BASE_URL,
        raw_token=raw_token,
        student_user_id=user.actor_id,
    )
    delivery = email_service.send_guardian_verification_email(
        to_email=clean_email,
        guardian_name=payload.guardian_name.strip(),
        student_name=payload.student_name.strip(),
        verification_url=verification_url,
        expires_hours=settings.GUARDIAN_VERIFICATION_EXPIRY_HOURS,
    )
    return {
        **summary,
        **_whatsapp_activation_meta(settings),
        "email_delivered": delivery.delivered,
        "delivery_status": delivery.delivery_status,
        "email_provider": delivery.provider,
        "delivery_message": delivery.message,
    }


@router.post(
    "/resend",
    summary="Resend Guardian Verification Email (Rate-Limited)",
)
def resend_guardian_verification(
    user: AuthenticatedUser = Depends(require_authenticated_user),
    db: DatabaseManager = Depends(get_db_manager),
    email_service: EmailDeliveryProvider = Depends(get_email_delivery_service),
    settings: Settings = Depends(get_app_settings),
) -> dict[str, Any]:
    """Issue a fresh single-use token (invalidating prior ones) and resend verification email."""
    _require_student_or_pending_student(user)
    with db.read_connection() as conn:
        latest = conn.execute(
            """
            SELECT guardian_name, guardian_email, guardian_whatsapp_e164,
                   whatsapp_consent_granted, status
            FROM guardian_email_verifications
            WHERE student_user_id = ?
            ORDER BY created_at DESC LIMIT 1
            """,
            (user.actor_id,),
        ).fetchone()
        prof = conn.execute(
            "SELECT COALESCE(full_name, display_name) AS student_name FROM student_profiles WHERE actor_id = ?",
            (user.actor_id,),
        ).fetchone()
    if latest is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No pending guardian verification request found. Submit a guardian email first.",
        )
    if latest["status"] == "guardian_verified":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Guardian email is already verified.",
        )

    is_change = latest["status"] == "guardian_email_change_pending"
    student_name = (prof["student_name"] if prof else None) or user.actor_id
    repo = GuardianVerificationRepository(db)
    summary, raw_token = repo.initiate_or_resend(
        student_user_id=user.actor_id,
        student_name=student_name,
        guardian_name=latest["guardian_name"],
        guardian_email=latest["guardian_email"],
        guardian_whatsapp_number=latest["guardian_whatsapp_e164"],
        whatsapp_consent_granted=bool(latest["whatsapp_consent_granted"]),
        require_whatsapp=False,
        is_email_change=is_change,
        expiry_hours=settings.GUARDIAN_VERIFICATION_EXPIRY_HOURS,
        max_resends_per_hour=settings.GUARDIAN_VERIFICATION_MAX_RESENDS_PER_HOUR,
        cooldown_seconds=settings.GUARDIAN_VERIFICATION_RESEND_COOLDOWN_SECONDS,
    )
    verification_url = _build_verification_url(
        settings.FRONTEND_BASE_URL,
        raw_token=raw_token,
        student_user_id=user.actor_id,
    )
    delivery = email_service.send_guardian_verification_email(
        to_email=latest["guardian_email"],
        guardian_name=latest["guardian_name"],
        student_name=student_name,
        verification_url=verification_url,
        expires_hours=settings.GUARDIAN_VERIFICATION_EXPIRY_HOURS,
    )
    return {
        **summary,
        "email_delivered": delivery.delivered,
        "delivery_status": delivery.delivery_status,
        "email_provider": delivery.provider,
        "delivery_message": delivery.message,
    }


@router.post(
    "/change-email",
    summary="Change Guardian Email and Trigger Fresh Verification",
)
def change_guardian_email(
    payload: GuardianEmailChangeRequest,
    user: AuthenticatedUser = Depends(require_authenticated_user),
    db: DatabaseManager = Depends(get_db_manager),
    email_service: EmailDeliveryProvider = Depends(get_email_delivery_service),
    settings: Settings = Depends(get_app_settings),
) -> dict[str, Any]:
    """Invalidate previous pending tokens, keep new address unverified until confirmed, and email guardian."""
    _require_student_or_pending_student(user)
    clean_email = validate_guardian_email(payload.guardian_email)
    with db.read_connection() as conn:
        prof = conn.execute(
            "SELECT COALESCE(full_name, display_name) AS student_name, guardian_verification_status "
            "FROM student_profiles WHERE actor_id = ?",
            (user.actor_id,),
        ).fetchone()
    student_name = (prof["student_name"] if prof else None) or user.actor_id
    already_verified = (
        prof is not None and prof["guardian_verification_status"] == "guardian_verified"
    )
    repo = GuardianVerificationRepository(db)
    summary, raw_token = repo.initiate_or_resend(
        student_user_id=user.actor_id,
        student_name=student_name,
        guardian_name=payload.guardian_name,
        guardian_email=clean_email,
        is_email_change=already_verified,
        expiry_hours=settings.GUARDIAN_VERIFICATION_EXPIRY_HOURS,
        max_resends_per_hour=settings.GUARDIAN_VERIFICATION_MAX_RESENDS_PER_HOUR,
        cooldown_seconds=settings.GUARDIAN_VERIFICATION_RESEND_COOLDOWN_SECONDS,
    )
    verification_url = _build_verification_url(
        settings.FRONTEND_BASE_URL,
        raw_token=raw_token,
        student_user_id=user.actor_id,
    )
    delivery = email_service.send_guardian_verification_email(
        to_email=clean_email,
        guardian_name=payload.guardian_name.strip(),
        student_name=student_name,
        verification_url=verification_url,
        expires_hours=settings.GUARDIAN_VERIFICATION_EXPIRY_HOURS,
    )
    return {
        **summary,
        "email_delivered": delivery.delivered,
        "delivery_status": delivery.delivery_status,
        "email_provider": delivery.provider,
        "delivery_message": delivery.message,
    }


@router.post(
    "/confirm",
    summary="Confirm Guardian Email Verification Token (Single-Use)",
)
def confirm_guardian_verification(
    payload: GuardianVerificationConfirmRequest,
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    """Validate single-use 24h guardian verification token and mark guardian email verified."""
    return GuardianVerificationRepository(db).verify_token(
        raw_token=payload.token,
        expected_student_user_id=payload.student_user_id,
    )
