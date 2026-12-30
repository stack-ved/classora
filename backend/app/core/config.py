"""Centralized, environment-based application configuration for NyayaMath AI."""

import json
import os
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from pydantic import AnyHttpUrl, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_ENV_FILE = BACKEND_ROOT / ".env"

EnvironmentType = Literal["development", "testing", "production"]
DatabaseBackendType = Literal["auto", "sqlite", "postgres"]
LogLevelType = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
LogFormatType = Literal["text", "json"]


class Settings(BaseSettings):
    """Application settings with validation and safe defaults."""

    model_config = SettingsConfigDict(
        env_file=DEFAULT_ENV_FILE,
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    # ------------------------------------------------------------------
    # Application Metadata
    # ------------------------------------------------------------------
    PROJECT_NAME: str = "NyayaMath AI"
    VERSION: str = "0.1.0"
    DESCRIPTION: str = (
        "AI-assisted mathematics examination grading platform providing "
        "mathematical verification, evidence-linked marking, and teacher-controlled final results."
    )

    # ------------------------------------------------------------------
    # Environment Selection & Debug Configuration
    # ------------------------------------------------------------------
    ENVIRONMENT: EnvironmentType = "development"
    DEBUG: bool = True

    # ------------------------------------------------------------------
    # API Configuration
    # ------------------------------------------------------------------
    API_V1_STR: str = "/api/v1"
    DOCS_URL: str | None = "/docs"
    REDOC_URL: str | None = "/redoc"
    OPENAPI_URL: str | None = "/openapi.json"

    # ------------------------------------------------------------------
    # Logging Configuration
    # ------------------------------------------------------------------
    LOG_LEVEL: LogLevelType = "INFO"
    LOG_FORMAT: LogFormatType = "text"

    # ------------------------------------------------------------------
    # Security Configuration
    # ------------------------------------------------------------------
    ALLOWED_ORIGINS: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )
    SIGNED_URL_EXPIRY_SECONDS: int = Field(default=300, ge=30, le=3600)
    # Development-only identity headers (disabled by default; strictly forbidden in production)
    ENABLE_DEV_IDENTITY_HEADERS: bool = False

    # ------------------------------------------------------------------
    # Document Upload Validation Configuration
    # ------------------------------------------------------------------
    MAX_UPLOAD_FILE_SIZE_BYTES: int = Field(
        default=10 * 1024 * 1024, ge=1024, le=50 * 1024 * 1024
    )
    MAX_PDF_PAGES: int = Field(default=20, ge=1, le=200)
    MAX_IMAGE_WIDTH: int = Field(default=10_000, ge=1, le=20_000)
    MAX_IMAGE_HEIGHT: int = Field(default=10_000, ge=1, le=20_000)
    MAX_IMAGE_PIXELS: int = Field(default=50_000_000, ge=1, le=100_000_000)
    PDF_RENDER_DPI: int = Field(default=150, ge=72, le=300)
    MAX_PDF_RENDER_DPI: int = Field(default=300, ge=72, le=600)
    PREPROCESS_CONTRAST_FACTOR: float = Field(default=1.15, ge=1.0, le=2.0)
    PREPROCESS_ENABLE_DENOISE: bool = False
    PREPROCESS_ENABLE_THRESHOLD: bool = False
    PREPROCESS_THRESHOLD_VALUE: int = Field(default=180, ge=1, le=254)
    QUALITY_MIN_CONTENT_RATIO: float = Field(default=0.005, ge=0.0, le=0.5)
    QUALITY_MIN_CONTRAST_STD: float = Field(default=15.0, ge=1.0, le=100.0)
    QUALITY_MIN_BRIGHTNESS: float = Field(default=60.0, ge=0.0, le=127.0)
    QUALITY_MAX_BRIGHTNESS: float = Field(default=248.0, ge=128.0, le=255.0)
    QUALITY_MIN_EDGE_INTENSITY: float = Field(default=6.0, ge=0.5, le=100.0)

    # ------------------------------------------------------------------
    # Dual Database & Local Document Storage Configuration
    # SQLite remains the default. PostgreSQL activates only when DATABASE_URL
    # is explicitly configured (and DATABASE_BACKEND != 'sqlite').
    # ------------------------------------------------------------------
    DATABASE_BACKEND: DatabaseBackendType = "auto"
    DATABASE_URL: SecretStr | None = None
    DB_POOL_MIN_SIZE: int = Field(default=1, ge=1, le=20)
    DB_POOL_MAX_SIZE: int = Field(default=5, ge=1, le=50)
    DB_CONNECT_TIMEOUT_SECONDS: float = Field(default=10.0, ge=1.0, le=60.0)
    SQLITE_DB_PATH: str = Field(
        default="nyayamath.sqlite3", min_length=1, max_length=500
    )
    DOCUMENT_STORAGE_PATH: str = Field(
        default="storage/documents", min_length=1, max_length=500
    )

    # ------------------------------------------------------------------
    # Future Integration Configuration (Optional — Not Active Yet)
    # ------------------------------------------------------------------
    GEMINI_API_KEY: SecretStr | None = None
    GEMINI_API_BASE_URL: AnyHttpUrl = Field(
        default="https://generativelanguage.googleapis.com/v1beta"
    )
    GEMINI_OCR_MODEL: str = Field(
        default="gemini-3.1-flash-lite", min_length=1, max_length=128
    )
    GEMINI_TIMEOUT_SECONDS: float = Field(default=30.0, ge=1.0, le=120.0)
    SUPABASE_URL: AnyHttpUrl | None = None
    SUPABASE_ANON_KEY: SecretStr | None = None
    SUPABASE_SERVICE_ROLE_KEY: SecretStr | None = None
    SUPABASE_JWT_AUDIENCE: str = Field(default="authenticated", min_length=1, max_length=128)
    SUPABASE_JWKS_CACHE_TTL_SECONDS: int = Field(default=600, ge=30, le=86400)
    SUPABASE_JWKS_TIMEOUT_SECONDS: float = Field(default=10.0, ge=1.0, le=30.0)

    # ------------------------------------------------------------------
    # Guardian Email Verification & Real Email Delivery (EmailJS / Resend / SMTP)
    # ------------------------------------------------------------------
    FRONTEND_BASE_URL: str = Field(default="http://localhost:5173", min_length=1, max_length=500)
    EMAIL_PROVIDER: Literal["auto", "emailjs", "resend", "smtp"] = "auto"
    EMAILJS_SERVICE_ID: str | None = None
    EMAILJS_TEMPLATE_ID: str | None = None
    EMAILJS_PUBLIC_KEY: str | None = None
    EMAILJS_PRIVATE_KEY: SecretStr | None = None
    EMAILJS_REMINDER_TEMPLATE_ID: str | None = None
    EMAILJS_API_URL: str = Field(
        default="https://api.emailjs.com/api/v1.0/email/send",
        min_length=1,
        max_length=500,
    )
    EMAILJS_TIMEOUT_SECONDS: float = Field(default=15.0, ge=1.0, le=60.0)
    EMAILJS_MIN_INTERVAL_SECONDS: float = Field(default=1.0, ge=0.0, le=10.0)
    REMINDER_SCHEDULER_ENABLED: bool = True
    REMINDER_SCHEDULER_INTERVAL_SECONDS: int = Field(default=60, ge=5, le=3600)

    # ------------------------------------------------------------------
    # Isolated AI Evaluation Engine (Disabled by Default — Feature Flagged)
    # ------------------------------------------------------------------
    ENABLE_AI_EVALUATION_ENGINE: bool = False
    AI_EVALUATION_MODEL: str = Field(
        default="gemini-3.1-flash-lite", min_length=1, max_length=128
    )
    AI_EVALUATION_TIMEOUT_SECONDS: float = Field(default=45.0, ge=5.0, le=180.0)
    AI_EVALUATION_WORKER_INTERVAL_SECONDS: int = Field(default=10, ge=2, le=300)
    AI_EVALUATION_MAX_RETRIES: int = Field(default=3, ge=1, le=10)
    SMTP_HOST: str | None = None
    SMTP_PORT: int = Field(default=587, ge=1, le=65535)
    SMTP_USERNAME: str | None = None
    SMTP_PASSWORD: SecretStr | None = None
    SMTP_FROM_EMAIL: str | None = None
    SMTP_USE_TLS: bool = True
    SMTP_TIMEOUT_SECONDS: float = Field(default=15.0, ge=1.0, le=60.0)
    RESEND_API_KEY: SecretStr | None = None
    GUARDIAN_VERIFICATION_EXPIRY_HOURS: int = Field(default=24, ge=1, le=72)
    GUARDIAN_VERIFICATION_MAX_RESENDS_PER_HOUR: int = Field(default=5, ge=1, le=50)
    GUARDIAN_VERIFICATION_RESEND_COOLDOWN_SECONDS: int = Field(default=0, ge=0, le=3600)

    # ------------------------------------------------------------------
    # Official WhatsApp Business Platform Cloud API & Webhooks
    # ------------------------------------------------------------------
    WHATSAPP_ENABLED: bool = False
    WHATSAPP_ACCESS_TOKEN: SecretStr | None = None
    WHATSAPP_PHONE_NUMBER_ID: str | None = None
    WHATSAPP_BUSINESS_ACCOUNT_ID: str | None = None
    WHATSAPP_API_VERSION: str = Field(default="v21.0", min_length=2, max_length=16)
    WHATSAPP_TEST_RECIPIENT: str | None = None
    WHATSAPP_ASSIGNMENT_TEMPLATE_NAME: str | None = None
    WHATSAPP_TEMPLATE_LANGUAGE: str = Field(default="en_US", min_length=2, max_length=16)
    WHATSAPP_TIMEOUT_SECONDS: float = Field(default=15.0, ge=1.0, le=60.0)
    WHATSAPP_WEBHOOK_VERIFY_TOKEN: SecretStr | None = None
    WHATSAPP_APP_SECRET: SecretStr | None = None
    RESEND_WEBHOOK_SECRET: SecretStr | None = None

    # ------------------------------------------------------------------
    # Field Validators
    # ------------------------------------------------------------------
    @field_validator("ENVIRONMENT", mode="before")
    @classmethod
    def _normalize_environment(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("LOG_LEVEL", mode="before")
    @classmethod
    def _normalize_log_level(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().upper()
        return value

    @field_validator("LOG_FORMAT", mode="before")
    @classmethod
    def _normalize_log_format(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("API_V1_STR")
    @classmethod
    def _validate_api_prefix(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned.startswith("/"):
            raise ValueError("API_V1_STR must start with '/'.")
        if len(cleaned) > 1 and cleaned.endswith("/"):
            raise ValueError("API_V1_STR must not end with a trailing '/'.")
        return cleaned

    @field_validator("DATABASE_BACKEND", "EMAIL_PROVIDER", mode="before")
    @classmethod
    def _normalize_database_backend(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator(
        "DOCS_URL",
        "REDOC_URL",
        "OPENAPI_URL",
        "DATABASE_URL",
        "GEMINI_API_KEY",
        "SUPABASE_URL",
        "SUPABASE_ANON_KEY",
        "SUPABASE_SERVICE_ROLE_KEY",
        "SMTP_HOST",
        "SMTP_USERNAME",
        "SMTP_PASSWORD",
        "SMTP_FROM_EMAIL",
        "RESEND_API_KEY",
        "EMAILJS_SERVICE_ID",
        "EMAILJS_TEMPLATE_ID",
        "EMAILJS_PUBLIC_KEY",
        "EMAILJS_PRIVATE_KEY",
        "EMAILJS_REMINDER_TEMPLATE_ID",
        "WHATSAPP_ACCESS_TOKEN",
        "WHATSAPP_PHONE_NUMBER_ID",
        "WHATSAPP_BUSINESS_ACCOUNT_ID",
        "WHATSAPP_TEST_RECIPIENT",
        "WHATSAPP_ASSIGNMENT_TEMPLATE_NAME",
        "WHATSAPP_WEBHOOK_VERIFY_TOKEN",
        "WHATSAPP_APP_SECRET",
        "RESEND_WEBHOOK_SECRET",
        mode="before",
    )
    @classmethod
    def _empty_str_to_none(cls, value: Any) -> Any:
        if isinstance(value, str) and value.strip() == "":
            return None
        return value

    @field_validator("DATABASE_URL")
    @classmethod
    def _validate_database_url(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None:
            return None
        raw = value.get_secret_value().strip()
        parsed = urlparse(raw)
        if parsed.scheme not in ("postgresql", "postgres") or not parsed.hostname:
            raise ValueError(
                "DATABASE_URL must be a valid postgresql:// or postgres:// connection URL."
            )
        return SecretStr(raw)

    @field_validator("ALLOWED_ORIGINS", mode="before")
    @classmethod
    def _parse_allowed_origins(cls, value: Any) -> Any:
        if isinstance(value, str):
            raw = value.strip()
            if not raw:
                return []
            if raw.startswith("["):
                parsed = json.loads(raw)
                if not isinstance(parsed, list):
                    raise ValueError("ALLOWED_ORIGINS JSON value must be a list.")
                return [str(item).strip() for item in parsed if str(item).strip()]
            return [origin.strip() for origin in raw.split(",") if origin.strip()]
        return value

    @field_validator("ALLOWED_ORIGINS")
    @classmethod
    def _validate_allowed_origins(cls, origins: list[str]) -> list[str]:
        validated: list[str] = []
        for origin in origins:
            if origin == "*":
                validated.append(origin)
                continue
            parsed = urlparse(origin)
            if parsed.scheme not in ("http", "https") or not parsed.netloc:
                raise ValueError(
                    f"Invalid origin '{origin}'. Origins must be valid http:// or https:// URLs."
                )
            validated.append(origin.rstrip("/"))
        return validated

    # ------------------------------------------------------------------
    # Cross-Field / Environment-Aware Validation
    # ------------------------------------------------------------------
    @model_validator(mode="after")
    def _apply_environment_rules(self) -> "Settings":
        # Support Vercel's Supabase integration env vars (POSTGRES_URL / POSTGRES_URL_NON_POOLING)
        if self.DATABASE_URL is None:
            fallback_pg = (
                os.environ.get("POSTGRES_URL")
                or os.environ.get("POSTGRES_URL_NON_POOLING")
                or ""
            ).strip()
            if fallback_pg:
                parsed = urlparse(fallback_pg)
                if parsed.scheme in ("postgresql", "postgres") and parsed.hostname:
                    # Strip non-libpq query params added by Vercel/Prisma (e.g. supa, pgbouncer)
                    filtered_qs = [
                        (k, v)
                        for k, v in parse_qsl(parsed.query, keep_blank_values=True)
                        if k.lower() not in {"supa", "pgbouncer", "connection_limit", "pool_timeout"}
                    ]
                    clean_url = urlunparse(parsed._replace(query=urlencode(filtered_qs)))
                    self.DATABASE_URL = SecretStr(clean_url)

        # Vercel serverless functions have a read-only filesystem outside /tmp
        if os.environ.get("VERCEL"):
            if self.DOCUMENT_STORAGE_PATH == "storage/documents":
                self.DOCUMENT_STORAGE_PATH = "/tmp/classora_storage/documents"
            if self.SQLITE_DB_PATH == "nyayamath.sqlite3":
                self.SQLITE_DB_PATH = "/tmp/nyayamath.sqlite3"

        # Ensure FRONTEND_BASE_URL origin is always permitted by CORS
        if self.FRONTEND_BASE_URL:
            parsed_fe = urlparse(self.FRONTEND_BASE_URL.strip())
            if parsed_fe.scheme in ("http", "https") and parsed_fe.netloc:
                fe_origin = f"{parsed_fe.scheme}://{parsed_fe.netloc}"
                if fe_origin not in self.ALLOWED_ORIGINS and "*" not in self.ALLOWED_ORIGINS:
                    self.ALLOWED_ORIGINS = [*self.ALLOWED_ORIGINS, fe_origin]

        if self.ENVIRONMENT == "production":
            if "DEBUG" in self.model_fields_set and self.DEBUG:
                raise ValueError("DEBUG cannot be enabled in the production environment.")
            self.DEBUG = False

            if "DOCS_URL" not in self.model_fields_set:
                self.DOCS_URL = None
            if "REDOC_URL" not in self.model_fields_set:
                self.REDOC_URL = None
            if "OPENAPI_URL" not in self.model_fields_set:
                self.OPENAPI_URL = None

            if "*" in self.ALLOWED_ORIGINS:
                raise ValueError(
                    "Wildcard '*' in ALLOWED_ORIGINS is not permitted in production."
                )
            if self.ENABLE_DEV_IDENTITY_HEADERS:
                raise ValueError(
                    "ENABLE_DEV_IDENTITY_HEADERS cannot be enabled in the production environment."
                )
        elif self.ENVIRONMENT == "testing":
            if "DEBUG" not in self.model_fields_set:
                self.DEBUG = False

        if self.DB_POOL_MIN_SIZE > self.DB_POOL_MAX_SIZE:
            raise ValueError("DB_POOL_MIN_SIZE cannot exceed DB_POOL_MAX_SIZE.")
        if self.DATABASE_BACKEND == "postgres" and self.DATABASE_URL is None:
            raise ValueError(
                "DATABASE_URL is required when DATABASE_BACKEND is set to 'postgres'."
            )

        return self

    # ------------------------------------------------------------------
    # Convenience Properties
    # ------------------------------------------------------------------
    @property
    def is_development(self) -> bool:
        return self.ENVIRONMENT == "development"

    @property
    def is_testing(self) -> bool:
        return self.ENVIRONMENT == "testing"

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT == "production"

    @property
    def has_gemini_config(self) -> bool:
        return self.GEMINI_API_KEY is not None

    @property
    def has_supabase_config(self) -> bool:
        return (
            self.SUPABASE_URL is not None
            and self.SUPABASE_ANON_KEY is not None
            and self.SUPABASE_SERVICE_ROLE_KEY is not None
        )

    @property
    def has_supabase_jwt_config(self) -> bool:
        return self.SUPABASE_URL is not None

    @property
    def supabase_issuer(self) -> str | None:
        if self.SUPABASE_URL is None:
            return None
        return f"{str(self.SUPABASE_URL).rstrip('/')}/auth/v1"

    @property
    def supabase_jwks_url(self) -> str | None:
        issuer = self.supabase_issuer
        if issuer is None:
            return None
        return f"{issuer}/.well-known/jwks.json"

    @property
    def has_postgres_config(self) -> bool:
        return self.DATABASE_URL is not None

    @property
    def resolved_database_backend(self) -> Literal["sqlite", "postgres"]:
        if self.DATABASE_BACKEND == "sqlite":
            return "sqlite"
        if self.DATABASE_BACKEND == "postgres":
            return "postgres"
        return "postgres" if self.DATABASE_URL is not None else "sqlite"


settings = Settings()
