"""System information and readiness API endpoints."""

from fastapi import APIRouter, Request

from app.api.dependencies import get_db_manager
from app.core.config import Settings, settings
from app.schemas.system import (
    DatabaseReadinessStatus,
    ReadinessResponse,
    SystemInfoResponse,
)

router = APIRouter(prefix="/system", tags=["System"])


def _get_app_settings(request: Request) -> Settings:
    """Retrieve settings bound to the active FastAPI app, falling back to module settings."""
    return getattr(request.app.state, "settings", settings)


@router.get(
    "/info",
    response_model=SystemInfoResponse,
    response_model_exclude_none=True,
    summary="System information",
    description="Return safe, non-sensitive application metadata and runtime mode.",
)
def get_system_info(request: Request) -> SystemInfoResponse:
    """Return safe application metadata without exposing secrets or internal paths."""
    app_settings = _get_app_settings(request)
    return SystemInfoResponse(
        application=app_settings.PROJECT_NAME,
        version=app_settings.VERSION,
        environment=app_settings.ENVIRONMENT,
        api_prefix=app_settings.API_V1_STR,
        debug=None if app_settings.is_production else app_settings.DEBUG,
    )


@router.get(
    "/readiness",
    response_model=ReadinessResponse,
    summary="Application readiness check",
    description=(
        "Evaluate application, configuration, and active database backend readiness "
        "without exposing connection strings, credentials, or internal paths."
    ),
)
def get_readiness(request: Request) -> ReadinessResponse:
    """Return application and database readiness without leaking any secrets."""
    app_settings = _get_app_settings(request)
    db_manager = getattr(request.app.state, "db_manager", None)
    if db_manager is None:
        db_manager = get_db_manager(request)
    db_health = db_manager.check_health()
    db_ok = bool(db_health["connected"])

    return ReadinessResponse(
        status="ready" if db_ok else "degraded",
        application_ready=True,
        environment=app_settings.ENVIRONMENT,
        version=app_settings.VERSION,
        checks={
            "application": "ok",
            "configuration": "ok",
            "database": "ok" if db_ok else "unavailable",
        },
        database=DatabaseReadinessStatus(
            backend=db_health["backend"],
            connected=db_ok,
            pool=db_health["pool"],
        ),
        external_integrations={
            "gemini": "configured" if app_settings.has_gemini_config else "not_configured",
            "supabase": "configured" if app_settings.has_supabase_config else "not_configured",
            "database": db_health["backend"],
        },
    )
