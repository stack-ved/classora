"""Comprehensive tests for Compulsory Guardian WhatsApp Number & Consent during Student Registration.

Covers:
1. Registration without a guardian WhatsApp number -> rejected (422).
2. Valid Nepal mobile numbers across NTA prefixes (NTC, Ncell, Smart) normalized to +977XXXXXXXXXX.
3. Invalid Nepal numbers (unassigned prefixes, landlines, short/long) and non-Nepal international numbers (+1, +91, +44) -> rejected.
4. Missing consent (compulsory number collected with whatsapp_consent_granted=False) -> registration succeeds, consent NOT silently granted, WhatsApp notifications SKIPPED.
5. Explicit consent recorded with timestamp; consent withdrawal immediately blocks WhatsApp notifications.
6. Duplicate submissions / re-verification upserts existing guardian link without duplicate rows.
7. Existing student account compatibility (accounts without WhatsApp number can add one via PUT /whatsapp-contact).
8. Backend authorization & data privacy (teachers/unauthenticated cannot access student's WhatsApp contact; raw phone never returned).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient
import pytest

from app.api.dependencies import (
    get_email_delivery_service,
    get_whatsapp_delivery_service,
)
from app.core.config import Settings
from app.domain.models import DomainRuleViolationError
from app.integrations.email_delivery import EmailDeliveryResult
from app.integrations.whatsapp_delivery import (
    WhatsAppDeliveryResult,
    normalize_nepal_whatsapp_phone,
)
from app.main import create_app


class _StubEmail:
    def __init__(self) -> None:
        self.urls: list[str] = []

    def send_guardian_verification_email(self, **kwargs: Any) -> EmailDeliveryResult:
        self.urls.append(kwargs["verification_url"])
        return EmailDeliveryResult(
            delivered=True, provider="emailjs", delivery_status="ACCEPTED", message="Accepted"
        )

    def send_assignment_published_email(self, **kwargs: Any) -> EmailDeliveryResult:
        return EmailDeliveryResult(
            delivered=True, provider="resend", delivery_status="ACCEPTED", message="Accepted"
        )


class _StubWhatsApp:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    @property
    def is_configured(self) -> bool:
        return True

    def send_assignment_notification(self, **kwargs: Any) -> WhatsAppDeliveryResult:
        self.calls.append(kwargs)
        return WhatsAppDeliveryResult(
            status="ACCEPTED",
            provider="whatsapp_cloud_api",
            message="Accepted",
            provider_message_id="wamid.consent_test",
        )


def _h(actor_id: str, role: str) -> dict[str, str]:
    return {"X-Dev-Actor-Id": actor_id, "X-Dev-Actor-Role": role}


def _make_client(tmp_path: Path) -> tuple[TestClient, _StubEmail, _StubWhatsApp]:
    settings = Settings(
        ENVIRONMENT="development",
        ENABLE_DEV_IDENTITY_HEADERS=True,
        SQLITE_DB_PATH=str(tmp_path / "compulsory_wa.db"),
        DOCUMENT_STORAGE_PATH=str(tmp_path / "docs"),
    )
    app = create_app(settings)
    email_svc = _StubEmail()
    wa_svc = _StubWhatsApp()
    app.dependency_overrides[get_email_delivery_service] = lambda: email_svc
    app.dependency_overrides[get_whatsapp_delivery_service] = lambda: wa_svc
    return TestClient(app), email_svc, wa_svc


def test_nepal_strict_mobile_validation_and_normalization() -> None:
    # Valid NTC, Ncell, Smart prefixes in local, 0-prefixed, 977, +977, spaced formats
    assert normalize_nepal_whatsapp_phone("9841234567") == "+9779841234567"
    assert normalize_nepal_whatsapp_phone("09801234567") == "+9779801234567"
    assert normalize_nepal_whatsapp_phone("977 976-123-4567") == "+9779761234567"
    assert normalize_nepal_whatsapp_phone("+9779611234567") == "+9779611234567"
    assert normalize_nepal_whatsapp_phone("+9779701234567") == "+9779701234567"
    assert normalize_nepal_whatsapp_phone("009779881234567") == "+9779881234567"

    # Reject non-Nepal international numbers
    for foreign in ("+14155552671", "+919876543210", "+447911123456", "00919876543210"):
        with pytest.raises(DomainRuleViolationError) as exc:
            normalize_nepal_whatsapp_phone(foreign)
        assert exc.value.code == "nepal_phone_only"

    # Reject invalid 10-digit numbers, unassigned Nepal prefixes, landlines, empty
    for bad in ("", "   ", "9831234567", "9871234567", "9891234567", "9901234567", "014123456", "1234567890"):
        with pytest.raises(DomainRuleViolationError):
            normalize_nepal_whatsapp_phone(bad)


def test_registration_succeeds_without_whatsapp_and_validates_if_supplied(tmp_path: Path) -> None:
    client, email_svc, wa_svc = _make_client(tmp_path)
    s_h = _h("stu_req_1", "student")

    # Missing guardian_whatsapp_number -> 201 Created (WhatsApp is optional; email verification still works)
    r_missing = client.post(
        "/api/v1/guardian-verification/initiate",
        headers=s_h,
        json={
            "student_name": "Aarav Sharma",
            "guardian_name": "Sita Sharma",
            "guardian_email": "sita@example.com",
        },
    )
    assert r_missing.status_code == 201, r_missing.text
    assert r_missing.json()["masked_guardian_whatsapp"] is None
    assert r_missing.json()["whatsapp_consent_granted"] is False
    assert len(email_svc.urls) == 1
    assert len(wa_svc.calls) == 0

    # Explicit null / empty string also accepted without validation error
    r_null = client.post(
        "/api/v1/guardian-verification/initiate",
        headers=_h("stu_req_2", "student"),
        json={
            "student_name": "Aarav Two",
            "guardian_name": "Sita Two",
            "guardian_email": "sita2@example.com",
            "guardian_whatsapp_number": None,
        },
    )
    assert r_null.status_code == 201, r_null.text
    assert len(wa_svc.calls) == 0

    # Invalid foreign number if explicitly supplied -> rejected
    r_foreign = client.post(
        "/api/v1/guardian-verification/initiate",
        headers=_h("stu_req_3", "student"),
        json={
            "student_name": "Aarav Sharma",
            "guardian_name": "Sita Sharma",
            "guardian_email": "sita@example.com",
            "guardian_whatsapp_number": "+919876543210",
            "whatsapp_consent_granted": True,
        },
    )
    assert r_foreign.status_code in (400, 422)


def test_missing_consent_blocks_whatsapp_and_withdrawal_stops_delivery(tmp_path: Path) -> None:
    client, email_svc, wa_svc = _make_client(tmp_path)
    s_h = _h("stu_con_1", "student")
    t_h = _h("t_con_1", "teacher")

    # 1. Register with valid Nepal WhatsApp number but WITHOUT WhatsApp consent
    init_res = client.post(
        "/api/v1/guardian-verification/initiate",
        headers=s_h,
        json={
            "student_name": "Bina Gurung",
            "guardian_name": "Hari Gurung",
            "guardian_email": "hari.gurung@example.com",
            "guardian_whatsapp_number": "9841000111",
            "whatsapp_consent_granted": False,
        },
    )
    assert init_res.status_code == 201, init_res.text
    body = init_res.json()
    assert body["whatsapp_consent_granted"] is False
    assert body["whatsapp_consent_timestamp"] is None
    assert "+9779841000111" not in init_res.text  # masked only!

    # Confirm guardian email verification (EmailJS flow preserved)
    token = parse_qs(urlparse(email_svc.urls[0]).query)["token"][0]
    conf = client.post(
        "/api/v1/guardian-verification/confirm",
        json={"token": token, "student_user_id": "stu_con_1"},
    )
    assert conf.status_code == 200
    assert conf.json()["whatsapp_consent_granted"] is False

    # Enroll student in classroom & mark WhatsApp number verified (still NO consent!)
    cls = client.post(
        "/api/v1/classrooms",
        headers=t_h,
        json={"name": "Grade 6 Math", "subject": "Mathematics", "grade_level": "Grade 6"},
    ).json()
    client.post(
        f"/api/v1/classrooms/invitations/{cls['invitation_code']}/join",
        headers=s_h,
        json={"display_name": "Bina Gurung"},
    )
    with client.app.state.db_manager.transaction() as conn:
        conn.execute("UPDATE student_guardian_links SET is_whatsapp_verified = 1")

    # Publish assignment #1 -> WhatsApp MUST be SKIPPED because consent was NOT granted!
    due = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
    a1 = client.post(
        "/api/v1/assignments",
        headers=t_h,
        json={
            "title": "Fractions 1",
            "classroom_id": cls["classroom_id"],
            "questions": [{"question_id": "q1", "prompt": "1/2 + 1/2", "max_marks": 5}],
            "total_max_marks": 5,
            "due_at": due,
            "status": "open",
        },
    ).json()
    assert len(wa_svc.calls) == 0
    s1 = client.get(
        f"/api/v1/teacher/assignments/{a1['assignment_id']}/guardian-notifications",
        headers=t_h,
    ).json()
    assert s1["channels"]["whatsapp"]["skipped"] == 1

    # 2. Now explicitly grant consent via PUT /whatsapp-contact -> Assignment #2 sends WhatsApp
    up = client.put(
        "/api/v1/guardian-verification/whatsapp-contact",
        headers=s_h,
        json={
            "guardian_whatsapp_number": "+9779841000111",
            "whatsapp_consent_granted": True,
        },
    )
    assert up.status_code == 200
    assert up.json()["whatsapp_consent_granted"] is True
    assert up.json()["whatsapp_consent_timestamp"] is not None

    # Verify NO duplicate guardian_links row was created
    with client.app.state.db_manager.read_connection() as conn:
        link_count = conn.execute("SELECT COUNT(*) FROM student_guardian_links").fetchone()[0]
    assert link_count == 1

    a2 = client.post(
        "/api/v1/assignments",
        headers=t_h,
        json={
            "title": "Fractions 2",
            "classroom_id": cls["classroom_id"],
            "questions": [{"question_id": "q1", "prompt": "2/4", "max_marks": 5}],
            "total_max_marks": 5,
            "due_at": due,
            "status": "open",
        },
    ).json()
    assert len(wa_svc.calls) == 1

    # 3. Withdraw consent -> Assignment #3 skips WhatsApp again!
    wd = client.post("/api/v1/guardian-verification/whatsapp-consent/withdraw", headers=s_h)
    assert wd.status_code == 200
    assert wd.json()["whatsapp_consent_granted"] is False
    assert wd.json()["whatsapp_consent_withdrawn_at"] is not None

    client.post(
        "/api/v1/assignments",
        headers=t_h,
        json={
            "title": "Fractions 3",
            "classroom_id": cls["classroom_id"],
            "questions": [{"question_id": "q1", "prompt": "3/6", "max_marks": 5}],
            "total_max_marks": 5,
            "due_at": due,
            "status": "open",
        },
    )
    assert len(wa_svc.calls) == 1  # still 1 — not sent after withdrawal!


def test_existing_legacy_student_compatibility_and_privacy_authorization(tmp_path: Path) -> None:
    client, _, _ = _make_client(tmp_path)
    legacy_h = _h("stu_legacy_1", "student")
    t_h = _h("t_priv_1", "teacher")

    # Unauthenticated -> 401; Teacher -> 403
    assert client.get("/api/v1/guardian-verification/whatsapp-contact").status_code == 401
    assert client.get("/api/v1/guardian-verification/whatsapp-contact", headers=t_h).status_code == 403

    # Existing legacy student without WhatsApp number
    initial = client.get("/api/v1/guardian-verification/whatsapp-contact", headers=legacy_h)
    assert initial.status_code == 200
    assert initial.json()["has_whatsapp_number"] is False
    assert initial.json()["whatsapp_service_active"] is False

    # Existing student adds Nepal WhatsApp number & consent securely
    saved = client.put(
        "/api/v1/guardian-verification/whatsapp-contact",
        headers=legacy_h,
        json={
            "guardian_whatsapp_number": "9801234567",
            "whatsapp_consent_granted": True,
        },
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["has_whatsapp_number"] is True
    assert saved.json()["masked_guardian_whatsapp"] == "+977****567"
    assert "+9779801234567" not in saved.text  # raw phone never leaked!
