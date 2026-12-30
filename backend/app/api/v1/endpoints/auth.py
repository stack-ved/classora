"""Authentication identity, initial role onboarding, and administrator RBAC endpoints."""

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.dependencies import (
    ActorContext,
    ActorRole,
    AuthenticatedUser,
    get_db_manager,
    require_administrator,
    require_authenticated_user,
)
from app.core.auth import UserRole, UserRoleRepository
from app.persistence import DatabaseManager, StudentProfileRepository
from app.persistence.guardian_portal_repository import GuardianPortalRepository
from app.schemas.common import IdentifierStr, NyayaBaseSchema

router = APIRouter(tags=["Authentication & Roles"])


class AuthMeResponse(NyayaBaseSchema):
    actor_id: IdentifierStr
    role: ActorRole | None = None
    auth_source: Literal["supabase_jwt", "dev_headers"]
    email: str | None = None


class SelfRoleSelectionRequest(NyayaBaseSchema):
    role: ActorRole


class AdminRoleAssignmentRequest(NyayaBaseSchema):
    role: ActorRole


class UserRoleRecordResponse(NyayaBaseSchema):
    user_id: str
    role: ActorRole
    assigned_by: str
    assigned_at: datetime


class UserRoleListResponse(NyayaBaseSchema):
    items: list[UserRoleRecordResponse]
    total: int


@router.get(
    "/auth/me",
    response_model=AuthMeResponse,
    summary="Get Verified Authenticated Identity",
)
def get_authenticated_me(
    user: AuthenticatedUser = Depends(require_authenticated_user),
) -> AuthMeResponse:
    """Return the server-verified identity and server-assigned role for the active caller."""
    return AuthMeResponse(
        actor_id=user.actor_id,
        role=user.role,
        auth_source=user.auth_source,
        email=user.email,
    )


@router.post(
    "/auth/role",
    response_model=AuthMeResponse,
    summary="Provision Initial Public Account Role (Student or Teacher Only)",
)
def provision_initial_role(
    payload: SelfRoleSelectionRequest,
    user: AuthenticatedUser = Depends(require_authenticated_user),
    db: DatabaseManager = Depends(get_db_manager),
) -> AuthMeResponse:
    """Allow an authenticated user without an assigned role to select student or teacher once.

    Strictly rejects administrator self-assignment and rejects role escalation.
    """
    if payload.role == ActorRole.ADMINISTRATOR:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator privileges cannot be self-assigned.",
        )

    role_repo = UserRoleRepository(db)
    try:
        assigned = role_repo.assign_initial_public_role(
            user.actor_id, UserRole(payload.role.value)
        )
    except PermissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc

    # Mandatory guardian verification gate for newly onboarded students (including Google OAuth!)
    if assigned == UserRole.STUDENT:
        StudentProfileRepository(db).ensure_google_student_onboarding_gate(
            user.actor_id,
            email=user.email,
        )
    elif assigned == UserRole.GUARDIAN:
        GuardianPortalRepository(db).ensure_profile(
            user.actor_id,
            full_name=(user.email.split("@")[0] if user.email else "Parent / Guardian"),
        )

    return AuthMeResponse(
        actor_id=user.actor_id,
        role=ActorRole(assigned.value),
        auth_source=user.auth_source,
        email=user.email,
    )


@router.get(
    "/admin/users/roles",
    response_model=UserRoleListResponse,
    summary="List Server-Assigned User Roles (Administrator Only)",
)
def admin_list_user_roles(
    _admin: ActorContext = Depends(require_administrator),
    db: DatabaseManager = Depends(get_db_manager),
) -> UserRoleListResponse:
    """Return all server-controlled user role assignments (strictly administrator-only)."""
    repo = UserRoleRepository(db)
    rows = repo.list_roles()
    items = [
        UserRoleRecordResponse(
            user_id=r["user_id"],
            role=ActorRole(r["role"]),
            assigned_by=r["assigned_by"],
            assigned_at=r["assigned_at"],
        )
        for r in rows
    ]
    return UserRoleListResponse(items=items, total=len(items))


@router.post(
    "/admin/users/{user_id}/role",
    response_model=UserRoleRecordResponse,
    summary="Assign or Update User Role (Administrator Only)",
)
def admin_assign_user_role(
    user_id: IdentifierStr,
    payload: AdminRoleAssignmentRequest,
    admin: ActorContext = Depends(require_administrator),
    db: DatabaseManager = Depends(get_db_manager),
) -> UserRoleRecordResponse:
    """Assign or update a user's authoritative server-side role (administrator-only)."""
    repo = UserRoleRepository(db)
    record = repo.set_role_as_admin(
        user_id,
        UserRole(payload.role.value),
        assigned_by=admin.actor_id,
    )
    return UserRoleRecordResponse(
        user_id=record["user_id"],
        role=ActorRole(record["role"]),
        assigned_by=record["assigned_by"],
        assigned_at=record["assigned_at"],
    )
