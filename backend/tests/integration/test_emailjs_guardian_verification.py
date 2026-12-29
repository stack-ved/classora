"""Comprehensive tests for EmailJS integration with Classora's Guardian Email Verification.

Covers all required scenarios with mocked EmailJS HTTPX calls:
1. Valid EmailJS request (HTTP 200 -> ACCEPTED, not false inbox delivery).
2. Exact service_id, template_id, user_id, and accessToken in JSON payload.
3. Exact template_params: guardian_name, guardian_email, verification_link.
4. Missing EMAILJS_PRIVATE_KEY -> NOT_CONFIGURED (no HTTP call, no Resend fallback).
5. HTTP 403 / 400 / 422 responses -> FAILED without leaking secrets or recipient info.
6. Request timeout -> FAILED without automatic Resend fallback (prevents duplicates).
7. Invalid recipient email -> FAILED without HTTP call.
8. Existing 24-hour token expiry and single-use validation preserved end-to-end.
9. No false guardian verification after EmailJS acceptance OR failure.
10. No credentials, verification tokens, or raw recipient emails in logs.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import logging
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient
import httpx
import pytest

from app.core.config import Settings
from app.integrations.email_delivery import RealEmailDeliveryService
from app.main import create_app


def _h(actor_id: str, role: str) -> dict[str, str]:
    return {"X-Dev-Actor-Id": actor_id, "X-Dev-Actor-Role": role}


def _emailjs_settings(
    tmp_path: Path | None = None,
    *,
    private_key: str | None = "test_emailjs_priv_secret_999",
    resend_key: str | None = "re_should_never_be_called",
) -> Settings:
    kwargs: dict[str, Any] = {
        "ENVIRONMENT": "development",
        "ENABLE_DEV_IDENTITY_HEADERS": True,
        "FRONTEND_BASE_URL": "http://localhost:5173",
        "EMAIL_PROVIDER": "emailjs",
        "EMAILJS_SERVICE_ID": "service_9fmx9vb",
        "EMAILJS_TEMPLATE_ID": "template_25aw64h",
        "EMAILJS_PUBLIC_KEY": "Ro8NFHfLI3STX0gwe",
        "EMAILJS_PRIVATE_KEY": private_key,
        "EMAILJS_MIN_INTERVAL_SECONDS": 0.0,
        "RESEND_API_KEY": resend_key,
        "SMTP_FROM_EMAIL": "onboarding@resend.dev",
    }
    if tmp_path is not None:
        kwargs["SQLITE_DB_PATH"] = str(tmp_path / "emailjs_ver.db")
        kwargs["DOCUMENT_STORAGE_PATH"] = str(tmp_path / "docs")
    return Settings(**kwargs)


def test_emailjs_valid_request_payload_and_template_params(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    captured: list[dict[str, Any]] = []

    def fake_post(url: str, *, json: dict[str, Any], headers: dict[str, str], timeout: float):
        captured.append({"url": url, "json": json, "headers": headers, "timeout": timeout})
        return httpx.Response(200, text="OK")

    monkeypatch.setattr(httpx, "post", fake_post)
    settings = _emailjs_settings()
    svc = RealEmailDeliveryService(settings)

    raw_secret_token = "tok_super_secret_raw_1234567890"
    ver_url = f"http://localhost:5173/verify-guardian?token={raw_secret_token}&student=stu_1"

    with caplog.at_level(logging.DEBUG, logger="classora.email"):
        result = svc.send_guardian_verification_email(
            to_email="guardian.test@example.com",
            guardian_name="Sita Sharma",
            student_name="Aarav Sharma",
            verification_url=ver_url,
            expires_hours=24,
        )

    assert result.delivered is True
    assert result.provider == "emailjs"
    assert result.delivery_status == "ACCEPTED"
    assert "accepted" in result.message.lower()
    assert len(captured) == 1

    req = captured[0]
    assert req["url"] == "https://api.emailjs.com/api/v1.0/email/send"
    assert req["json"]["service_id"] == "service_9fmx9vb"
    assert req["json"]["template_id"] == "template_25aw64h"
    assert req["json"]["user_id"] == "Ro8NFHfLI3STX0gwe"
    assert req["json"]["accessToken"] == "test_emailjs_priv_secret_999"
    assert req["json"]["template_params"] == {
        "guardian_name": "Sita Sharma",
        "guardian_email": "guardian.test@example.com",
        "verification_link": ver_url,
    }

    # Verify zero secret/token/recipient leakage in logs
    log_text = caplog.text
    assert "test_emailjs_priv_secret_999" not in log_text
    assert "Ro8NFHfLI3STX0gwe" not in log_text
    assert raw_secret_token not in log_text
    assert "guardian.test@example.com" not in log_text


def test_emailjs_missing_private_key_returns_not_configured_without_resend_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    called = False

    def fail_if_called(*args: Any, **kwargs: Any):
        nonlocal called
        called = True
        raise AssertionError("HTTP should not be called when EMAILJS_PRIVATE_KEY is missing")

    monkeypatch.setattr(httpx, "post", fail_if_called)
    settings = _emailjs_settings(private_key=None, resend_key="re_active_key")
    svc = RealEmailDeliveryService(settings)

    assert svc.configured_provider == "not_configured"
    result = svc.send_guardian_verification_email(
        to_email="parent@example.com",
        guardian_name="Hari Gurung",
        student_name="Bina Gurung",
        verification_url="http://localhost:5173/verify-guardian?token=abc123456789012345",
    )

    assert called is False
    assert result.delivered is False
    assert result.provider == "emailjs"
    assert result.delivery_status == "NOT_CONFIGURED"
    assert "EMAILJS_PRIVATE_KEY" in result.message


@pytest.mark.parametrize("status_code", [403, 400, 422])
def test_emailjs_http_error_responses(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    status_code: int,
) -> None:
    def fake_post(url: str, *, json: dict[str, Any], headers: dict[str, str], timeout: float):
        return httpx.Response(status_code, text="EmailJS error details")

    monkeypatch.setattr(httpx, "post", fake_post)
    svc = RealEmailDeliveryService(_emailjs_settings())

    with caplog.at_level(logging.DEBUG, logger="classora.email"):
        result = svc.send_guardian_verification_email(
            to_email="parent@example.com",
            guardian_name="Parent",
            student_name="Student",
            verification_url="http://localhost:5173/verify-guardian?token=tok_secret_xyz987654321",
        )

    assert result.delivered is False
    assert result.provider == "emailjs"
    assert result.delivery_status == "FAILED"
    assert result.is_permanent_error is True
    assert str(status_code) in result.message
    assert "test_emailjs_priv_secret_999" not in result.message
    assert "parent@example.com" not in result.message
    assert "tok_secret_xyz987654321" not in caplog.text
    assert "test_emailjs_priv_secret_999" not in caplog.text


def test_emailjs_timeout_does_not_fallback_to_resend(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    urls_called: list[str] = []

    def fake_post(url: str, *, json: dict[str, Any], headers: dict[str, str], timeout: float):
        urls_called.append(url)
        raise httpx.ReadTimeout("Simulated EmailJS timeout")

    monkeypatch.setattr(httpx, "post", fake_post)
    svc = RealEmailDeliveryService(_emailjs_settings(resend_key="re_active_key"))

    result = svc.send_guardian_verification_email(
        to_email="parent@example.com",
        guardian_name="Parent",
        student_name="Student",
        verification_url="http://localhost:5173/verify-guardian?token=tok_timeout_1234567890",
    )

    assert urls_called == ["https://api.emailjs.com/api/v1.0/email/send"]
    assert result.delivered is False
    assert result.provider == "emailjs"
    assert result.delivery_status == "FAILED"
    assert result.is_permanent_error is False
    assert "timed out" in result.message.lower()


def test_emailjs_invalid_recipient_rejected_without_http_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_if_called(*args: Any, **kwargs: Any):
        raise AssertionError("EmailJS HTTP must not be called for invalid recipient")

    monkeypatch.setattr(httpx, "post", fail_if_called)
    svc = RealEmailDeliveryService(_emailjs_settings())

    result = svc.send_guardian_verification_email(
        to_email="not-a-valid-email",
        guardian_name="Parent",
        student_name="Student",
        verification_url="http://localhost:5173/verify-guardian?token=tok_invalid_rec_123456",
    )

    assert result.delivered is False
    assert result.provider == "emailjs"
    assert result.delivery_status == "FAILED"
    assert result.is_permanent_error is True


def test_end_to_end_guardian_verification_with_emailjs_security_preserved(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify full initiate -> EmailJS ACCEPTED (still unverified!) -> confirm -> single-use -> expiry."""
    captured_links: list[str] = []

    def fake_post(url: str, *, json: dict[str, Any], headers: dict[str, str], timeout: float):
        assert url == "https://api.emailjs.com/api/v1.0/email/send"
        captured_links.append(json["template_params"]["verification_link"])
        return httpx.Response(200, text="OK")

    monkeypatch.setattr(httpx, "post", fake_post)
    app = create_app(_emailjs_settings(tmp_path))
    client = TestClient(app)
    s_h = _h("stu_ejs_1", "student")

    # 1. Initiate guardian verification
    init_res = client.post(
        "/api/v1/guardian-verification/initiate",
        headers=s_h,
        json={
            "student_name": "Pratiksha Rai",
            "guardian_name": "Kamal Rai",
            "guardian_email": "kamal.rai@example.com",
            "guardian_whatsapp_number": "9841234567",
        },
    )
    assert init_res.status_code == 201, init_res.text
    body = init_res.json()
    assert body["email_provider"] == "emailjs"
    assert body["delivery_status"] == "ACCEPTED"
    assert body["email_delivered"] is True
    assert body["status"] == "pending_guardian_verification"
    assert len(captured_links) == 1

    # 2. Guardian MUST NOT be marked verified merely because EmailJS accepted the email
    status_before = client.get("/api/v1/guardian-verification/status", headers=s_h).json()
    assert status_before["is_verified"] is False
    assert status_before["status"] == "pending_guardian_verification"

    # 3. Extract genuine backend-generated token from the EmailJS verification_link
    parsed = urlparse(captured_links[0])
    assert parsed.path == "/verify-guardian"
    qs = parse_qs(parsed.query)
    raw_token = qs["token"][0]
    assert raw_token not in init_res.text  # raw token never returned in API response

    # 4. Confirm via backend endpoint
    confirm_res = client.post(
        "/api/v1/guardian-verification/confirm",
        json={"token": raw_token, "student_user_id": "stu_ejs_1"},
    )
    assert confirm_res.status_code == 200, confirm_res.text
    assert confirm_res.json()["status"] == "guardian_verified"

    # 5. Reusing the same token MUST fail (single-use)
    reuse_res = client.post(
        "/api/v1/guardian-verification/confirm",
        json={"token": raw_token, "student_user_id": "stu_ejs_1"},
    )
    assert reuse_res.status_code in (400, 409, 422)


def test_no_false_verification_on_emailjs_failure_and_token_expiry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured_links: list[str] = []

    def fake_post_fail(url: str, *, json: dict[str, Any], headers: dict[str, str], timeout: float):
        captured_links.append(json["template_params"]["verification_link"])
        return httpx.Response(500, text="Internal Server Error")

    monkeypatch.setattr(httpx, "post", fake_post_fail)
    app = create_app(_emailjs_settings(tmp_path))
    client = TestClient(app)
    s_h = _h("stu_ejs_fail", "student")

    res = client.post(
        "/api/v1/guardian-verification/initiate",
        headers=s_h,
        json={
            "student_name": "Nabin Thapa",
            "guardian_name": "Ramesh Thapa",
            "guardian_email": "ramesh.thapa@example.com",
            "guardian_whatsapp_number": "9841234567",
        },
    )
    assert res.status_code == 201
    assert res.json()["delivery_status"] == "FAILED"
    assert res.json()["email_delivered"] is False

    # Student remains unverified
    st = client.get("/api/v1/guardian-verification/status", headers=s_h).json()
    assert st["is_verified"] is False
    assert st["status"] == "pending_guardian_verification"

    # Force expiry in DB to verify 24h expiration rejection
    expired_at = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    with app.state.db_manager.transaction() as conn:
        conn.execute(
            "UPDATE guardian_email_verifications SET expires_at = ? WHERE student_user_id = ?",
            (expired_at, "stu_ejs_fail"),
        )

    raw_token = parse_qs(urlparse(captured_links[0]).query)["token"][0]
    exp_res = client.post(
        "/api/v1/guardian-verification/confirm",
        json={"token": raw_token, "student_user_id": "stu_ejs_fail"},
    )
    assert exp_res.status_code in (400, 410, 422)
