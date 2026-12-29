"""Centralized FastAPI exception handlers with safe responses and lightweight logging."""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.domain.models import DomainRuleViolationError
from app.persistence.database import (
    DuplicateRecordError,
    IntegrityConstraintError,
    PersistenceError,
    RecordNotFoundError,
)
from app.schemas.system import ErrorResponse, ValidationErrorDetail

logger = logging.getLogger("nyayamath.exceptions")

_DOMAIN_ERROR_STATUS_MAP: dict[str, int] = {
    "result_not_released": 403,
    "reviewer_mismatch": 403,
    "classroom_owner_mismatch": 403,
    "notification_owner_mismatch": 403,
    "classroom_inactive": 409,
    "already_enrolled": 409,
    "duplicate_submission_id": 409,
    "duplicate_student_submission": 409,
    "invalid_status_transition": 409,
    "invalid_assignment_status_transition": 409,
    "review_not_approved": 409,
    "review_not_completed": 409,
    "review_missing": 409,
    "assignment_not_open": 409,
    "submission_past_deadline": 409,
}


def _format_validation_errors(exc: RequestValidationError) -> list[ValidationErrorDetail]:
    """Extract sanitized field-level validation details without exposing raw input values."""
    formatted: list[ValidationErrorDetail] = []
    for err in exc.errors():
        loc_parts = [str(part) for part in err.get("loc", ())]
        field_path = ".".join(loc_parts) if loc_parts else "request"
        message = str(err.get("msg", "Invalid value."))
        error_type = str(err.get("type", "validation_error"))
        formatted.append(
            ValidationErrorDetail(
                field=field_path,
                message=message,
                type=error_type,
            )
        )
    return formatted


def register_exception_handlers(application: FastAPI) -> None:
    """Register centralized HTTP, validation, and fallback exception handlers."""

    @application.exception_handler(StarletteHTTPException)
    async def http_exception_handler(
        _request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        detail = str(exc.detail) if exc.detail else "Request failed."
        payload = ErrorResponse(error="http_error", detail=detail)
        return JSONResponse(
            status_code=exc.status_code,
            content=payload.model_dump(exclude_none=True),
            headers=exc.headers,
        )

    @application.exception_handler(RequestValidationError)
    async def request_validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        field_errors = _format_validation_errors(exc)
        logger.warning(
            "Request validation failed on %s %s (%d error(s))",
            request.method,
            request.url.path,
            len(field_errors),
        )
        payload = ErrorResponse(
            error="validation_error",
            detail="Request validation failed.",
            errors=field_errors,
        )
        return JSONResponse(
            status_code=422,
            content=payload.model_dump(exclude_none=True),
        )

    @application.exception_handler(DomainRuleViolationError)
    async def domain_rule_exception_handler(
        _request: Request, exc: DomainRuleViolationError
    ) -> JSONResponse:
        status_code = _DOMAIN_ERROR_STATUS_MAP.get(exc.code, 400)
        payload = ErrorResponse(error=exc.code, detail=exc.message)
        return JSONResponse(
            status_code=status_code,
            content=payload.model_dump(exclude_none=True),
        )

    @application.exception_handler(RecordNotFoundError)
    async def record_not_found_exception_handler(
        _request: Request, exc: RecordNotFoundError
    ) -> JSONResponse:
        payload = ErrorResponse(error=exc.code, detail=exc.message)
        return JSONResponse(
            status_code=404,
            content=payload.model_dump(exclude_none=True),
        )

    @application.exception_handler(DuplicateRecordError)
    async def duplicate_record_exception_handler(
        _request: Request, exc: DuplicateRecordError
    ) -> JSONResponse:
        payload = ErrorResponse(error=exc.code, detail=exc.message)
        return JSONResponse(
            status_code=409,
            content=payload.model_dump(exclude_none=True),
        )

    @application.exception_handler(IntegrityConstraintError)
    async def integrity_constraint_exception_handler(
        _request: Request, exc: IntegrityConstraintError
    ) -> JSONResponse:
        payload = ErrorResponse(error=exc.code, detail=exc.message)
        return JSONResponse(
            status_code=409,
            content=payload.model_dump(exclude_none=True),
        )

    @application.exception_handler(PersistenceError)
    async def persistence_exception_handler(
        request: Request, exc: PersistenceError
    ) -> JSONResponse:
        logger.error(
            "Persistence error (%s) on %s %s",
            exc.code,
            request.method,
            request.url.path,
        )
        payload = ErrorResponse(
            error=exc.code,
            detail="A storage error occurred while processing the request.",
        )
        return JSONResponse(
            status_code=500,
            content=payload.model_dump(exclude_none=True),
        )

    @application.exception_handler(Exception)
    async def unhandled_exception_handler(
        request: Request, exc: Exception
    ) -> JSONResponse:
        # Log route metadata and exception internally; never log request bodies, headers, or tokens.
        logger.error(
            "Unhandled %s on %s %s",
            type(exc).__name__,
            request.method,
            request.url.path,
            exc_info=(type(exc), exc, exc.__traceback__),
        )
        payload = ErrorResponse(
            error="internal_server_error",
            detail="An unexpected internal error occurred.",
        )
        return JSONResponse(
            status_code=500,
            content=payload.model_dump(exclude_none=True),
        )
