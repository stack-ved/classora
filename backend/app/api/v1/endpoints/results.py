"""Student-facing released result endpoints."""

from fastapi import APIRouter, Depends

from app.api.dependencies import ActorContext, get_db_manager, require_student
from app.persistence import DatabaseManager, StudentResultRepository
from app.schemas.assignment_api import StudentResultListResponse, StudentResultResponse

router = APIRouter(prefix="/students/me/results", tags=["Student Results"])


@router.get(
    "",
    response_model=StudentResultListResponse,
    summary="List My Released Results",
)
def list_my_results(
    student: ActorContext = Depends(require_student),
    db: DatabaseManager = Depends(get_db_manager),
) -> StudentResultListResponse:
    """Return only explicitly released results belonging to the authenticated student."""
    repo = StudentResultRepository(db)
    items = repo.list_released_for_student(student.actor_id)
    return StudentResultListResponse(
        items=[StudentResultResponse.from_domain(item) for item in items],
        total=len(items),
    )


@router.get(
    "/{submission_id}",
    response_model=StudentResultResponse,
    summary="Get My Released Result",
)
def get_my_result(
    submission_id: str,
    student: ActorContext = Depends(require_student),
    db: DatabaseManager = Depends(get_db_manager),
) -> StudentResultResponse:
    """Return an explicitly released result for the student or reject if unreleased."""
    repo = StudentResultRepository(db)
    result = repo.get_released_result(submission_id, student_id=student.actor_id)
    return StudentResultResponse.from_domain(result)
