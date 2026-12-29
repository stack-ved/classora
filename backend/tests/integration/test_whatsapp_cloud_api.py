"""Mocked integration & unit tests for Meta WhatsApp Business Cloud API integration.

Covers:
1. Configuration validation (disabled, missing keys, invalid phone/version, valid config; zero token exposure).
2. Administrator-only RBAC on `/api/v1/admin/whatsapp/config` and `/api/v1/admin/whatsapp/test-message`.
3. Approved Meta `hello_world` template dispatch to `WHATSAPP_TEST_RECIPIENT` with recorded `wamid` & audit log.
4. Expired/invalid Meta OAuth token (HTTP 401 / code 190) with zero secret leakage.
5. Invalid recipient (local E.164 check + Meta error code 131030).
6. Network error (`httpx.ConnectError`), timeout (`httpx.ReadTimeout`), and Meta HTTP 500.
7. Disabled `WHATSAPP_ENABLED=False` returns `NOT_CONFIGURED` with zero outbound HTTP calls.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
import httpx
import pytest

from app.core.config import Settings
from app.integrations.whatsapp_delivery import (
    WhatsAppCloudAPIService,
    validate_whatsapp_config,
)
from app.main import create_app


def _h(actor_id: str, role: str) -> dict[str, str]:
    return {"X-Dev-Actor-Id": actor_id, "X-Dev-Actor-Role": role}


def _wa_settings(
    tmp_path: Path | None = None,
    *,
    enabled: bool = True,
    token: str | None = "EAAG_fake_meta_secret_token_999",
    phone_number_id: str | None = "123456789012345",
    waba_id: str | None = "987654321098765",
    api_version: str = "v21.0",
    test_recipient: str | None = "+9779841234567",
) -> Settings:
    kwargs: dict[str, Any] = {
        "ENVIRONMENT": "development",
        "ENABLE_DEV_IDENTITY_HEADERS": True,
        "WHATSAPP_ENABLED": enabled,
        "WHATSAPP_ACCESS_TOKEN": token,
        "WHATSAPP_PHONE_NUMBER_ID": phone_number_id,
        "WHATSAPP_BUSINESS_ACCOUNT_ID": waba_id,
        "WHATSAPP_API_VERSION": api_version,
        "WHATSAPP_TEST_RECIPIENT": test_recipient,
    }
    if tmp_path is not None:
        kwargs["SQLITE_DB_PATH"] = str(tmp_path / "wa_admin.db")
        kwargs["DOCUMENT_STORAGE_PATH"] = str(tmp_path / "docs")
    return Settings(**kwargs)


def test_whatsapp_config_validation_states_and_zero_secret_exposure() -> None:
    # 1. Valid config
    valid = validate_whatsapp_config(_wa_settings())
    assert valid.enabled is True
    assert valid.is_valid is True
    assert valid.missing_fields == ()
    assert valid.errors == ()
    assert valid.has_business_account_id is True
    assert valid.has_test_recipient is True
    safe_dict = valid.to_safe_dict()
    assert "EAAG_fake_meta_secret_token_999" not in json.dumps(safe_dict)
    assert "+9779841234567" not in json.dumps(safe_dict)

    # 2. Disabled
    disabled = validate_whatsapp_config(_wa_settings(enabled=False))
    assert disabled.enabled is False
    assert disabled.is_valid is False

    # 3. Missing credentials
    missing = validate_whatsapp_config(_wa_settings(token=None, phone_number_id=None))
    assert missing.is_valid is False
    assert "WHATSAPP_ACCESS_TOKEN" in missing.missing_fields
    assert "WHATSAPP_PHONE_NUMBER_ID" in missing.missing_fields

    # 4. Invalid test recipient & invalid version
    bad = validate_whatsapp_config(
        _wa_settings(api_version="bad", test_recipient="123")
    )
    assert bad.is_valid is False
    assert len(bad.errors) == 2


def test_admin_only_rbac_and_hello_world_test_message_dispatch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    captured: list[dict[str, Any]] = []

    def fake_post(url: str, *, json: dict[str, Any], headers: dict[str, str], timeout: float):
        captured.append({"url": url, "json": json, "headers": headers, "timeout": timeout})
        return httpx.Response(
            200,
            json={
                "messaging_product": "whatsapp",
                "contacts": [{"input": "9779841234567", "wa_id": "9779841234567"}],
                "messages": [{"id": "wamid.HBgNOTc3OTg0MTIzNDU2NxUCABEY"}],
            },
        )

    monkeypatch.setattr(httpx, "post", fake_post)
    app = create_app(_wa_settings(tmp_path))
    client = TestClient(app)

    # Unauthenticated -> 401
    assert client.get("/api/v1/admin/whatsapp/config").status_code == 401
    assert client.post("/api/v1/admin/whatsapp/test-message").status_code == 401

    # Student & Teacher -> 403 Forbidden
    assert (
        client.get("/api/v1/admin/whatsapp/config", headers=_h("stu_1", "student")).status_code
        == 403
    )
    assert (
        client.post("/api/v1/admin/whatsapp/test-message", headers=_h("t_1", "teacher")).status_code
        == 403
    )

    # Administrator -> 200 OK
    admin_h = _h("admin_1", "administrator")
    cfg_res = client.get("/api/v1/admin/whatsapp/config", headers=admin_h)
    assert cfg_res.status_code == 200
    assert cfg_res.json()["is_valid"] is True
    assert "EAAG_fake_meta_secret_token_999" not in cfg_res.text

    with caplog.at_level(logging.DEBUG, logger="classora.whatsapp"):
        send_res = client.post("/api/v1/admin/whatsapp/test-message", headers=admin_h)

    assert send_res.status_code == 200, send_res.text
    body = send_res.json()
    assert body["status"] == "ACCEPTED"
    assert body["template_name"] == "hello_world"
    assert body["provider"] == "whatsapp_cloud_api"
    assert body["provider_message_id"] == "wamid.HBgNOTc3OTg0MTIzNDU2NxUCABEY"
    assert "EAAG_fake_meta_secret_token_999" not in send_res.text
    assert "EAAG_fake_meta_secret_token_999" not in caplog.text

    # Verify exact Meta Graph API request
    assert len(captured) == 1
    req = captured[0]
    assert req["url"] == "https://graph.facebook.com/v21.0/123456789012345/messages"
    assert req["headers"]["Authorization"] == "Bearer EAAG_fake_meta_secret_token_999"
    assert req["json"] == {
        "messaging_product": "whatsapp",
        "to": "9779841234567",
        "type": "template",
        "template": {
            "name": "hello_world",
            "language": {"code": "en_US"},
        },
    }

    # Verify audit log persisted in DB (SQLite & Postgres compatible)
    with app.state.db_manager.transaction() as conn:
        audit_row = conn.execute(
            "SELECT entity_id, action, new_value_json FROM academic_record_audit_logs WHERE entity_type = 'whatsapp_test_message'"
        ).fetchone()
    assert audit_row is not None
    assert audit_row["entity_id"] == body["record_id"]
    assert audit_row["action"] == "whatsapp_test_template_dispatched"
    assert "wamid.HBgNOTc3OTg0MTIzNDU2NxUCABEY" in audit_row["new_value_json"]


def test_whatsapp_expired_token_invalid_recipient_and_network_errors(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    svc = WhatsAppCloudAPIService(_wa_settings())

    # 1. Expired Meta OAuth token (HTTP 401 + code 190)
    monkeypatch.setattr(
        httpx,
        "post",
        lambda *a, **kw: httpx.Response(
            401,
            json={"error": {"message": "Session has expired", "type": "OAuthException", "code": 190}},
        ),
    )
    with caplog.at_level(logging.DEBUG, logger="classora.whatsapp"):
        r_exp = svc.send_test_hello_world()
    assert r_exp.status == "FAILED"
    assert r_exp.error_code == "token_expired_or_invalid"
    assert r_exp.is_permanent_error is True
    assert "EAAG_fake_meta_secret_token_999" not in r_exp.message
    assert "EAAG_fake_meta_secret_token_999" not in caplog.text

    # 2. Meta rejected recipient (code 131030 — recipient phone not in allowed list)
    monkeypatch.setattr(
        httpx,
        "post",
        lambda *a, **kw: httpx.Response(
            400,
            json={"error": {"message": "Recipient phone number not in allowed list", "code": 131030}},
        ),
    )
    r_rec = svc.send_test_hello_world()
    assert r_rec.status == "FAILED"
    assert r_rec.error_code == "invalid_recipient"
    assert r_rec.is_permanent_error is True

    # 3. Malformed recipient rejected locally without HTTP call
    def fail_if_called(*a: Any, **kw: Any):
        raise AssertionError("HTTP should not be called for malformed phone")

    monkeypatch.setattr(httpx, "post", fail_if_called)
    r_bad_phone = svc.send_test_hello_world(to_phone_e164="123")
    assert r_bad_phone.status == "FAILED"
    assert r_bad_phone.error_code == "invalid_recipient"

    # 4. Network failure
    def raise_connect(*a: Any, **kw: Any):
        raise httpx.ConnectError("DNS lookup failed")

    monkeypatch.setattr(httpx, "post", raise_connect)
    r_net = svc.send_test_hello_world()
    assert r_net.status == "FAILED"
    assert r_net.error_code == "network_error"
    assert r_net.is_permanent_error is False

    # 5. Request timeout
    def raise_timeout(*a: Any, **kw: Any):
        raise httpx.ReadTimeout("Graph API timeout")

    monkeypatch.setattr(httpx, "post", raise_timeout)
    r_to = svc.send_test_hello_world()
    assert r_to.status == "FAILED"
    assert r_to.error_code == "timeout"
    assert r_to.is_permanent_error is False

    # 6. Meta 500 error
    monkeypatch.setattr(
        httpx,
        "post",
        lambda *a, **kw: httpx.Response(500, json={"error": {"message": "Internal error"}}),
    )
    r_500 = svc.send_test_hello_world()
    assert r_500.status == "FAILED"
    assert r_500.error_code == "meta_http_500"
    assert r_500.is_permanent_error is False


def test_whatsapp_disabled_returns_not_configured_without_http_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_if_called(*a: Any, **kw: Any):
        raise AssertionError("Must not call Meta API when WHATSAPP_ENABLED=False")

    monkeypatch.setattr(httpx, "post", fail_if_called)
    svc = WhatsAppCloudAPIService(_wa_settings(enabled=False))
    res = svc.send_test_hello_world()
    assert res.status == "NOT_CONFIGURED"
    assert res.error_code == "whatsapp_disabled"
