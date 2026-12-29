"""FastAPI endpoints for Phase 1 — Teacher Daily Desk."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, status
from pydantic import Field

from app.api.dependencies import ActorContext, get_db_manager, require_teacher
from app.persistence.daily_desk_repository import DailyDeskRepository
from app.persistence.database import DatabaseManager
from app.schemas.common import NyayaBaseSchema

router = APIRouter(prefix="/teacher/daily-desk", tags=["Teacher Daily Desk"])


# ---------------------------------------------------------------------------
# Request Schemas
# ---------------------------------------------------------------------------


class TimetableCreateRequest(NyayaBaseSchema):
    classroom_id: str = Field(min_length=1, max_length=64)
    day_of_week: int = Field(ge=0, le=6)
    start_time: str = Field(min_length=5, max_length=5)
    end_time: str = Field(min_length=5, max_length=5)
    subject: str | None = Field(default=None, max_length=80)
    grade_level: str | None = Field(default=None, max_length=40)
    room: str = Field(default="", max_length=80)
    lesson_topic: str = Field(default="", max_length=200)
    status: Literal["scheduled", "completed", "cancelled"] = "scheduled"


class TimetableUpdateRequest(NyayaBaseSchema):
    day_of_week: int | None = Field(default=None, ge=0, le=6)
    start_time: str | None = Field(default=None, min_length=5, max_length=5)
    end_time: str | None = Field(default=None, min_length=5, max_length=5)
    room: str | None = Field(default=None, max_length=80)
    lesson_topic: str | None = Field(default=None, max_length=200)
    status: Literal["scheduled", "completed", "cancelled"] | None = None


class AttendanceRecordInput(NyayaBaseSchema):
    student_profile_id: str = Field(min_length=1, max_length=64)
    status: Literal["present", "absent", "late"] | None = None
    note: str = Field(default="", max_length=300)


class AttendanceSaveRequest(NyayaBaseSchema):
    records: list[AttendanceRecordInput]
    session_status: Literal["draft", "completed"] = "completed"


class LessonCreateRequest(NyayaBaseSchema):
    classroom_id: str = Field(min_length=1, max_length=64)
    subject: str | None = Field(default=None, max_length=80)
    topic: str = Field(min_length=1, max_length=200)
    learning_objective: str = Field(default="", max_length=500)
    planned_date: str = Field(min_length=10, max_length=10)
    status: Literal["not_started", "in_progress", "completed"] = "not_started"
    teacher_notes: str = Field(default="", max_length=2000)


class LessonUpdateRequest(NyayaBaseSchema):
    topic: str | None = Field(default=None, min_length=1, max_length=200)
    learning_objective: str | None = Field(default=None, max_length=500)
    planned_date: str | None = Field(default=None, min_length=10, max_length=10)
    completed_date: str | None = Field(default=None, max_length=10)
    status: Literal["not_started", "in_progress", "completed"] | None = None
    teacher_notes: str | None = Field(default=None, max_length=2000)


class AttentionActionRequest(NyayaBaseSchema):
    student_profile_id: str = Field(min_length=1, max_length=64)
    classroom_id: str = Field(min_length=1, max_length=64)
    signal_key: str = Field(min_length=1, max_length=200)
    action: Literal["acknowledged", "dismissed", "followup_created"]
    note: str = Field(default="", max_length=500)
    followup_title: str | None = Field(default=None, max_length=200)
    followup_due_date: str | None = Field(default=None, max_length=10)


class TeacherNoteCreateRequest(NyayaBaseSchema):
    content: str = Field(min_length=1, max_length=2000)
    category: Literal[
        "observation",
        "revision",
        "student_support",
        "guardian_followup",
        "lesson_prep",
        "general",
    ] = "observation"
    note_date: str | None = Field(default=None, max_length=10)
    classroom_id: str | None = Field(default=None, max_length=64)
    student_profile_id: str | None = Field(default=None, max_length=64)


class FollowUpCreateRequest(NyayaBaseSchema):
    title: str = Field(min_length=1, max_length=200)
    details: str = Field(default="", max_length=1000)
    due_date: str | None = Field(default=None, max_length=10)
    classroom_id: str | None = Field(default=None, max_length=64)
    student_profile_id: str | None = Field(default=None, max_length=64)


class FollowUpUpdateRequest(NyayaBaseSchema):
    status: Literal["open", "completed", "dismissed"] | None = None
    title: str | None = Field(default=None, min_length=1, max_length=200)
    details: str | None = Field(default=None, max_length=1000)
    due_date: str | None = Field(default=None, max_length=10)


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.get("/overview", summary="Teacher Daily Desk Overview & What Needs Your Attention")
def get_daily_desk_overview(
    date: str | None = Query(default=None, max_length=10),
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    return DailyDeskRepository(db).get_daily_desk_overview(
        teacher.actor_id, target_date=date
    )


@router.get("/summary", summary="Printable Teacher Daily Summary")
def get_daily_summary(
    date: str | None = Query(default=None, max_length=10),
    include_private_notes: bool = Query(default=False),
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    return DailyDeskRepository(db).get_daily_summary(
        teacher.actor_id,
        target_date=date,
        include_private_notes=include_private_notes,
    )


@router.get("/timetable", summary="List Teacher Timetable (Daily or Weekly)")
def list_teacher_timetable(
    day_of_week: int | None = Query(default=None, ge=0, le=6),
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    items = DailyDeskRepository(db).list_timetable(
        teacher.actor_id, day_of_week=day_of_week
    )
    return {"items": items, "total": len(items), "timezone": "Asia/Kathmandu"}


@router.post(
    "/timetable",
    status_code=status.HTTP_201_CREATED,
    summary="Create Timetable Entry (Overlap-Checked)",
)
def create_timetable_entry(
    payload: TimetableCreateRequest,
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    return DailyDeskRepository(db).create_timetable_entry(
        teacher_id=teacher.actor_id,
        classroom_id=payload.classroom_id,
        day_of_week=payload.day_of_week,
        start_time=payload.start_time,
        end_time=payload.end_time,
        subject=payload.subject,
        grade_level=payload.grade_level,
        room=payload.room,
        lesson_topic=payload.lesson_topic,
        status=payload.status,
    )


@router.patch("/timetable/{entry_id}", summary="Update Timetable Entry")
def update_timetable_entry(
    entry_id: str,
    payload: TimetableUpdateRequest,
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    return DailyDeskRepository(db).update_timetable_entry(
        entry_id,
        teacher_id=teacher.actor_id,
        day_of_week=payload.day_of_week,
        start_time=payload.start_time,
        end_time=payload.end_time,
        room=payload.room,
        lesson_topic=payload.lesson_topic,
        status=payload.status,
    )


@router.delete("/timetable/{entry_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete Timetable Entry")
def delete_timetable_entry(
    entry_id: str,
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> None:
    DailyDeskRepository(db).delete_timetable_entry(entry_id, teacher_id=teacher.actor_id)


@router.get("/attendance/{classroom_id}", summary="Get Classroom Attendance Sheet for Date")
def get_classroom_attendance(
    classroom_id: str,
    date: str = Query(..., min_length=10, max_length=10),
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    return DailyDeskRepository(db).get_attendance_sheet(
        classroom_id, date, teacher_id=teacher.actor_id
    )


@router.put("/attendance/{classroom_id}", summary="Save or Correct Classroom Attendance Sheet")
def save_classroom_attendance(
    classroom_id: str,
    payload: AttendanceSaveRequest,
    date: str = Query(..., min_length=10, max_length=10),
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    return DailyDeskRepository(db).save_attendance_sheet(
        classroom_id,
        date,
        teacher_id=teacher.actor_id,
        records=[r.model_dump() for r in payload.records],
        session_status=payload.session_status,
    )


@router.get("/lessons", summary="List Lesson Progress Records")
def list_lessons(
    classroom_id: str | None = Query(default=None, max_length=64),
    status_filter: str | None = Query(default=None, alias="status"),
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    items = DailyDeskRepository(db).list_lessons(
        teacher.actor_id, classroom_id=classroom_id, status=status_filter
    )
    return {"items": items, "total": len(items)}


@router.post("/lessons", status_code=status.HTTP_201_CREATED, summary="Create Lesson Progress Record")
def create_lesson(
    payload: LessonCreateRequest,
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    return DailyDeskRepository(db).create_lesson(
        teacher_id=teacher.actor_id,
        classroom_id=payload.classroom_id,
        subject=payload.subject,
        topic=payload.topic,
        learning_objective=payload.learning_objective,
        planned_date=payload.planned_date,
        status=payload.status,
        teacher_notes=payload.teacher_notes,
    )


@router.patch("/lessons/{lesson_id}", summary="Update or Reschedule Lesson Progress")
def update_lesson(
    lesson_id: str,
    payload: LessonUpdateRequest,
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    return DailyDeskRepository(db).update_lesson(
        lesson_id,
        teacher_id=teacher.actor_id,
        topic=payload.topic,
        learning_objective=payload.learning_objective,
        planned_date=payload.planned_date,
        completed_date=payload.completed_date,
        status=payload.status,
        teacher_notes=payload.teacher_notes,
    )


@router.delete("/lessons/{lesson_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete Lesson Record")
def delete_lesson(
    lesson_id: str,
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> None:
    DailyDeskRepository(db).delete_lesson(lesson_id, teacher_id=teacher.actor_id)


@router.get("/attention", summary="Explainable Student Attention Signals")
def list_student_attention_signals(
    include_dismissed: bool = Query(default=False),
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    items = DailyDeskRepository(db).get_student_attention_signals(
        teacher.actor_id, include_dismissed=include_dismissed
    )
    return {"items": items, "total": len(items)}


@router.post("/attention/action", summary="Acknowledge, Dismiss, or Create Follow-Up for Signal")
def act_on_attention_signal(
    payload: AttentionActionRequest,
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    return DailyDeskRepository(db).act_on_attention_signal(
        teacher_id=teacher.actor_id,
        student_profile_id=payload.student_profile_id,
        classroom_id=payload.classroom_id,
        signal_key=payload.signal_key,
        action=payload.action,
        note=payload.note,
        followup_title=payload.followup_title,
        followup_due_date=payload.followup_due_date,
    )


@router.get("/notes", summary="List Private Teacher Daily Notes")
def list_teacher_notes(
    date: str | None = Query(default=None, max_length=10),
    category: str | None = Query(default=None, max_length=40),
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    items = DailyDeskRepository(db).list_notes(
        teacher.actor_id, note_date=date, category=category
    )
    return {"items": items, "total": len(items)}


@router.post("/notes", status_code=status.HTTP_201_CREATED, summary="Create Private Teacher Note")
def create_teacher_note(
    payload: TeacherNoteCreateRequest,
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    return DailyDeskRepository(db).create_note(
        teacher_id=teacher.actor_id,
        content=payload.content,
        category=payload.category,
        note_date=payload.note_date,
        classroom_id=payload.classroom_id,
        student_profile_id=payload.student_profile_id,
    )


@router.delete("/notes/{note_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete Private Teacher Note")
def delete_teacher_note(
    note_id: str,
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> None:
    DailyDeskRepository(db).delete_note(note_id, teacher_id=teacher.actor_id)


@router.get("/follow-ups", summary="List Teacher Follow-Up Actions")
def list_follow_ups(
    status_filter: str | None = Query(default=None, alias="status"),
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    items = DailyDeskRepository(db).list_follow_ups(
        teacher.actor_id, status=status_filter
    )
    return {"items": items, "total": len(items)}


@router.post("/follow-ups", status_code=status.HTTP_201_CREATED, summary="Create Teacher Follow-Up Action")
def create_follow_up(
    payload: FollowUpCreateRequest,
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    return DailyDeskRepository(db).create_follow_up(
        teacher_id=teacher.actor_id,
        title=payload.title,
        details=payload.details,
        due_date=payload.due_date,
        classroom_id=payload.classroom_id,
        student_profile_id=payload.student_profile_id,
    )


@router.patch("/follow-ups/{followup_id}", summary="Update or Complete Follow-Up Action")
def update_follow_up(
    followup_id: str,
    payload: FollowUpUpdateRequest,
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    return DailyDeskRepository(db).update_follow_up(
        followup_id,
        teacher_id=teacher.actor_id,
        status=payload.status,
        title=payload.title,
        details=payload.details,
        due_date=payload.due_date,
    )
