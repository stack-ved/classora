"""Integration tests for health, system information, readiness, and error handling endpoints."""

import sys
from collections import Counter
from pathlib import Path

# Ensure backend root is on sys.path regardless of execution working directory
backend_dir = Path(__file__).resolve().parent.parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from fastapi import FastAPI
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app.core.config import Settings, settings
from app.main import app, create_app


def _collect_route_keys(application: FastAPI) -> list[tuple[str, str]]:
    """Collect (path, method) pairs across direct routes and included FastAPI routers."""
    route_keys: list[tuple[str, str]] = []
    for route in application.routes:
        if isinstance(route, APIRoute):
            for method in route.methods:
                route_keys.append((route.path, method))
        elif hasattr(route, "effective_route_contexts"):
            for ctx in route.effective_route_contexts():
                for method in ctx.methods:
                    route_keys.append((ctx.path, method))
    return route_keys


def test_root_and_versioned_health_endpoints() -> None:
    """Verify GET /health and GET /api/v1/health return consistent structured payloads."""
    expected = {
        "status": "healthy",
        "service": settings.PROJECT_NAME,
        "version": settings.VERSION,
    }
    with TestClient(app) as client:
        root_resp = client.get("/health")
        assert root_resp.status_code == 200
        assert root_resp.json() == expected

        v1_resp = client.get(f"{settings.API_V1_STR}/health")
        assert v1_resp.status_code == 200
        assert v1_resp.json() == expected


def test_system_info_endpoint_metadata() -> None:
    """Verify GET /api/v1/system/info returns safe application metadata."""
    dev_app = create_app(Settings(_env_file=None, ENVIRONMENT="development"))
    with TestClient(dev_app) as client:
        resp = client.get("/api/v1/system/info")
        assert resp.status_code == 200
        assert resp.json() == {
            "application": "NyayaMath AI",
            "version": "0.1.0",
            "environment": "development",
            "api_prefix": "/api/v1",
            "debug": True,
        }


def test_readiness_endpoint_response(tmp_path: Path) -> None:
    """Verify GET /api/v1/system/readiness reports app and active DB readiness safely."""
    dev_app = create_app(
        Settings(
            _env_file=None,
            ENVIRONMENT="development",
            SQLITE_DB_PATH=str(tmp_path / "readiness.sqlite3"),
        )
    )
    with TestClient(dev_app) as client:
        resp = client.get("/api/v1/system/readiness")
        assert resp.status_code == 200
        data = resp.json()
        assert data == {
            "status": "ready",
            "application_ready": True,
            "environment": "development",
            "version": "0.1.0",
            "checks": {
                "application": "ok",
                "configuration": "ok",
                "database": "ok",
            },
            "database": {
                "backend": "sqlite",
                "connected": True,
                "pool": None,
            },
            "external_integrations": {
                "gemini": "not_configured",
                "supabase": "not_configured",
                "database": "sqlite",
            },
        }


def test_environment_dependent_behavior() -> None:
    """Verify testing and production environments reflect safe environment-specific behavior."""
    testing_app = create_app(Settings(_env_file=None, ENVIRONMENT="testing"))
    with TestClient(testing_app) as client:
        info_resp = client.get("/api/v1/system/info")
        assert info_resp.status_code == 200
        assert info_resp.json()["environment"] == "testing"
        assert info_resp.json()["debug"] is False

        readiness_resp = client.get("/api/v1/system/readiness")
        assert readiness_resp.status_code == 200
        assert readiness_resp.json()["environment"] == "testing"
        assert readiness_resp.json()["application_ready"] is True

    prod_app = create_app(Settings(_env_file=None, ENVIRONMENT="production"))
    with TestClient(prod_app) as client:
        info_resp = client.get("/api/v1/system/info")
        assert info_resp.status_code == 200
        info_data = info_resp.json()
        assert info_data["environment"] == "production"
        assert "debug" not in info_data

        readiness_resp = client.get("/api/v1/system/readiness")
        assert readiness_resp.status_code == 200
        assert readiness_resp.json()["environment"] == "production"
        assert readiness_resp.json()["application_ready"] is True

        # Interactive docs remain disabled by default in production
        assert client.get("/docs").status_code == 404
        assert client.get("/openapi.json").status_code == 404


def test_no_credential_or_secret_leakage() -> None:
    """Verify configured secrets and sensitive keys never appear in any system or health response."""
    secrets = {
        "gemini": "super-secret-gemini-key-12345",
        "supabase_url": "https://private-project-ref.supabase.co",
        "anon": "super-secret-anon-key-67890",
        "service_role": "super-secret-service-role-key-abcde",
    }
    configured_app = create_app(
        Settings(
            _env_file=None,
            ENVIRONMENT="development",
            GEMINI_API_KEY=secrets["gemini"],
            SUPABASE_URL=secrets["supabase_url"],
            SUPABASE_ANON_KEY=secrets["anon"],
            SUPABASE_SERVICE_ROLE_KEY=secrets["service_role"],
        )
    )
    endpoints = (
        "/health",
        "/api/v1/health",
        "/api/v1/system/info",
        "/api/v1/system/readiness",
    )
    forbidden_tokens = (
        *secrets.values(),
        "GEMINI_API_KEY",
        "SUPABASE_URL",
        "SUPABASE_ANON_KEY",
        "SUPABASE_SERVICE_ROLE_KEY",
        "C:\\",
    )

    with TestClient(configured_app) as client:
        for path in endpoints:
            resp = client.get(path)
            assert resp.status_code == 200
            body = resp.text
            for token in forbidden_tokens:
                assert token not in body, f"Sensitive token '{token}' leaked in {path}"


def test_consistent_error_responses_hide_internals() -> None:
    """Verify 404 and 500 responses use ErrorResponse and do not expose internal exceptions."""
    test_app = create_app(Settings(_env_file=None, ENVIRONMENT="testing"))

    @test_app.get("/api/v1/_test_unhandled_error")
    def _boom() -> None:
        raise RuntimeError("sensitive internal failure detail")

    with TestClient(test_app, raise_server_exceptions=False) as client:
        not_found = client.get("/api/v1/does-not-exist")
        assert not_found.status_code == 404
        assert not_found.json() == {
            "error": "http_error",
            "detail": "Not Found",
        }

        internal_err = client.get("/api/v1/_test_unhandled_error")
        assert internal_err.status_code == 500
        assert internal_err.json() == {
            "error": "internal_server_error",
            "detail": "An unexpected internal error occurred.",
        }
        assert "sensitive internal failure detail" not in internal_err.text
        assert "RuntimeError" not in internal_err.text


def test_router_registration_no_duplicates() -> None:
    """Verify all health and system endpoints are registered once without duplicates."""
    counts = Counter(_collect_route_keys(app))
    expected_routes = [
        ("/health", "GET"),
        (f"{settings.API_V1_STR}/health", "GET"),
        (f"{settings.API_V1_STR}/system/info", "GET"),
        (f"{settings.API_V1_STR}/system/readiness", "GET"),
    ]
    for route_key in expected_routes:
        assert counts[route_key] == 1, f"Expected {route_key} once, found {counts[route_key]}"

    duplicates = {key: count for key, count in counts.items() if count > 1}
    assert duplicates == {}, f"Duplicate routes detected: {duplicates}"
