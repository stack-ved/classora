"""FastAPI dependencies for Supabase JWT authentication, RBAC, persistence, and OCR.

SECURITY ARCHITECTURE:
1. Primary Authentication: Cryptographic verification of Supabase Auth JWTs via the
   project's trusted JWKS endpoint (`/auth/v1/.well-known/jwks.json`, asymmetric ES256/RS256/EdDSA).
   Validates signature, `iss`, `aud`, `exp`, `nbf`, and `sub`.
2. Authoritative Role Resolution: Resolves `student` | `teacher` | `administrator` strictly
   from server-controlled `user_roles` records or trusted JWT `app_metadata.role`.
   NEVER trusts browser-editable `user_metadata`. Denies by default when unassigned.
3. Development Identity Adapter (Local Dev Only): Accepted ONLY when NO `Authorization`
   header is present AND BOTH `ENVIRONMENT == "development"` AND
   `ENABLE_DEV_IDENTITY_HEADERS == True`. Strictly forbidden in production and testing.
   Never silently falls back to dev headers when a Bearer token is invalid or expired.
"""

from enum import Enum
from typing import Literal

from fastapi import Depends, HTTPException, Request, status
from pydantic import ValidationError

from app.core.auth import (
    JWTVerificationError,
    SupabaseJWTVerifier,
    UserRoleRepository,
)
from app.core.config import Settings
from app.integrations.email_delivery import (
    EmailDeliveryProvider,
    RealEmailDeliveryService,
)
from app.integrations.whatsapp_delivery import (
    WhatsAppCloudAPIService,
    WhatsAppDeliveryProvider,
)
from app.integrations.ocr import GeminiVisionOCRProvider, OCRProvider
from app.integrations.ocr.gemini_question_classifier import GeminiQuestionClassifier
from app.persistence import DatabaseManager, LocalDocumentStorage
from app.persistence.guardian_verification_repository import (
    GuardianVerificationRepository,
)
from app.schemas.common import IdentifierStr, NyayaBaseSchema


class ActorRole(str, Enum):
    """Supported server-side RBAC roles."""

    STUDENT = "student"
    TEACHER = "teacher"
    GUARDIAN = "guardian"
    ADMINISTRATOR = "administrator"


class AuthenticatedUser(NyayaBaseSchema):
    """Verified user identity (role may be None until server role provisioning)."""

    actor_id: IdentifierStr
    role: ActorRole | None = None
    auth_source: Literal["supabase_jwt", "dev_headers"] = "supabase_jwt"
    email: str | None = None


class ActorContext(NyayaBaseSchema):
    """Authenticated AND role-authorized actor identity provided to API endpoints."""

    actor_id: IdentifierStr
    role: ActorRole
    auth_source: Literal["supabase_jwt", "dev_headers"] = "supabase_jwt"
    email: str | None = None


def get_app_settings(request: Request) -> Settings:
    """Return the active FastAPI application Settings instance."""
    return request.app.state.settings


def get_db_manager(request: Request) -> DatabaseManager:
    """Return a lazily initialized DatabaseManager bound to the application state."""
    db_manager: DatabaseManager | None = getattr(request.app.state, "db_manager", None)
    if db_manager is None:
        app_settings: Settings = request.app.state.settings
        db_manager = DatabaseManager.from_settings(app_settings)
        db_manager.initialize_schema()
        request.app.state.db_manager = db_manager
    return db_manager


def get_jwt_verifier(request: Request) -> SupabaseJWTVerifier | None:
    """Return a lazily cached SupabaseJWTVerifier bound to the application state."""
    verifier: SupabaseJWTVerifier | None = getattr(
        request.app.state, "jwt_verifier", None
    )
    if verifier is None:
        app_settings: Settings = request.app.state.settings
        verifier = SupabaseJWTVerifier.from_settings(app_settings)
        if verifier is not None:
            request.app.state.jwt_verifier = verifier
    return verifier


def get_ocr_provider(request: Request) -> OCRProvider | None:
    """Return the configured real OCR provider if available, else None (never silently mock)."""
    app_settings: Settings = request.app.state.settings
    if app_settings.has_gemini_config and app_settings.GEMINI_API_KEY is not None:
        return GeminiVisionOCRProvider(
            api_key=app_settings.GEMINI_API_KEY.get_secret_value(),
            model=app_settings.GEMINI_OCR_MODEL,
            base_url=str(app_settings.GEMINI_API_BASE_URL),
            timeout_seconds=app_settings.GEMINI_TIMEOUT_SECONDS,
        )
    return None


def get_question_classifier(request: Request) -> GeminiQuestionClassifier | None:
    """Return the configured Gemini semantic question classifier if available, else None."""
    app_settings: Settings = request.app.state.settings
    if app_settings.has_gemini_config and app_settings.GEMINI_API_KEY is not None:
        return GeminiQuestionClassifier(
            api_key=app_settings.GEMINI_API_KEY.get_secret_value(),
            model=app_settings.GEMINI_OCR_MODEL,
            base_url=str(app_settings.GEMINI_API_BASE_URL),
            timeout_seconds=app_settings.GEMINI_TIMEOUT_SECONDS,
        )
    return None


def get_document_storage(request: Request) -> LocalDocumentStorage:
    """Return a lazily initialized LocalDocumentStorage bound to the application state."""
    storage: LocalDocumentStorage | None = getattr(
        request.app.state, "document_storage", None
    )
    if storage is None:
        app_settings: Settings = request.app.state.settings
        storage = LocalDocumentStorage.from_settings(app_settings)
        request.app.state.document_storage = storage
    return storage


def require_authenticated_user(
    request: Request,
    db: DatabaseManager = Depends(get_db_manager),
    verifier: SupabaseJWTVerifier | None = Depends(get_jwt_verifier),
) -> AuthenticatedUser:
    """Verify Supabase Bearer JWT (primary) or explicit local dev headers (dev-only fallback).

    CRITICAL: If an `Authorization` header is present, it MUST be a valid Supabase Bearer JWT.
    We NEVER silently fall back to development identity headers when a Bearer token is invalid.
    """
    auth_header = request.headers.get("Authorization")
    if auth_header is not None:
        scheme, _, token = auth_header.strip().partition(" ")
        if scheme.lower() != "bearer" or not token.strip():
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid Authorization header format. Expected Bearer token.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        if verifier is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Supabase JWT authentication is not configured on this server.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        try:
            claims = verifier.verify_token(token.strip())
        except JWTVerificationError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=exc.message,
                headers={"WWW-Authenticate": "Bearer"},
            ) from exc

        # Resolve authoritative server-side role (DB user_roles -> trusted app_metadata -> None)
        role_repo = UserRoleRepository(db)
        resolved_role = role_repo.get_role(claims.subject) or claims.app_metadata_role
        actor_role = ActorRole(resolved_role.value) if resolved_role is not None else None

        try:
            return AuthenticatedUser(
                actor_id=claims.subject,
                role=actor_role,
                auth_source="supabase_jwt",
                email=claims.email,
            )
        except ValidationError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid authenticated subject identifier.",
                headers={"WWW-Authenticate": "Bearer"},
            ) from exc

    # No Authorization header: permit dev identity headers ONLY in explicit local development mode
    app_settings: Settings = request.app.state.settings
    if (
        app_settings.ENVIRONMENT == "development"
        and app_settings.ENABLE_DEV_IDENTITY_HEADERS
    ):
        raw_id = request.headers.get("X-Dev-Actor-Id")
        raw_role = request.headers.get("X-Dev-Actor-Role")
        if not raw_id or not raw_role:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication required.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        try:
            return AuthenticatedUser(
                actor_id=raw_id.strip(),
                role=ActorRole(raw_role.strip().lower()),
                auth_source="dev_headers",
            )
        except (ValueError, ValidationError) as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid actor identity credentials.",
                headers={"WWW-Authenticate": "Bearer"},
            ) from exc

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required.",
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_email_delivery_service(request: Request) -> EmailDeliveryProvider:
    """Return the configured real email delivery service (SMTP or Resend)."""
    return RealEmailDeliveryService(request.app.state.settings)


def get_whatsapp_delivery_service(request: Request) -> WhatsAppDeliveryProvider:
    """Return the configured official WhatsApp Business Cloud API adapter."""
    return WhatsAppCloudAPIService(request.app.state.settings)


def get_current_actor(
    user: AuthenticatedUser = Depends(require_authenticated_user),
    db: DatabaseManager = Depends(get_db_manager),
) -> ActorContext:
    """Require an authenticated user with an assigned server-side role (deny by default).

    Also enforces mandatory guardian email verification for student accounts:
    any student in `pending_guardian_verification`, `verification_expired`, or
    `verification_failed` is strictly blocked (HTTP 403) from onboarding, classrooms,
    assignments, submissions, portfolios, and progress endpoints until verified.
    """
    if user.role is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account role is not yet authorized on the server.",
        )
    if user.role == ActorRole.STUDENT:
        if GuardianVerificationRepository(db).is_student_blocked_by_guardian_verification(
            user.actor_id
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    "Guardian email verification is required before completing student "
                    "onboarding or accessing classroom features."
                ),
            )
    return ActorContext(
        actor_id=user.actor_id,
        role=user.role,
        auth_source=user.auth_source,
        email=user.email,
    )


def require_teacher(
    actor: ActorContext = Depends(get_current_actor),
) -> ActorContext:
    """Ensure the authenticated actor has the `teacher` role."""
    if actor.role != ActorRole.TEACHER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Teacher role is required for this operation.",
        )
    return actor


def require_student(
    actor: ActorContext = Depends(get_current_actor),
) -> ActorContext:
    """Ensure the authenticated actor has the `student` role."""
    if actor.role != ActorRole.STUDENT:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Student role is required for this operation.",
        )
    return actor


def require_administrator(
    actor: ActorContext = Depends(get_current_actor),
) -> ActorContext:
    """Ensure the authenticated actor has the `administrator` role."""
    if actor.role != ActorRole.ADMINISTRATOR:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator role is required for this operation.",
        )
    return actor


def require_guardian(
    actor: ActorContext = Depends(get_current_actor),
) -> ActorContext:
    """Ensure the authenticated actor has the `guardian` role."""
    if actor.role != ActorRole.GUARDIAN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Guardian role is required for this operation.",
        )
    return actor
