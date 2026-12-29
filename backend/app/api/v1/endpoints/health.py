"""Health check API endpoint."""

from fastapi import APIRouter, Request

from app.core.config import Settings, settings
from app.schemas.health import HealthResponse

router = APIRouter(tags=["Health"])


def _get_app_settings(request: Request) -> Settings:
    """Retrieve settings bound to the active FastAPI app, falling back to module settings."""
    return getattr(request.app.state, "settings", settings)


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Health check",
    description="Check the operational status of the service.",
)
def health_check(request: Request) -> HealthResponse:
    """Return operational status of the API service."""
    app_settings = _get_app_settings(request)
    return HealthResponse(
        status="healthy",
        service=app_settings.PROJECT_NAME,
        version=app_settings.VERSION,
    )
