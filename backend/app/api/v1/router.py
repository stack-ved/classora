"""API v1 router aggregation."""

from fastapi import APIRouter

from app.api.v1.endpoints.ai_evaluation import router as ai_evaluation_router
from app.api.v1.endpoints.assignment_reminders import (
    router as assignment_reminders_router,
)
from app.api.v1.endpoints.assignments import router as assignments_router
from app.api.v1.endpoints.auth import router as auth_router
from app.api.v1.endpoints.classrooms import router as classrooms_router
from app.api.v1.endpoints.daily_desk import router as daily_desk_router
from app.api.v1.endpoints.discussions import router as discussions_router
from app.api.v1.endpoints.guardian_notifications import (
    router as guardian_notifications_router,
)
from app.api.v1.endpoints.guardian_portal import router as guardian_portal_router
from app.api.v1.endpoints.guardian_verification import (
    router as guardian_verification_router,
)
from app.api.v1.endpoints.health import health_check, router as health_router
from app.api.v1.endpoints.portfolio_and_practicals import (
    router as portfolio_practicals_router,
)
from app.api.v1.endpoints.results import router as results_router
from app.api.v1.endpoints.reviews import router as reviews_router
from app.api.v1.endpoints.student_reports import router as student_reports_router
from app.api.v1.endpoints.submissions import router as submissions_router
from app.api.v1.endpoints.system import router as system_router
from app.api.v1.endpoints.tracking import router as tracking_router

api_router = APIRouter()
api_router.include_router(health_router)
api_router.include_router(system_router)
api_router.include_router(auth_router)
api_router.include_router(guardian_verification_router)
api_router.include_router(classrooms_router)
api_router.include_router(assignments_router)
api_router.include_router(submissions_router)
api_router.include_router(reviews_router)
api_router.include_router(results_router)
api_router.include_router(tracking_router)
api_router.include_router(portfolio_practicals_router)
api_router.include_router(daily_desk_router)
api_router.include_router(guardian_notifications_router)
api_router.include_router(guardian_portal_router)
api_router.include_router(discussions_router)
api_router.include_router(assignment_reminders_router)
api_router.include_router(ai_evaluation_router)
api_router.include_router(student_reports_router)

__all__ = ["api_router", "health_check"]

