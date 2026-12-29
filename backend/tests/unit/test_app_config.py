"""Unit tests for FastAPI application configuration, metadata, routing, and startup."""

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


def test_app_creation_and_factory() -> None:
    """Verify default app instance and create_app factory behavior."""
    assert isinstance(app, FastAPI)

    custom_settings = Settings(
        PROJECT_NAME="NyayaMath AI Test",
        VERSION="0.0.1-test",
        DOCS_URL=None,
        REDOC_URL=None,
        OPENAPI_URL=None,
    )
    custom_app = create_app(custom_settings)
    assert isinstance(custom_app, FastAPI)
    assert custom_app.title == "NyayaMath AI Test"
    assert custom_app.version == "0.0.1-test"
    assert custom_app.docs_url is None
    assert custom_app.redoc_url is None
    assert custom_app.openapi_url is None


def test_app_metadata_matches_settings() -> None:
    """Verify FastAPI application metadata and documentation URLs match settings."""
    assert app.title == settings.PROJECT_NAME
    assert app.description == settings.DESCRIPTION
    assert app.version == settings.VERSION
    assert app.debug == settings.DEBUG
    assert app.docs_url == settings.DOCS_URL
    assert app.redoc_url == settings.REDOC_URL
    assert app.openapi_url == settings.OPENAPI_URL


def _collect_api_route_keys(application: FastAPI) -> list[tuple[str, str]]:
    """Collect (path, method) pairs for all direct and included FastAPI routes."""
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


def test_api_router_registration_no_duplicates() -> None:
    """Verify health routes are registered under root and /api/v1 without duplicate routes."""
    counts = Counter(_collect_api_route_keys(app))
    assert counts[("/health", "GET")] == 1
    assert counts[(f"{settings.API_V1_STR}/health", "GET")] == 1

    duplicates = {key: count for key, count in counts.items() if count > 1}
    assert duplicates == {}, f"Duplicate routes detected: {duplicates}"


def test_api_documentation_endpoints() -> None:
    """Verify OpenAPI schema, Swagger UI, and ReDoc endpoints are served."""
    with TestClient(app) as client:
        openapi_resp = client.get("/openapi.json")
        assert openapi_resp.status_code == 200
        schema = openapi_resp.json()
        assert schema["info"]["title"] == settings.PROJECT_NAME
        assert schema["info"]["version"] == settings.VERSION
        assert schema["info"]["description"] == settings.DESCRIPTION
        assert "/health" in schema["paths"]
        assert f"{settings.API_V1_STR}/health" in schema["paths"]

        docs_resp = client.get("/docs")
        assert docs_resp.status_code == 200

        redoc_resp = client.get("/redoc")
        assert redoc_resp.status_code == 200


def test_app_startup_and_health_compatibility() -> None:
    """Verify application starts up cleanly via TestClient context and serves health endpoints."""
    expected_payload = {
        "status": "healthy",
        "service": settings.PROJECT_NAME,
        "version": settings.VERSION,
    }
    with TestClient(app) as client:
        root_resp = client.get("/health")
        assert root_resp.status_code == 200
        assert root_resp.json() == expected_payload

        v1_resp = client.get(f"{settings.API_V1_STR}/health")
        assert v1_resp.status_code == 200
        assert v1_resp.json() == expected_payload
