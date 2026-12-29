"""FastAPI endpoints for Missing-Assignment Guardian Email Reminders.

Provides:
- Teacher & Administrator reminder history (`GET /api/v1/reminders/history`)
- Teacher deadline extension with automatic reminder rescheduling (`PATCH /api/v1/assignments/{id}/deadline`)
- Teacher student-excusal toggle (`POST /api/v1/assignments/{id}/students/{student_profile_id}/excuse`)
- On-demand due reminder processor (`POST /api/v1/reminders/process-due`)
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.dependencies import (
    ActorContext,
    ActorRole,
    get_current_actor,
    get_db_manager,
    get_email_delivery_service,
    require_teacher,
)
from app.integrations.email_delivery import EmailDeliveryProvider
from app.persistence import DatabaseManager
from app.persistence.assignment_reminder_service import AssignmentReminderService
from app.schemas.common import NyayaBaseSchema

router = APIRouter(tags=["Assignment Reminders"])


class AssignmentDeadlineUpdateRequest(NyayaBaseSchema):
    due_at: datetime


class ExcuseStudentRequest(NyayaBaseSchema):
    excused: bool = True


def _require_teacher_or_admin(actor: ActorContext = Depends(get_current_actor)) -> ActorContext:
    if actor.role not in (ActorRole.TEACHER, ActorRole.ADMINISTRATOR):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Teacher or administrator role is required to view reminder history.",
        )
    return actor


@router.get(
    "/reminders/history",
    summary="List Missing-Assignment Guardian Reminder History (Teacher / Administrator)",
)
def list_assignment_reminder_history(
    assignment_id: str | None = Query(default=None),
    actor: ActorContext = Depends(_require_teacher_or_admin),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    return AssignmentReminderService(db).list_reminder_history(
        actor_id=actor.actor_id,
        is_admin=actor.role == ActorRole.ADMINISTRATOR,
        assignment_id=assignment_id,
    )


@router.patch(
    "/assignments/{assignment_id}/deadline",
    summary="Extend Assignment Deadline and Reschedule Pending Reminders (Teacher)",
)
def update_assignment_deadline(
    assignment_id: str,
    payload: AssignmentDeadlineUpdateRequest,
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    return AssignmentReminderService(db).reschedule_for_deadline_change(
        assignment_id,
        teacher_id=teacher.actor_id,
        new_due_at=payload.due_at,
    )


@router.post(
    "/assignments/{assignment_id}/students/{student_profile_id}/excuse",
    summary="Excuse Student from Assignment Reminders (Teacher)",
)
def excuse_student_from_assignment(
    assignment_id: str,
    student_profile_id: str,
    payload: ExcuseStudentRequest | None = None,
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    excused = payload.excused if payload is not None else True
    return AssignmentReminderService(db).excuse_student_assignment(
        assignment_id,
        student_profile_id,
        teacher_id=teacher.actor_id,
        excused=excused,
    )


@router.post(
    "/reminders/process-due",
    summary="Process Due Missing-Assignment Guardian Reminders Now (Teacher / Administrator)",
)
def process_due_assignment_reminders(
    _actor: ActorContext = Depends(_require_teacher_or_admin),
    db: DatabaseManager = Depends(get_db_manager),
    email_service: EmailDeliveryProvider = Depends(get_email_delivery_service),
) -> dict[str, int]:
    return AssignmentReminderService(db).process_due_reminders(email_service=email_service)
