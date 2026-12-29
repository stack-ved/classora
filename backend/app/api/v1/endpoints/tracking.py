"""Teacher submission tracking and student progress endpoints."""

from fastapi import APIRouter, Depends, Query

from app.api.dependencies import (
    ActorContext,
    get_db_manager,
    require_student,
    require_teacher,
)
from app.persistence import DatabaseManager, TrackingRepository
from app.schemas.tracking_api import (
    AssignmentTrackingResponse,
    ClassroomOverviewResponse,
    StudentSelfProgressResponse,
    TeacherStudentProgressResponse,
    TeacherWorkbenchResponse,
)

router = APIRouter(tags=["Tracking & Progress"])


@router.get(
    "/teacher/workbench",
    response_model=TeacherWorkbenchResponse,
    summary="Get Unified Teacher Workbench & Submission Inbox",
)
def get_teacher_workbench(
    q: str | None = Query(default=None, max_length=120),
    classroom_id: str | None = Query(default=None, max_length=128),
    status_filter: str | None = Query(default=None, max_length=40),
    review_status: str | None = Query(default=None, max_length=40),
    sort: str = Query(default="newest", pattern=r"^(newest|oldest|student)$"),
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> TeacherWorkbenchResponse:
    """Return live workbench KPIs, upcoming deadlines, and filterable submission inbox."""
    repo = TrackingRepository(db)
    data = repo.get_teacher_workbench(
        teacher.actor_id,
        search=q,
        classroom_id=classroom_id,
        status_filter=status_filter,
        review_status=review_status,
        sort_by=sort,
    )
    return TeacherWorkbenchResponse.model_validate(data)


@router.get(
    "/teacher/classrooms/{classroom_id}/overview",
    response_model=ClassroomOverviewResponse,
    summary="Get Classroom Submission Overview (Owning Teacher)",
)
def get_classroom_overview(
    classroom_id: str,
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> ClassroomOverviewResponse:
    """Return real database-backed submission & review counts for a teacher's classroom."""
    repo = TrackingRepository(db)
    data = repo.get_classroom_overview(classroom_id, teacher_id=teacher.actor_id)
    return ClassroomOverviewResponse.model_validate(data)


@router.get(
    "/teacher/assignments/{assignment_id}/tracking",
    response_model=AssignmentTrackingResponse,
    summary="Get Assignment Submission Tracking Table (Owning Teacher)",
)
def get_assignment_tracking(
    assignment_id: str,
    q: str | None = Query(default=None, max_length=120),
    status_filter: str | None = Query(default=None, max_length=40),
    timeliness: str | None = Query(default=None, max_length=20),
    sort: str = Query(default="desc", pattern=r"^(asc|desc)$"),
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> AssignmentTrackingResponse:
    """Return per-student submission tracking rows with search, filter, and sort."""
    repo = TrackingRepository(db)
    data = repo.get_assignment_tracking(
        assignment_id,
        teacher_id=teacher.actor_id,
        search=q,
        status_filter=status_filter,
        timeliness=timeliness,
        sort_order=sort,
    )
    return AssignmentTrackingResponse.model_validate(data)


@router.get(
    "/teacher/students/{student_profile_id}/progress",
    response_model=TeacherStudentProgressResponse,
    summary="Get Student Progress & Assignment History (Owning Teacher)",
)
def get_teacher_student_progress(
    student_profile_id: str,
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> TeacherStudentProgressResponse:
    """Return a student's progress scoped strictly to classrooms owned by this teacher."""
    repo = TrackingRepository(db)
    data = repo.get_teacher_student_progress(
        student_profile_id,
        teacher_id=teacher.actor_id,
    )
    return TeacherStudentProgressResponse.model_validate(data)


@router.get(
    "/students/me/progress",
    response_model=StudentSelfProgressResponse,
    summary="Get My Progress Summary (Student)",
)
def get_my_student_progress(
    student: ActorContext = Depends(require_student),
    db: DatabaseManager = Depends(get_db_manager),
) -> StudentSelfProgressResponse:
    """Return student-safe progress counts without exposing provisional or unreleased marks."""
    repo = TrackingRepository(db)
    data = repo.get_student_self_progress(student.actor_id)
    return StudentSelfProgressResponse.model_validate(data)
