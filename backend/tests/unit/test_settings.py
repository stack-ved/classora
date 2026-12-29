"""Unit tests for centralized application settings and environment configuration."""

import json
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

# Ensure backend root is on sys.path regardless of execution working directory
backend_dir = Path(__file__).resolve().parent.parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.core.config import Settings, settings


def test_default_settings() -> None:
    """Verify safe default configuration loads without external dependencies."""
    cfg = Settings(_env_file=None)
    assert cfg.PROJECT_NAME == "NyayaMath AI"
    assert cfg.VERSION == "0.1.0"
    assert cfg.ENVIRONMENT == "development"
    assert cfg.is_development is True
    assert cfg.is_testing is False
    assert cfg.is_production is False
    assert cfg.DEBUG is True
    assert cfg.API_V1_STR == "/api/v1"
    assert cfg.DOCS_URL == "/docs"
    assert cfg.REDOC_URL == "/redoc"
    assert cfg.OPENAPI_URL == "/openapi.json"
    assert cfg.LOG_LEVEL == "INFO"
    assert cfg.LOG_FORMAT == "text"
    assert cfg.ALLOWED_ORIGINS == ["http://localhost:5173", "http://127.0.0.1:5173"]
    assert cfg.SIGNED_URL_EXPIRY_SECONDS == 300
    assert cfg.GEMINI_API_KEY is None
    assert cfg.SUPABASE_URL is None
    assert cfg.SUPABASE_ANON_KEY is None
    assert cfg.SUPABASE_SERVICE_ROLE_KEY is None
    assert cfg.has_gemini_config is False
    assert cfg.has_supabase_config is False
    assert isinstance(settings, Settings)


def test_environment_variable_loading(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify environment variables override defaults and parse structured fields."""
    monkeypatch.setenv("PROJECT_NAME", "NyayaMath Env Test")
    monkeypatch.setenv("ENVIRONMENT", "Testing")
    monkeypatch.setenv("LOG_LEVEL", "debug")
    monkeypatch.setenv("LOG_FORMAT", "JSON")
    monkeypatch.setenv("ALLOWED_ORIGINS", "http://localhost:3000, https://app.example.com/")
    monkeypatch.setenv("SIGNED_URL_EXPIRY_SECONDS", "120")

    cfg = Settings(_env_file=None)
    assert cfg.PROJECT_NAME == "NyayaMath Env Test"
    assert cfg.ENVIRONMENT == "testing"
    assert cfg.is_testing is True
    assert cfg.DEBUG is False
    assert cfg.LOG_LEVEL == "DEBUG"
    assert cfg.LOG_FORMAT == "json"
    assert cfg.ALLOWED_ORIGINS == ["http://localhost:3000", "https://app.example.com"]
    assert cfg.SIGNED_URL_EXPIRY_SECONDS == 120


def test_development_configuration() -> None:
    """Verify development environment enables debug and API documentation by default."""
    cfg = Settings(_env_file=None, ENVIRONMENT="development")
    assert cfg.is_development is True
    assert cfg.DEBUG is True
    assert cfg.DOCS_URL == "/docs"
    assert cfg.REDOC_URL == "/redoc"
    assert cfg.OPENAPI_URL == "/openapi.json"


def test_testing_configuration() -> None:
    """Verify testing environment defaults DEBUG to False while keeping API docs available."""
    cfg = Settings(_env_file=None, ENVIRONMENT="testing")
    assert cfg.is_testing is True
    assert cfg.DEBUG is False
    assert cfg.DOCS_URL == "/docs"
    assert cfg.OPENAPI_URL == "/openapi.json"


def test_production_configuration() -> None:
    """Verify production environment disables DEBUG and API docs by default."""
    cfg = Settings(_env_file=None, ENVIRONMENT="production")
    assert cfg.is_production is True
    assert cfg.DEBUG is False
    assert cfg.DOCS_URL is None
    assert cfg.REDOC_URL is None
    assert cfg.OPENAPI_URL is None


def test_invalid_configuration_values() -> None:
    """Verify invalid environment, URLs, log levels, and unsafe production settings fail clearly."""
    with pytest.raises(ValidationError):
        Settings(_env_file=None, ENVIRONMENT="staging")

    with pytest.raises(ValidationError, match="DEBUG cannot be enabled in the production"):
        Settings(_env_file=None, ENVIRONMENT="production", DEBUG=True)

    with pytest.raises(ValidationError, match="Wildcard"):
        Settings(_env_file=None, ENVIRONMENT="production", ALLOWED_ORIGINS=["*"])

    with pytest.raises(ValidationError):
        Settings(_env_file=None, SUPABASE_URL="not-a-valid-url")

    with pytest.raises(ValidationError):
        Settings(_env_file=None, ALLOWED_ORIGINS=["ftp://invalid-origin.example.com"])

    with pytest.raises(ValidationError):
        Settings(_env_file=None, API_V1_STR="api/v1")

    with pytest.raises(ValidationError):
        Settings(_env_file=None, API_V1_STR="/api/v1/")

    with pytest.raises(ValidationError):
        Settings(_env_file=None, LOG_LEVEL="VERBOSE")

    with pytest.raises(ValidationError):
        Settings(_env_file=None, SIGNED_URL_EXPIRY_SECONDS=5)


def test_optional_integration_credentials_and_empty_strings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify empty strings map safely to None and valid optional credentials load properly."""
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("SUPABASE_URL", "   ")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "")

    empty_cfg = Settings(_env_file=None)
    assert empty_cfg.GEMINI_API_KEY is None
    assert empty_cfg.SUPABASE_URL is None
    assert empty_cfg.SUPABASE_ANON_KEY is None
    assert empty_cfg.SUPABASE_SERVICE_ROLE_KEY is None
    assert empty_cfg.has_gemini_config is False
    assert empty_cfg.has_supabase_config is False

    populated_cfg = Settings(
        _env_file=None,
        GEMINI_API_KEY="placeholder-gemini-key",
        SUPABASE_URL="https://example-project.supabase.co",
        SUPABASE_ANON_KEY="placeholder-anon-key",
        SUPABASE_SERVICE_ROLE_KEY="placeholder-service-role-key",
    )
    assert populated_cfg.has_gemini_config is True
    assert populated_cfg.has_supabase_config is True
    assert str(populated_cfg.SUPABASE_URL) == "https://example-project.supabase.co/"


def test_secrets_are_not_exposed_in_serialized_output() -> None:
    """Verify secret values are masked in repr, str, dict, and JSON serialization."""
    gemini_secret = "test-only-gemini-secret-value-999"
    anon_secret = "test-only-anon-secret-value-888"
    service_secret = "test-only-service-role-secret-777"

    cfg = Settings(
        _env_file=None,
        GEMINI_API_KEY=gemini_secret,
        SUPABASE_URL="https://example-project.supabase.co",
        SUPABASE_ANON_KEY=anon_secret,
        SUPABASE_SERVICE_ROLE_KEY=service_secret,
    )

    serialized_json = cfg.model_dump_json()
    serialized_dict = cfg.model_dump(mode="json")
    repr_output = repr(cfg)
    str_output = str(cfg)

    for raw_secret in (gemini_secret, anon_secret, service_secret):
        assert raw_secret not in serialized_json
        assert raw_secret not in json.dumps(serialized_dict)
        assert raw_secret not in repr_output
        assert raw_secret not in str_output

    assert serialized_dict["GEMINI_API_KEY"] == "**********"
    assert serialized_dict["SUPABASE_ANON_KEY"] == "**********"
    assert serialized_dict["SUPABASE_SERVICE_ROLE_KEY"] == "**********"
