"""Pydantic schemas for system information, readiness, and error responses."""

from typing import Literal

from pydantic import BaseModel


class SystemInfoResponse(BaseModel):
    """Safe, non-sensitive application metadata returned by /api/v1/system/info."""

    application: str
    version: str
    environment: str
    api_prefix: str
    debug: bool | None = None


class DatabaseReadinessStatus(BaseModel):
    """Safe database readiness status without any credentials, hosts, or paths."""

    backend: Literal["sqlite", "postgres"]
    connected: bool
    pool: dict[str, int] | None = None


class ReadinessResponse(BaseModel):
    """Application readiness response distinguishing app health, DB health, and integrations."""

    status: Literal["ready", "degraded"]
    application_ready: bool
    environment: str
    version: str
    checks: dict[str, Literal["ok", "unavailable"]]
    database: DatabaseReadinessStatus | None = None
    external_integrations: dict[str, str]


class ValidationErrorDetail(BaseModel):
    """Sanitized field-level validation error detail without raw submitted input."""

    field: str
    message: str
    type: str


class ErrorResponse(BaseModel):
    """Consistent, safe API error response that hides internal stack traces."""

    error: str
    detail: str
    errors: list[ValidationErrorDetail] | None = None
