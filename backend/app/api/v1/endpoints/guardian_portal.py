"""Authenticated Guardian Portal & Administrator Guardian Verification endpoints."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import Field

from app.api.dependencies import (
    ActorContext,
    get_db_manager,
    require_administrator,
    require_guardian,
)
from app.persistence.database import DatabaseManager, RecordNotFoundError
from app.persistence.guardian_portal_repository import GuardianPortalRepository
from app.schemas.common import NyayaBaseSchema

router = APIRouter(tags=["Guardian Portal"])


class GuardianProfileUpdateRequest(NyayaBaseSchema):
    full_name: str = Field(..., min_length=2, max_length=120)
    phone_masked: str | None = Field(default=None, max_length=40)
    preferred_language: Literal["en", "ne"] = "en"


class GuardianLinkRequestCreate(NyayaBaseSchema):
    student_identifier_input: str = Field(..., min_length=2, max_length=120)
    student_name_input: str = Field(..., min_length=2, max_length=120)
    relationship_label: str = Field(default="Parent", min_length=2, max_length=60)
    verification_note: str = Field(default="", max_length=500)


class AdminGuardianDecisionRequest(NyayaBaseSchema):
    decision: Literal["pending", "verified", "rejected", "suspended"]
    student_profile_id: str | None = None
    decision_note: str = Field(default="", max_length=500)


class AdminGuardianStatusRequest(NyayaBaseSchema):
    status: Literal["pending", "verified", "rejected", "suspended"]


class SchoolAnnouncementCreateRequest(NyayaBaseSchema):
    title: str = Field(..., min_length=3, max_length=160)
    body: str = Field(..., min_length=5, max_length=2000)
    audience: str = Field(default="All Students & Guardians", max_length=120)


# ---- Guardian Self-Service Endpoints ----


@router.get("/guardian/profile", summary="Get Authenticated Guardian Profile")
def get_guardian_profile(
    guardian: ActorContext = Depends(require_guardian),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    repo = GuardianPortalRepository(db)
    return repo.get_profile(guardian.actor_id)


@router.put("/guardian/profile", summary="Update Authenticated Guardian Profile")
def update_guardian_profile(
    payload: GuardianProfileUpdateRequest,
    guardian: ActorContext = Depends(require_guardian),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    repo = GuardianPortalRepository(db)
    return repo.ensure_profile(
        guardian.actor_id,
        full_name=payload.full_name,
        phone_masked=payload.phone_masked,
        preferred_language=payload.preferred_language,
    )


@router.post(
    "/guardian/link-requests",
    status_code=status.HTTP_201_CREATED,
    summary="Submit Secure Student-Linking Request (Requires School Admin Approval)",
)
def create_guardian_link_request(
    payload: GuardianLinkRequestCreate,
    guardian: ActorContext = Depends(require_guardian),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    repo = GuardianPortalRepository(db)
    profile = repo.get_profile(guardian.actor_id)
    return repo.create_link_request(
        guardian_user_id=guardian.actor_id,
        guardian_name=profile.get("full_name"),
        student_identifier_input=payload.student_identifier_input,
        student_name_input=payload.student_name_input,
        relationship_label=payload.relationship_label,
        verification_note=payload.verification_note,
    )


@router.get("/guardian/link-requests", summary="List Guardian's Own Student-Linking Requests")
def list_guardian_link_requests(
    guardian: ActorContext = Depends(require_guardian),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    repo = GuardianPortalRepository(db)
    items = repo.list_requests_for_guardian(guardian.actor_id)
    return {"items": items, "total": len(items)}


@router.get("/guardian/students", summary="List Verified Linked Students for Guardian")
def list_verified_guardian_students(
    guardian: ActorContext = Depends(require_guardian),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    repo = GuardianPortalRepository(db)
    profile = repo.get_profile(guardian.actor_id)
    items = repo.list_verified_students_for_guardian(guardian.actor_id)
    return {
        "account_status": profile["account_status"],
        "items": items,
        "total": len(items),
    }


@router.get(
    "/guardian/students/{student_profile_id}/dashboard",
    summary="Get Verified Student Dashboard (Published Feedback Only)",
)
def get_guardian_student_dashboard(
    student_profile_id: str,
    guardian: ActorContext = Depends(require_guardian),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    repo = GuardianPortalRepository(db)
    try:
        return repo.get_verified_student_dashboard(guardian.actor_id, student_profile_id)
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except RecordNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


# ---- Administrator Guardian Verification & Announcement Endpoints ----


@router.get("/admin/guardians", summary="List Guardian Accounts (Admin Only)")
def admin_list_guardians(
    _admin: ActorContext = Depends(require_administrator),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    repo = GuardianPortalRepository(db)
    items = repo.admin_list_guardians()
    return {"items": items, "total": len(items)}


@router.get("/admin/guardian-requests", summary="List Guardian Linking Requests (Admin Only)")
def admin_list_guardian_requests(
    status_filter: str | None = Query(default=None, alias="status"),
    _admin: ActorContext = Depends(require_administrator),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    repo = GuardianPortalRepository(db)
    items = repo.admin_list_requests(status_filter=status_filter)
    return {"items": items, "total": len(items)}


@router.post(
    "/admin/guardian-requests/{request_id}/decision",
    summary="Approve, Reject, or Suspend Guardian Linking Request (Admin Only)",
)
def admin_decide_guardian_request(
    request_id: str,
    payload: AdminGuardianDecisionRequest,
    admin: ActorContext = Depends(require_administrator),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    repo = GuardianPortalRepository(db)
    try:
        return repo.admin_decide_request(
            request_id=request_id,
            admin_user_id=admin.actor_id,
            decision=payload.decision,
            student_profile_id=payload.student_profile_id,
            decision_note=payload.decision_note,
        )
    except RecordNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post(
    "/admin/guardians/{guardian_user_id}/status",
    summary="Update Guardian Account Status (Admin Only)",
)
def admin_update_guardian_status(
    guardian_user_id: str,
    payload: AdminGuardianStatusRequest,
    _admin: ActorContext = Depends(require_administrator),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    repo = GuardianPortalRepository(db)
    try:
        return repo.admin_set_guardian_status(
            guardian_user_id=guardian_user_id,
            status_value=payload.status,
        )
    except RecordNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/admin/announcements", summary="List School Announcements")
def list_school_announcements(
    _admin: ActorContext = Depends(require_administrator),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    repo = GuardianPortalRepository(db)
    items = repo.list_announcements()
    return {"items": items, "total": len(items)}


@router.post(
    "/admin/announcements",
    status_code=status.HTTP_201_CREATED,
    summary="Create School Announcement (Admin Only)",
)
def create_school_announcement(
    payload: SchoolAnnouncementCreateRequest,
    admin: ActorContext = Depends(require_administrator),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    repo = GuardianPortalRepository(db)
    return repo.create_announcement(
        admin_user_id=admin.actor_id,
        title=payload.title,
        body=payload.body,
        audience=payload.audience,
    )
