"""Student Discussion Platform & Teacher/Admin Moderation endpoints."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import Field

from app.api.dependencies import (
    ActorContext,
    ActorRole,
    get_current_actor,
    get_db_manager,
    require_administrator,
)
from app.persistence.database import DatabaseManager, RecordNotFoundError
from app.persistence.discussion_repository import DISCUSSION_CATEGORIES, DiscussionRepository
from app.schemas.common import NyayaBaseSchema

router = APIRouter(tags=["Student Discussions"])

DiscussionCategory = Literal[
    "Mathematics",
    "Science",
    "English",
    "Computer Science",
    "General Questions",
    "Assignment Discussion",
]


class DiscussionPostCreateRequest(NyayaBaseSchema):
    category: DiscussionCategory = "Mathematics"
    title: str = Field(..., min_length=3, max_length=160)
    content: str = Field(..., min_length=5, max_length=4000)
    classroom_id: str | None = None
    assignment_id: str | None = None
    author_display_name: str | None = Field(default=None, max_length=80)


class DiscussionReplyCreateRequest(NyayaBaseSchema):
    content: str = Field(..., min_length=2, max_length=3000)
    author_display_name: str | None = Field(default=None, max_length=80)


class DiscussionReportCreateRequest(NyayaBaseSchema):
    reason: str = Field(..., min_length=3, max_length=500)
    reply_id: str | None = None


class DiscussionPostModerationRequest(NyayaBaseSchema):
    is_pinned: bool | None = None
    is_hidden: bool | None = None
    hidden_reason: str | None = Field(default=None, max_length=300)


class DiscussionReplyModerationRequest(NyayaBaseSchema):
    is_pinned: bool | None = None
    is_hidden: bool | None = None


class DiscussionReportResolveRequest(NyayaBaseSchema):
    status: Literal["resolved", "dismissed"]
    resolution_note: str = Field(default="", max_length=400)
    hide_post: bool = False


class DiscussionSuspensionRequest(NyayaBaseSchema):
    is_suspended: bool
    reason: str = Field(default="", max_length=400)


def _require_discussion_participant(actor: ActorContext) -> ActorContext:
    if actor.role not in (ActorRole.STUDENT, ActorRole.TEACHER, ActorRole.ADMINISTRATOR):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only students, teachers, and administrators can participate in discussions.",
        )
    return actor


def _require_discussion_moderator(actor: ActorContext) -> ActorContext:
    if actor.role not in (ActorRole.TEACHER, ActorRole.ADMINISTRATOR):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Teacher or administrator role is required for moderation.",
        )
    return actor


def _resolve_display_name(db: DatabaseManager, actor: ActorContext, requested: str | None) -> str:
    if requested and requested.strip():
        return requested.strip()[:80]
    if actor.role == ActorRole.STUDENT:
        with db.read_connection() as conn:
            row = conn.execute(
                "SELECT COALESCE(full_name, display_name) AS name FROM student_profiles WHERE actor_id = ?",
                (actor.actor_id,),
            ).fetchone()
        if row and row["name"]:
            return str(row["name"])
    if actor.role == ActorRole.TEACHER:
        return "Teacher"
    if actor.role == ActorRole.ADMINISTRATOR:
        return "School Administrator"
    return "Student"


@router.get("/discussions/posts", summary="List & Search Discussion Posts")
def list_discussion_posts(
    category: str | None = Query(default=None),
    classroom_id: str | None = Query(default=None),
    assignment_id: str | None = Query(default=None),
    q: str | None = Query(default=None),
    sort: Literal["recent", "popular"] = Query(default="recent"),
    actor: ActorContext = Depends(get_current_actor),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    _require_discussion_participant(actor)
    include_hidden = actor.role in (ActorRole.TEACHER, ActorRole.ADMINISTRATOR)
    repo = DiscussionRepository(db)
    items = repo.list_posts(
        viewer_user_id=actor.actor_id,
        include_hidden=include_hidden,
        category=category,
        classroom_id=classroom_id,
        assignment_id=assignment_id,
        search_query=q,
        sort_by=sort,
    )
    return {
        "categories": list(DISCUSSION_CATEGORIES),
        "items": items,
        "total": len(items),
    }


@router.post(
    "/discussions/posts",
    status_code=status.HTTP_201_CREATED,
    summary="Create a Student or Teacher Discussion Post",
)
def create_discussion_post(
    payload: DiscussionPostCreateRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    _require_discussion_participant(actor)
    repo = DiscussionRepository(db)
    display_name = _resolve_display_name(db, actor, payload.author_display_name)
    try:
        return repo.create_post(
            author_user_id=actor.actor_id,
            author_display_name=display_name,
            author_role=actor.role.value,
            category=payload.category,
            title=payload.title,
            content=payload.content,
            classroom_id=payload.classroom_id,
            assignment_id=payload.assignment_id,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/discussions/posts/{post_id}", summary="Get Discussion Post with Replies")
def get_discussion_post(
    post_id: str,
    actor: ActorContext = Depends(get_current_actor),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    _require_discussion_participant(actor)
    include_hidden = actor.role in (ActorRole.TEACHER, ActorRole.ADMINISTRATOR)
    repo = DiscussionRepository(db)
    try:
        return repo.get_post_detail(
            post_id, viewer_user_id=actor.actor_id, include_hidden=include_hidden
        )
    except RecordNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post(
    "/discussions/posts/{post_id}/replies",
    status_code=status.HTTP_201_CREATED,
    summary="Reply to a Discussion Post",
)
def create_discussion_reply(
    post_id: str,
    payload: DiscussionReplyCreateRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    _require_discussion_participant(actor)
    repo = DiscussionRepository(db)
    display_name = _resolve_display_name(db, actor, payload.author_display_name)
    try:
        return repo.add_reply(
            post_id=post_id,
            author_user_id=actor.actor_id,
            author_display_name=display_name,
            author_role=actor.role.value,
            content=payload.content,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except RecordNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/discussions/posts/{post_id}/reactions", summary="Toggle Helpful Reaction on Post")
def toggle_discussion_reaction(
    post_id: str,
    actor: ActorContext = Depends(get_current_actor),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    _require_discussion_participant(actor)
    repo = DiscussionRepository(db)
    try:
        return repo.toggle_reaction(post_id=post_id, user_id=actor.actor_id)
    except RecordNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post(
    "/discussions/posts/{post_id}/report",
    status_code=status.HTTP_201_CREATED,
    summary="Report Inappropriate Discussion Content",
)
def report_discussion_content(
    post_id: str,
    payload: DiscussionReportCreateRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    _require_discussion_participant(actor)
    repo = DiscussionRepository(db)
    try:
        return repo.create_report(
            post_id=post_id,
            reply_id=payload.reply_id,
            reported_by_user_id=actor.actor_id,
            reason=payload.reason,
        )
    except RecordNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


# ---- Teacher & Admin Moderation Endpoints ----


@router.post(
    "/discussions/posts/{post_id}/moderate",
    summary="Pin or Hide Discussion Post (Teacher/Admin Only)",
)
def moderate_discussion_post(
    post_id: str,
    payload: DiscussionPostModerationRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    _require_discussion_moderator(actor)
    repo = DiscussionRepository(db)
    try:
        return repo.moderate_post(
            post_id=post_id,
            moderator_user_id=actor.actor_id,
            is_pinned=payload.is_pinned,
            is_hidden=payload.is_hidden,
            hidden_reason=payload.hidden_reason,
        )
    except RecordNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post(
    "/discussions/replies/{reply_id}/moderate",
    summary="Pin or Hide Discussion Reply (Teacher/Admin Only)",
)
def moderate_discussion_reply(
    reply_id: str,
    payload: DiscussionReplyModerationRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    _require_discussion_moderator(actor)
    repo = DiscussionRepository(db)
    try:
        return repo.moderate_reply(
            reply_id=reply_id,
            is_pinned=payload.is_pinned,
            is_hidden=payload.is_hidden,
        )
    except RecordNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/discussions/reports", summary="List Reported Discussion Content (Teacher/Admin Only)")
def list_discussion_reports(
    status_filter: str | None = Query(default=None, alias="status"),
    actor: ActorContext = Depends(get_current_actor),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    _require_discussion_moderator(actor)
    repo = DiscussionRepository(db)
    items = repo.list_reports(status_filter=status_filter)
    return {"items": items, "total": len(items)}


@router.post(
    "/discussions/reports/{report_id}/resolve",
    summary="Resolve or Dismiss a Discussion Report (Teacher/Admin Only)",
)
def resolve_discussion_report(
    report_id: str,
    payload: DiscussionReportResolveRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    _require_discussion_moderator(actor)
    repo = DiscussionRepository(db)
    try:
        return repo.resolve_report(
            report_id=report_id,
            reviewer_user_id=actor.actor_id,
            status_value=payload.status,
            resolution_note=payload.resolution_note,
            hide_post=payload.hide_post,
        )
    except RecordNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post(
    "/admin/discussions/users/{user_id}/suspension",
    summary="Suspend or Restore User Discussion Access (Admin Only)",
)
def admin_set_discussion_suspension(
    user_id: str,
    payload: DiscussionSuspensionRequest,
    admin: ActorContext = Depends(require_administrator),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    repo = DiscussionRepository(db)
    return repo.set_user_suspension(
        user_id=user_id,
        is_suspended=payload.is_suspended,
        reason=payload.reason,
        admin_user_id=admin.actor_id,
    )
