"""Integration tests for centralized HTTP, validation, and unhandled exception handling."""

import logging
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

# Ensure backend root is on sys.path regardless of execution working directory
backend_dir = Path(__file__).resolve().parent.parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.core.config import Settings
from app.main import app, create_app
from app.schemas import MathSubmission


def _make_test_app():
    """Build an isolated FastAPI app with temporary routes for exercising exception handlers."""
    test_app = create_app(Settings(_env_file=None, ENVIRONMENT="testing"))

    @test_app.get("/api/v1/_test/forbidden")
    def _forbidden() -> None:
        raise HTTPException(
            status_code=403,
            detail="Access denied.",
            headers={"X-Custom-Reason": "role-mismatch"},
        )

    @test_app.get("/api/v1/_test/bad-request")
    def _bad_request() -> None:
        raise HTTPException(status_code=400, detail="Malformed request.")

    @test_app.post("/api/v1/_test/validate")
    def _validate(payload: MathSubmission) -> dict[str, str]:
        return {"submission_id": payload.submission_id}

    @test_app.get("/api/v1/_test/crash")
    def _crash() -> None:
        raise RuntimeError("secret-db-connection-string-leaked-in-exception")

    return test_app


def test_http_404_handling() -> None:
    """Verify unknown routes return HTTP 404 with standardized ErrorResponse JSON."""
    with TestClient(app) as client:
        resp = client.get("/api/v1/nonexistent-endpoint")
        assert resp.status_code == 404
        assert resp.json() == {
            "error": "http_error",
            "detail": "Not Found",
        }


def test_http_status_and_header_preservation() -> None:
    """Verify HTTPException status codes, headers, and 405 Method Not Allowed are preserved."""
    test_app = _make_test_app()
    with TestClient(test_app) as client:
        resp_403 = client.get("/api/v1/_test/forbidden")
        assert resp_403.status_code == 403
        assert resp_403.headers.get("X-Custom-Reason") == "role-mismatch"
        assert resp_403.json() == {
            "error": "http_error",
            "detail": "Access denied.",
        }

        resp_400 = client.get("/api/v1/_test/bad-request")
        assert resp_400.status_code == 400
        assert resp_400.json() == {
            "error": "http_error",
            "detail": "Malformed request.",
        }

        resp_405 = client.post("/health")
        assert resp_405.status_code == 405
        assert resp_405.json()["error"] == "http_error"


def test_request_validation_error_422_and_no_sensitive_input_leakage() -> None:
    """Verify 422 returns field-level details and never echoes sensitive submitted values."""
    test_app = _make_test_app()
    sensitive_value = "PRIVATE-STUDENT-TOKEN-OR-ANSWER-99999"

    with TestClient(test_app) as client:
        resp = client.post(
            "/api/v1/_test/validate",
            json={
                "submission_id": "invalid id with spaces!",
                "question_id": "q_1",
                "source": "not_a_real_source",
                "student_answer": sensitive_value,
                "secret_token": sensitive_value,
            },
        )
        assert resp.status_code == 422
        data = resp.json()
        assert data["error"] == "validation_error"
        assert data["detail"] == "Request validation failed."
        assert isinstance(data["errors"], list)
        assert len(data["errors"]) >= 2

        fields = {item["field"] for item in data["errors"]}
        assert "body.submission_id" in fields
        assert "body.source" in fields
        for item in data["errors"]:
            assert set(item.keys()) == {"field", "message", "type"}

        # Ensure raw submitted sensitive values are never echoed back
        assert sensitive_value not in resp.text
        assert "invalid id with spaces!" not in resp.text


def test_unhandled_exception_500_safe_response_and_internal_logging(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Verify unexpected exceptions return safe 500 JSON, hide tracebacks, and log internally."""
    test_app = _make_test_app()
    auth_token = "Bearer super-secret-jwt-token-do-not-log"

    with caplog.at_level(logging.ERROR, logger="nyayamath.exceptions"):
        with TestClient(test_app, raise_server_exceptions=False) as client:
            resp = client.get(
                "/api/v1/_test/crash",
                headers={"Authorization": auth_token},
            )

    assert resp.status_code == 500
    assert resp.json() == {
        "error": "internal_server_error",
        "detail": "An unexpected internal error occurred.",
    }
    assert "Traceback" not in resp.text
    assert "RuntimeError" not in resp.text
    assert "secret-db-connection-string-leaked-in-exception" not in resp.text

    # Verify internal logging recorded the failure without logging headers or tokens
    assert any(
        "Unhandled RuntimeError on GET /api/v1/_test/crash" in record.getMessage()
        for record in caplog.records
    )
    assert all(auth_token not in record.getMessage() for record in caplog.records)


def test_existing_health_and_system_endpoints_unaffected() -> None:
    """Verify all existing health and system endpoints continue returning HTTP 200."""
    with TestClient(app) as client:
        for path in (
            "/health",
            "/api/v1/health",
            "/api/v1/system/info",
            "/api/v1/system/readiness",
        ):
            resp = client.get(path)
            assert resp.status_code == 200
