"""Main FastAPI application entry point for NyayaMath AI."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import logging
import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.ai_evaluation.worker import AIEvaluationWorker
from app.api.v1.router import api_router, health_check
from app.core.config import Settings, settings
from app.core.exceptions import register_exception_handlers
from app.integrations.email_delivery import RealEmailDeliveryService
from app.persistence.assignment_reminder_service import AssignmentReminderService
from app.persistence.database import DatabaseManager
from app.persistence.document_storage import LocalDocumentStorage
from app.schemas import HealthResponse

logger = logging.getLogger("nyayamath.lifespan")

OPENAPI_TAGS = [
    {
        "name": "Health",
        "description": "Operational health checks for the NyayaMath AI backend.",
    },
    {
        "name": "System",
        "description": "Safe system metadata and application readiness checks.",
    },
    {
        "name": "Classrooms",
        "description": "Permanent student identity, teacher classrooms, invitation links, and rosters.",
    },
    {
        "name": "Assignments",
        "description": "Teacher assignment creation, availability, and retrieval.",
    },
    {
        "name": "Submissions",
        "description": "Student document upload, validation, and submission retrieval.",
    },
    {
        "name": "Teacher Review",
        "description": "Teacher review queue, OCR corrections, approval, and explicit result release.",
    },
    {
        "name": "Student Results",
        "description": "Student-facing access strictly limited to teacher-released results.",
    },
    {
        "name": "Tracking & Progress",
        "description": "Classroom submission overviews, assignment tracking tables, and student progress history.",
    },
]


def create_app(app_settings: Settings = settings) -> FastAPI:
    """Create and configure the FastAPI application instance."""

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        if (
            app_settings.resolved_database_backend == "postgres"
            and app_settings.DATABASE_URL is not None
        ):
            db_manager = DatabaseManager.from_settings(app_settings)
            application.state.db_manager = db_manager
            try:
                db_manager.open()
            except Exception:
                # Never log DATABASE_URL or credentials; readiness reports database unavailable.
                logger.warning("PostgreSQL pool initialization deferred or unavailable at startup.")

        is_serverless = bool(os.environ.get("VERCEL"))

        scheduler_task: asyncio.Task[None] | None = None
        if (
            app_settings.REMINDER_SCHEDULER_ENABLED
            and app_settings.ENVIRONMENT != "testing"
            and not is_serverless
        ):
            db_for_sched: DatabaseManager | None = getattr(application.state, "db_manager", None)
            if db_for_sched is None:
                db_for_sched = DatabaseManager.from_settings(app_settings)
                db_for_sched.initialize_schema()
                application.state.db_manager = db_for_sched
            try:
                AssignmentReminderService(db_for_sched).recover_stale_processing()
            except Exception:
                logger.warning("Deferred reminder recovery at startup.")

            async def _reminder_loop() -> None:
                svc = AssignmentReminderService(db_for_sched)
                email_svc = RealEmailDeliveryService(app_settings)
                interval = max(5, int(app_settings.REMINDER_SCHEDULER_INTERVAL_SECONDS))
                while True:
                    try:
                        await asyncio.to_thread(
                            svc.process_due_reminders, email_service=email_svc
                        )
                    except asyncio.CancelledError:
                        raise
                    except Exception:
                        logger.warning("Background reminder tick encountered an error.")
                    await asyncio.sleep(interval)

            scheduler_task = asyncio.create_task(_reminder_loop())

        ai_worker_task: asyncio.Task[None] | None = None
        if (
            app_settings.ENABLE_AI_EVALUATION_ENGINE
            and app_settings.ENVIRONMENT != "testing"
            and not is_serverless
        ):
            db_for_ai: DatabaseManager | None = getattr(application.state, "db_manager", None)
            if db_for_ai is None:
                db_for_ai = DatabaseManager.from_settings(app_settings)
                db_for_ai.initialize_schema()
                application.state.db_manager = db_for_ai
            storage_for_ai: LocalDocumentStorage | None = getattr(
                application.state, "document_storage", None
            )
            if storage_for_ai is None:
                storage_for_ai = LocalDocumentStorage.from_settings(app_settings)
                application.state.document_storage = storage_for_ai

            ai_worker = AIEvaluationWorker(db_for_ai, storage_for_ai, app_settings)
            try:
                ai_worker.recover_interrupted_jobs()
            except Exception:
                logger.warning("Deferred AI evaluation job crash recovery at startup.")

            async def _ai_eval_loop() -> None:
                interval = max(2, int(app_settings.AI_EVALUATION_WORKER_INTERVAL_SECONDS))
                while True:
                    try:
                        await asyncio.to_thread(ai_worker.process_one_job)
                    except asyncio.CancelledError:
                        raise
                    except Exception:
                        logger.warning("Background AI evaluation worker tick encountered an error.")
                    await asyncio.sleep(interval)

            ai_worker_task = asyncio.create_task(_ai_eval_loop())

        try:
            yield
        finally:
            if ai_worker_task is not None:
                ai_worker_task.cancel()
                try:
                    await ai_worker_task
                except asyncio.CancelledError:
                    pass
            if scheduler_task is not None:
                scheduler_task.cancel()
                try:
                    await scheduler_task
                except asyncio.CancelledError:
                    pass
            db_manager = getattr(application.state, "db_manager", None)
            if db_manager is not None:
                db_manager.close()

    application = FastAPI(
        title=app_settings.PROJECT_NAME,
        description=app_settings.DESCRIPTION,
        version=app_settings.VERSION,
        debug=app_settings.DEBUG,
        docs_url=app_settings.DOCS_URL,
        redoc_url=app_settings.REDOC_URL,
        openapi_url=app_settings.OPENAPI_URL,
        openapi_tags=OPENAPI_TAGS,
        lifespan=lifespan,
    )
    application.state.settings = app_settings

    if app_settings.ALLOWED_ORIGINS:
        application.add_middleware(
            CORSMiddleware,
            allow_origins=app_settings.ALLOWED_ORIGINS,
            allow_credentials=False,
            allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
            allow_headers=["*"],
        )

    register_exception_handlers(application)

    # Root-level health check endpoint
    application.add_api_route(
        "/health",
        endpoint=health_check,
        methods=["GET"],
        response_model=HealthResponse,
        summary="Root Health Check",
        description="Check the operational status of the service at the root path.",
        tags=["Health"],
    )

    # Versioned API routes (/api/v1)
    application.include_router(api_router, prefix=app_settings.API_V1_STR)

    return application


app = create_app()

