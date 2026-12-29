"""Comprehensive integration tests for Automatic Guardian Assignment Notifications
via Email (Resend) and WhatsApp (Meta Cloud API).

Covers:
1. Published assignment -> sends email to verified guardian (ACCEPTED + message ID).
2. Published assignment -> sends WhatsApp when WhatsApp Cloud API is configured.
3. Draft assignment -> sends NO notifications; publishing via PATCH /status triggers them.
4. Duplicate publish / reopen -> sends NO duplicate notifications (idempotent UNIQUE key).
5. Unverified guardian email -> SKIPPED.
6. Unverified guardian WhatsApp -> SKIPPED (email verification != WhatsApp verification).
7. Guardian opt-out preferences -> SKIPPED for opted-out channels/events.
8. Unconfigured WhatsApp Cloud API -> honestly recorded as NOT_CONFIGURED.
9. Resend failure (temporary vs permanent) -> FAILED + retry eligibility.
10. WhatsApp API failure -> FAILED.
11. Retry failed notifications -> retries only failed items without duplicating already-sent ones.
12. Assignment publish succeeds even if notification providers raise exceptions.
13. Guardian isolation & teacher privacy (no raw guardian email/phone exposed; unenrolled excluded).
14. Signed WhatsApp & Resend webhooks upgrade ACCEPTED -> DELIVERED and reject invalid signatures.
15. Nepal +977 E.164 normalization & WhatsApp verification never overwriting an existing verified phone.
16. Grade 5 Mathematics final acceptance scenario.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import (
    get_email_delivery_service,
    get_whatsapp_delivery_service,
)
from app.core.config import Settings
from app.integrations.email_delivery import EmailDeliveryResult
from app.integrations.whatsapp_delivery import (
    WhatsAppDeliveryResult,
    normalize_e164_phone,
)
from app.main import create_app
from app.persistence.guardian_notification_service import GuardianNotificationService


class FakeEmailService:
    def __init__(
        self,
        *,
        succeed: bool = True,
        permanent_error: bool = False,
        raise_exc: bool = False,
    ) -> None:
        self.succeed = succeed
        self.permanent_error = permanent_error
        self.raise_exc = raise_exc
        self.calls: list[dict[str, Any]] = []

    def send_guardian_verification_email(self, **kwargs: Any) -> EmailDeliveryResult:
        return EmailDeliveryResult(delivered=True, provider="fake", message="ok")

    def send_assignment_published_email(self, **kwargs: Any) -> EmailDeliveryResult:
        self.calls.append(kwargs)
        if self.raise_exc:
            raise RuntimeError("Simulated Resend outage")
        if self.succeed:
            idx = len(self.calls)
            return EmailDeliveryResult(
                delivered=True,
                provider="resend",
                message="Accepted by Resend",
                provider_message_id=f"re_msg_{idx}",
            )
        return EmailDeliveryResult(
            delivered=False,
            provider="resend",
            message="Simulated Resend failure",
            is_permanent_error=self.permanent_error,
        )


class FakeWhatsAppService:
    def __init__(
        self,
        *,
        status: str = "ACCEPTED",
        permanent_error: bool = False,
        raise_exc: bool = False,
    ) -> None:
        self.status = status
        self.permanent_error = permanent_error
        self.raise_exc = raise_exc
        self.calls: list[dict[str, Any]] = []

    def send_assignment_notification(self, **kwargs: Any) -> WhatsAppDeliveryResult:
        self.calls.append(kwargs)
        if self.raise_exc:
            raise RuntimeError("Simulated WhatsApp outage")
        if self.status == "NOT_CONFIGURED":
            return WhatsAppDeliveryResult(
                status="NOT_CONFIGURED",
                provider="whatsapp_cloud_api",
                message="WhatsApp Cloud API is not configured.",
            )
        if self.status == "ACCEPTED":
            idx = len(self.calls)
            return WhatsAppDeliveryResult(
                status="ACCEPTED",
                provider="whatsapp_cloud_api",
                message="Accepted by Meta WhatsApp Cloud API",
                provider_message_id=f"wamid.test_{idx}",
            )
        return WhatsAppDeliveryResult(
            status="FAILED",
            provider="whatsapp_cloud_api",
            message="Simulated WhatsApp API failure",
            is_permanent_error=self.permanent_error,
        )


def _h(actor_id: str, role: str) -> dict[str, str]:
    return {"X-Dev-Actor-Id": actor_id, "X-Dev-Actor-Role": role}


def _make_app(
    tmp_path: Path,
    *,
    email_svc: FakeEmailService | None = None,
    wa_svc: FakeWhatsAppService | None = None,
    wa_verify_token: str | None = None,
    wa_app_secret: str | None = None,
    resend_webhook_secret: str | None = None,
):
    settings = Settings(
        ENVIRONMENT="development",
        ENABLE_DEV_IDENTITY_HEADERS=True,
        SQLITE_DB_PATH=str(tmp_path / "guardian_notifs.db"),
        DOCUMENT_STORAGE_PATH=str(tmp_path / "docs"),
        WHATSAPP_WEBHOOK_VERIFY_TOKEN=wa_verify_token,
        WHATSAPP_APP_SECRET=wa_app_secret,
        RESEND_WEBHOOK_SECRET=resend_webhook_secret,
    )
    app = create_app(settings)
    if email_svc is not None:
        app.dependency_overrides[get_email_delivery_service] = lambda: email_svc
    if wa_svc is not None:
        app.dependency_overrides[get_whatsapp_delivery_service] = lambda: wa_svc
    return app


def _setup_student_with_guardian(
    client: TestClient,
    *,
    classroom_code: str | None,
    student_actor_id: str,
    student_name: str,
    guardian_name: str,
    guardian_email: str,
    email_verified: bool = True,
    whatsapp_phone: str | None = None,
    whatsapp_verified: bool = False,
) -> tuple[str, str]:
    """Create a student (optionally enrolled in classroom) + guardian link directly in SQLite."""
    s_h = _h(student_actor_id, "student")
    if classroom_code is not None:
        res = client.post(
            f"/api/v1/classrooms/invitations/{classroom_code}/join",
            headers=s_h,
            json={"display_name": student_name},
        )
        assert res.status_code in (200, 201), res.text
        profile_id = res.json()["student_profile"]["profile_id"]
    else:
        res = client.post(
            "/api/v1/students/register",
            headers=s_h,
            json={"display_name": student_name},
        )
        assert res.status_code in (200, 201), res.text
        profile_id = res.json()["profile_id"]

    db = client.app.state.db_manager
    link_id = f"glink_{student_actor_id}"
    now = datetime.now(timezone.utc).isoformat()
    with db.transaction() as conn:
        conn.execute(
            """
            INSERT INTO student_guardian_links (
                link_id, student_profile_id, guardian_name, guardian_email,
                relationship, is_verified, linked_by_teacher_id,
                whatsapp_phone_e164, is_whatsapp_verified, whatsapp_consent_granted,
                notify_email, notify_whatsapp, notify_assignment_published,
                notify_deadline_reminders, notify_deadline_changes, created_at
            ) VALUES (?, ?, ?, ?, 'guardian', ?, 'system_registration', ?, ?, 1, 1, 1, 1, 1, 1, ?)
            """,
            (
                link_id,
                profile_id,
                guardian_name,
                guardian_email,
                1 if email_verified else 0,
                whatsapp_phone,
                1 if whatsapp_verified else 0,
                now,
            ),
        )
    return profile_id, link_id


def _create_assignment(
    client: TestClient,
    *,
    teacher_id: str,
    classroom_id: str,
    title: str,
    status_val: str = "open",
) -> dict[str, Any]:
    due = (datetime.now(timezone.utc) + timedelta(days=3)).isoformat()
    resp = client.post(
        "/api/v1/assignments",
        headers=_h(teacher_id, "teacher"),
        json={
            "title": title,
            "description": "Solve all problems neatly.",
            "classroom_id": classroom_id,
            "subject": "Mathematics",
            "topic": "Fractions",
            "questions": [{"question_id": "q1", "prompt": "Simplify 4/8", "max_marks": 5}],
            "total_max_marks": 5,
            "due_at": due,
            "status": status_val,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_nepal_e164_normalization() -> None:
    assert normalize_e164_phone("9841234567") == "+9779841234567"
    assert normalize_e164_phone("09841234567") == "+9779841234567"
    assert normalize_e164_phone("9779841234567") == "+9779841234567"
    assert normalize_e164_phone("+977-9841-234567") == "+9779841234567"
    assert normalize_e164_phone("+14155552671") == "+14155552671"
    with pytest.raises(ValueError):
        normalize_e164_phone("123")


def test_published_assignment_sends_email_and_whatsapp_and_prevents_duplicates(
    tmp_path: Path,
) -> None:
    email_svc = FakeEmailService(succeed=True)
    wa_svc = FakeWhatsAppService(status="ACCEPTED")
    app = _make_app(tmp_path, email_svc=email_svc, wa_svc=wa_svc)
    client = TestClient(app)

    cls = client.post(
        "/api/v1/classrooms",
        headers=_h("t_notify_1", "teacher"),
        json={"name": "Grade 5 Mathematics", "subject": "Mathematics", "grade_level": "Grade 5"},
    ).json()

    _setup_student_with_guardian(
        client,
        classroom_code=cls["invitation_code"],
        student_actor_id="stu_g5_1",
        student_name="Aarav Sharma",
        guardian_name="Sita Sharma",
        guardian_email="sita@example.com",
        email_verified=True,
        whatsapp_phone="+9779841234567",
        whatsapp_verified=True,
    )
    # Student enrolled in a DIFFERENT classroom should NEVER be notified
    other_cls = client.post(
        "/api/v1/classrooms",
        headers=_h("t_notify_1", "teacher"),
        json={"name": "Grade 5 Other", "subject": "Mathematics", "grade_level": "Grade 5"},
    ).json()
    _setup_student_with_guardian(
        client,
        classroom_code=other_cls["invitation_code"],
        student_actor_id="stu_other_1",
        student_name="Unenrolled Kid",
        guardian_name="Other Parent",
        guardian_email="other@example.com",
        email_verified=True,
        whatsapp_phone="+9779801111111",
        whatsapp_verified=True,
    )

    # 1. Draft sends ZERO notifications
    draft = _create_assignment(
        client,
        teacher_id="t_notify_1",
        classroom_id=cls["classroom_id"],
        title="Fractions Homework",
        status_val="draft",
    )
    assert len(email_svc.calls) == 0
    assert len(wa_svc.calls) == 0

    # 2. Publishing draft via PATCH /status triggers both channels
    pub = client.patch(
        f"/api/v1/assignments/{draft['assignment_id']}/status",
        headers=_h("t_notify_1", "teacher"),
        json={"status": "open"},
    )
    assert pub.status_code == 200
    assert len(email_svc.calls) == 1
    assert len(wa_svc.calls) == 1
    assert email_svc.calls[0]["to_email"] == "sita@example.com"
    assert email_svc.calls[0]["student_name"] == "Aarav Sharma"
    assert wa_svc.calls[0]["to_phone_e164"] == "+9779841234567"

    # 3. Re-publishing (close then open again) sends ZERO duplicates
    client.patch(
        f"/api/v1/assignments/{draft['assignment_id']}/status",
        headers=_h("t_notify_1", "teacher"),
        json={"status": "closed"},
    )
    client.patch(
        f"/api/v1/assignments/{draft['assignment_id']}/status",
        headers=_h("t_notify_1", "teacher"),
        json={"status": "open"},
    )
    assert len(email_svc.calls) == 1
    assert len(wa_svc.calls) == 1

    # 4. Teacher status endpoint shows ACCEPTED (not DELIVERED!) and exposes NO raw email/phone
    status_res = client.get(
        f"/api/v1/teacher/assignments/{draft['assignment_id']}/guardian-notifications",
        headers=_h("t_notify_1", "teacher"),
    )
    assert status_res.status_code == 200
    body = status_res.json()
    assert body["channels"]["email"]["sent"] == 1
    assert body["channels"]["email"]["delivered"] == 0
    assert body["channels"]["whatsapp"]["sent"] == 1
    assert body["channels"]["whatsapp"]["delivered"] == 0
    raw_json = json.dumps(body)
    assert "sita@example.com" not in raw_json
    assert "+9779841234567" not in raw_json

    # Other teacher cannot view status (403)
    other_res = client.get(
        f"/api/v1/teacher/assignments/{draft['assignment_id']}/guardian-notifications",
        headers=_h("t_other", "teacher"),
    )
    assert other_res.status_code == 403


def test_unverified_contacts_opt_outs_and_unconfigured_whatsapp(tmp_path: Path) -> None:
    email_svc = FakeEmailService(succeed=True)
    wa_svc = FakeWhatsAppService(status="NOT_CONFIGURED")
    app = _make_app(tmp_path, email_svc=email_svc, wa_svc=wa_svc)
    client = TestClient(app)

    cls = client.post(
        "/api/v1/classrooms",
        headers=_h("t_rules", "teacher"),
        json={"name": "Grade 6 Math", "subject": "Mathematics", "grade_level": "Grade 6"},
    ).json()

    # Student 1: verified email, verified WhatsApp (will get Email ACCEPTED, WhatsApp NOT_CONFIGURED)
    _setup_student_with_guardian(
        client,
        classroom_code=cls["invitation_code"],
        student_actor_id="stu_r1",
        student_name="Student One",
        guardian_name="Parent One",
        guardian_email="p1@example.com",
        email_verified=True,
        whatsapp_phone="+9779841000001",
        whatsapp_verified=True,
    )
    # Student 2: unverified email, unverified WhatsApp -> both SKIPPED
    _setup_student_with_guardian(
        client,
        classroom_code=cls["invitation_code"],
        student_actor_id="stu_r2",
        student_name="Student Two",
        guardian_name="Parent Two",
        guardian_email="p2@example.com",
        email_verified=False,
        whatsapp_phone="+9779841000002",
        whatsapp_verified=False,
    )
    # Student 3: verified email + verified WhatsApp, but opts out of email
    _, link3 = _setup_student_with_guardian(
        client,
        classroom_code=cls["invitation_code"],
        student_actor_id="stu_r3",
        student_name="Student Three",
        guardian_name="Parent Three",
        guardian_email="p3@example.com",
        email_verified=True,
        whatsapp_phone="+9779841000003",
        whatsapp_verified=True,
    )
    pref_res = client.patch(
        f"/api/v1/guardians/{link3}/preferences",
        headers=_h("stu_r3", "student"),
        json={"notify_email": False},
    )
    assert pref_res.status_code == 200
    assert pref_res.json()["notify_email"] is False

    a = _create_assignment(
        client,
        teacher_id="t_rules",
        classroom_id=cls["classroom_id"],
        title="Decimals Sheet",
        status_val="open",
    )

    summary = client.get(
        f"/api/v1/teacher/assignments/{a['assignment_id']}/guardian-notifications",
        headers=_h("t_rules", "teacher"),
    ).json()

    # Email: 1 accepted (p1), 2 skipped (p2 unverified, p3 opted out)
    assert summary["channels"]["email"]["sent"] == 1
    assert summary["channels"]["email"]["skipped"] == 2
    # WhatsApp: 2 NOT_CONFIGURED (p1 & p3 verified), 1 skipped (p2 unverified)
    assert summary["channels"]["whatsapp"]["not_configured"] == 2
    assert summary["channels"]["whatsapp"]["skipped"] == 1
    assert summary["channels"]["whatsapp"]["sent"] == 0


def test_provider_failure_exception_safety_and_retry_without_duplicates(tmp_path: Path) -> None:
    email_svc = FakeEmailService(succeed=False, permanent_error=False)
    wa_svc = FakeWhatsAppService(status="FAILED", permanent_error=False)
    app = _make_app(tmp_path, email_svc=email_svc, wa_svc=wa_svc)
    client = TestClient(app)

    cls = client.post(
        "/api/v1/classrooms",
        headers=_h("t_retry", "teacher"),
        json={"name": "Grade 7 Math", "subject": "Mathematics", "grade_level": "Grade 7"},
    ).json()

    _setup_student_with_guardian(
        client,
        classroom_code=cls["invitation_code"],
        student_actor_id="stu_ret_1",
        student_name="Retry Student",
        guardian_name="Retry Parent",
        guardian_email="retry@example.com",
        email_verified=True,
        whatsapp_phone="+9779841222222",
        whatsapp_verified=True,
    )

    # Even if provider raises an unexpected exception, assignment publication MUST succeed (201)
    email_svc.raise_exc = True
    a = _create_assignment(
        client,
        teacher_id="t_retry",
        classroom_id=cls["classroom_id"],
        title="Algebra Intro",
        status_val="open",
    )
    assert a["status"] == "open"

    before = client.get(
        f"/api/v1/teacher/assignments/{a['assignment_id']}/guardian-notifications",
        headers=_h("t_retry", "teacher"),
    ).json()
    assert before["totals"]["failed"] == 2
    assert before["totals"]["retryable_failed"] == 2

    # Recover email only, keep WhatsApp failing -> retry succeeds for email only
    email_svc.raise_exc = False
    email_svc.succeed = True
    r1 = client.post(
        f"/api/v1/teacher/assignments/{a['assignment_id']}/guardian-notifications/retry",
        headers=_h("t_retry", "teacher"),
    )
    assert r1.status_code == 200
    assert r1.json()["retried"] == 2
    assert r1.json()["succeeded"] == 1
    assert r1.json()["still_failed"] == 1

    # Now recover WhatsApp and retry again -> ONLY WhatsApp is retried; email is NOT duplicated!
    wa_svc.status = "ACCEPTED"
    r2 = client.post(
        f"/api/v1/teacher/assignments/{a['assignment_id']}/guardian-notifications/retry",
        headers=_h("t_retry", "teacher"),
    )
    assert r2.status_code == 200
    assert r2.json()["retried"] == 1
    assert r2.json()["succeeded"] == 1
    assert len(email_svc.calls) == 2  # initial failed + 1 retry (NOT 3!)


def test_signed_webhooks_upgrade_accepted_to_delivered(tmp_path: Path) -> None:
    email_svc = FakeEmailService(succeed=True)
    wa_svc = FakeWhatsAppService(status="ACCEPTED")
    app = _make_app(
        tmp_path,
        email_svc=email_svc,
        wa_svc=wa_svc,
        wa_verify_token="verify_tok_123",
        wa_app_secret="wa_secret_xyz",
        resend_webhook_secret="resend_secret_abc",
    )
    client = TestClient(app)

    # Meta webhook challenge verification
    ch_bad = client.get(
        "/api/v1/webhooks/whatsapp?hub.mode=subscribe&hub.verify_token=wrong&hub.challenge=999"
    )
    assert ch_bad.status_code == 403
    ch_ok = client.get(
        "/api/v1/webhooks/whatsapp?hub.mode=subscribe&hub.verify_token=verify_tok_123&hub.challenge=999"
    )
    assert ch_ok.status_code == 200
    assert ch_ok.json() == 999

    cls = client.post(
        "/api/v1/classrooms",
        headers=_h("t_hook", "teacher"),
        json={"name": "Grade 8 Math", "subject": "Mathematics", "grade_level": "Grade 8"},
    ).json()
    _setup_student_with_guardian(
        client,
        classroom_code=cls["invitation_code"],
        student_actor_id="stu_hk_1",
        student_name="Hook Student",
        guardian_name="Hook Parent",
        guardian_email="hook@example.com",
        email_verified=True,
        whatsapp_phone="+9779841333333",
        whatsapp_verified=True,
    )
    a = _create_assignment(
        client,
        teacher_id="t_hook",
        classroom_id=cls["classroom_id"],
        title="Geometry Proofs",
        status_val="open",
    )

    # Invalid signatures rejected (403)
    wa_body = json.dumps(
        {
            "entry": [
                {
                    "changes": [
                        {
                            "value": {
                                "statuses": [{"id": "wamid.test_1", "status": "delivered"}]
                            }
                        }
                    ]
                }
            ]
        }
    ).encode("utf-8")
    assert (
        client.post(
            "/api/v1/webhooks/whatsapp",
            content=wa_body,
            headers={"Content-Type": "application/json", "X-Hub-Signature-256": "sha256=bad"},
        ).status_code
        == 403
    )

    wa_sig = "sha256=" + hmac.new(b"wa_secret_xyz", wa_body, hashlib.sha256).hexdigest()
    wa_ok = client.post(
        "/api/v1/webhooks/whatsapp",
        content=wa_body,
        headers={"Content-Type": "application/json", "X-Hub-Signature-256": wa_sig},
    )
    assert wa_ok.status_code == 200
    assert wa_ok.json()["processed"] == 1

    re_body = json.dumps({"type": "email.delivered", "data": {"email_id": "re_msg_1"}}).encode("utf-8")
    assert (
        client.post(
            "/api/v1/webhooks/resend",
            content=re_body,
            headers={"Content-Type": "application/json", "X-Resend-Signature": "bad"},
        ).status_code
        == 403
    )
    re_sig = hmac.new(b"resend_secret_abc", re_body, hashlib.sha256).hexdigest()
    re_ok = client.post(
        "/api/v1/webhooks/resend",
        content=re_body,
        headers={"Content-Type": "application/json", "X-Resend-Signature": re_sig},
    )
    assert re_ok.status_code == 200
    assert re_ok.json()["processed"] == 1

    after = client.get(
        f"/api/v1/teacher/assignments/{a['assignment_id']}/guardian-notifications",
        headers=_h("t_hook", "teacher"),
    ).json()
    assert after["channels"]["email"]["delivered"] == 1
    assert after["channels"]["whatsapp"]["delivered"] == 1


def test_whatsapp_verification_never_overwrites_existing_verified_number(tmp_path: Path) -> None:
    app = _make_app(tmp_path)
    client = TestClient(app)

    cls = client.post(
        "/api/v1/classrooms",
        headers=_h("t_wv", "teacher"),
        json={"name": "Grade 5B", "subject": "Mathematics", "grade_level": "Grade 5"},
    ).json()
    _, link_id = _setup_student_with_guardian(
        client,
        classroom_code=cls["invitation_code"],
        student_actor_id="stu_wv_1",
        student_name="Verify Kid",
        guardian_name="Verify Parent",
        guardian_email="wv@example.com",
        email_verified=True,
        whatsapp_phone="+9779841999999",
        whatsapp_verified=True,
    )

    svc = GuardianNotificationService(app.state.db_manager)
    summary, code = svc.request_whatsapp_verification(
        guardian_link_id=link_id,
        raw_phone="9801234567",
        actor_id="stu_wv_1",
    )
    assert summary["link_id"] == link_id
    assert len(code) == 6

    # Existing verified number MUST still be +9779841999999 before confirmation!
    with app.state.db_manager.transaction() as conn:
        row = conn.execute(
            "SELECT whatsapp_phone_e164, is_whatsapp_verified, pending_whatsapp_phone_e164 FROM student_guardian_links WHERE link_id = ?",
            (link_id,),
        ).fetchone()
    assert row["whatsapp_phone_e164"] == "+9779841999999"
    assert row["is_whatsapp_verified"] == 1
    assert row["pending_whatsapp_phone_e164"] == "+9779801234567"

    # Confirming with the valid code promotes the pending number
    confirm = client.post(
        f"/api/v1/guardians/{link_id}/whatsapp/confirm",
        headers=_h("stu_wv_1", "student"),
        json={"code": code},
    )
    assert confirm.status_code == 200
    assert confirm.json()["is_whatsapp_verified"] is True

    with app.state.db_manager.transaction() as conn:
        row2 = conn.execute(
            "SELECT whatsapp_phone_e164, pending_whatsapp_phone_e164 FROM student_guardian_links WHERE link_id = ?",
            (link_id,),
        ).fetchone()
    assert row2["whatsapp_phone_e164"] == "+9779801234567"
    assert row2["pending_whatsapp_phone_e164"] is None
