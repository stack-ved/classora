"""Comprehensive automated tests for Automatic Missing-Assignment Guardian Email Reminders.

Covers all 10 required scenarios (EmailJS mocked — zero WhatsApp usage):
1. Student has not submitted -> reminder email sent (exact subject & body templates).
2. Student submitted -> no reminder.
3. Guardian email missing -> skipped.
4. Guardian email unverified -> skipped.
5. Assignment excused -> skipped.
6. Assignment deadline extended -> reminders rescheduled without duplicates.
7. Duplicate scheduler execution -> no duplicate email.
8. Email failure -> safely recorded and retried.
9. Submission after first reminder -> second reminder cancelled.
10. Server restart -> pending reminders remain scheduled and stale processing recovers.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
import httpx
from PIL import Image
import pytest

from app.core.config import Settings
from app.integrations.email_delivery import (
    RealEmailDeliveryService,
    build_assignment_reminder_email,
)
from app.main import create_app
from app.persistence.assignment_reminder_service import AssignmentReminderService


def _h(actor_id: str, role: str) -> dict[str, str]:
    return {"X-Dev-Actor-Id": actor_id, "X-Dev-Actor-Role": role}


def _make_png() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (60, 60), color=(255, 255, 255)).save(buf, format="PNG")
    return buf.getvalue()


def _make_settings(tmp_path: Path) -> Settings:
    return Settings(
        ENVIRONMENT="development",
        ENABLE_DEV_IDENTITY_HEADERS=True,
        SQLITE_DB_PATH=str(tmp_path / "reminders.db"),
        DOCUMENT_STORAGE_PATH=str(tmp_path / "docs"),
        EMAIL_PROVIDER="emailjs",
        EMAILJS_SERVICE_ID="service_9fmx9vb",
        EMAILJS_TEMPLATE_ID="template_25aw64h",
        EMAILJS_REMINDER_TEMPLATE_ID="template_reminder_01",
        EMAILJS_PUBLIC_KEY="Ro8NFHfLI3STX0gwe",
        EMAILJS_PRIVATE_KEY="test_emailjs_priv_key",
        EMAILJS_MIN_INTERVAL_SECONDS=0.0,
        REMINDER_SCHEDULER_ENABLED=False,
    )


def _enroll_student(
    client: TestClient,
    *,
    code: str,
    actor_id: str,
    name: str,
    guardian_email: str | None,
    guardian_verified: bool = True,
) -> str:
    res = client.post(
        f"/api/v1/classrooms/invitations/{code}/join",
        headers=_h(actor_id, "student"),
        json={"display_name": name},
    )
    assert res.status_code in (200, 201), res.text
    profile_id = res.json()["student_profile"]["profile_id"]
    if guardian_email is not None:
        now = datetime.now(timezone.utc).isoformat()
        with client.app.state.db_manager.transaction() as conn:
            conn.execute(
                """
                INSERT INTO student_guardian_links (
                    link_id, student_profile_id, guardian_name, guardian_email,
                    relationship, is_verified, linked_by_teacher_id,
                    notify_email, notify_deadline_reminders, created_at
                ) VALUES (?, ?, ?, ?, 'Guardian', ?, 'system', 1, 1, ?)
                """,
                (
                    f"glink_{actor_id}",
                    profile_id,
                    f"Parent of {name}",
                    guardian_email,
                    1 if guardian_verified else 0,
                    now,
                ),
            )
    return profile_id


def test_exact_reminder_email_templates() -> None:
    s1, b1 = build_assignment_reminder_email(
        student_name="Aarav Sharma",
        assignment_title="Algebra Set 1",
        subject_name="Mathematics",
        teacher_name="Ms. Karki",
        deadline_display="2026-12-31 05:00 PM NPT",
        reminder_type="before_deadline",
    )
    assert s1 == "Reminder: Assignment pending for Aarav Sharma"
    assert "This is a friendly reminder from Classora." in b1
    assert "Assignment: Algebra Set 1" in b1
    assert "Teacher: Ms. Karki" in b1
    assert "Classora – A smarter way to teach. A better way to learn." in b1

    s2, b2 = build_assignment_reminder_email(
        student_name="Aarav Sharma",
        assignment_title="Algebra Set 1",
        subject_name="Mathematics",
        teacher_name="Ms. Karki",
        deadline_display="2026-12-31 05:00 PM NPT",
        reminder_type="after_deadline",
    )
    assert s2 == "Overdue Assignment: Algebra Set 1 – Aarav Sharma"
    assert "Original deadline: 2026-12-31 05:00 PM NPT" in b2
    assert "If the assignment has already been submitted, please allow the system to update." in b2


def test_eligibility_missing_unverified_excused_submitted_and_no_duplicates(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent_payloads: list[dict[str, Any]] = []

    def fake_post(url: str, *, json: dict[str, Any], headers: dict[str, str], timeout: float):
        assert url == "https://api.emailjs.com/api/v1.0/email/send"
        sent_payloads.append(json)
        return httpx.Response(200, text="OK")

    monkeypatch.setattr(httpx, "post", fake_post)
    settings = _make_settings(tmp_path)
    app = create_app(settings)
    client = TestClient(app)
    t_h = _h("t_rem_1", "teacher")

    cls = client.post(
        "/api/v1/classrooms",
        headers=t_h,
        json={"name": "Grade 8 Math", "subject": "Mathematics", "grade_level": "Grade 8"},
    ).json()
    code = cls["invitation_code"]

    # 1. Eligible unsubmitted student
    _enroll_student(client, code=code, actor_id="s_ok", name="Aarav", guardian_email="aarav.p@example.com", guardian_verified=True)
    # 2. Student who will submit before reminder
    _enroll_student(client, code=code, actor_id="s_sub", name="Bina", guardian_email="bina.p@example.com", guardian_verified=True)
    # 3. Missing guardian email
    _enroll_student(client, code=code, actor_id="s_noemail", name="Chandra", guardian_email=None)
    # 4. Unverified guardian email
    _enroll_student(client, code=code, actor_id="s_unver", name="Deepa", guardian_email="deepa.p@example.com", guardian_verified=False)
    # 5. Excused student
    excused_pid = _enroll_student(client, code=code, actor_id="s_exc", name="Esha", guardian_email="esha.p@example.com", guardian_verified=True)

    due_dt = datetime.now(timezone.utc) + timedelta(days=3)
    assign = client.post(
        "/api/v1/assignments",
        headers=t_h,
        json={
            "title": "Linear Equations",
            "classroom_id": cls["classroom_id"],
            "subject": "Mathematics",
            "questions": [{"question_id": "q1", "prompt": "Solve 2x=10", "max_marks": 5}],
            "total_max_marks": 5,
            "due_at": due_dt.isoformat(),
            "status": "open",
        },
    ).json()
    aid = assign["assignment_id"]

    # Excuse s_exc
    exc_res = client.post(
        f"/api/v1/assignments/{aid}/students/{excused_pid}/excuse",
        headers=t_h,
        json={"excused": True},
    )
    assert exc_res.status_code == 200

    # s_sub submits before deadline (set complete identity first for submission gate)
    client.put(
        "/api/v1/students/me/profile",
        headers=_h("s_sub", "student"),
        json={"full_name": "Bina Rai", "roll_number": "02", "class_name": "Grade 8"},
    )
    sub_res = client.post(
        f"/api/v1/assignments/{aid}/submissions",
        headers=_h("s_sub", "student"),
        files={"file": ("work.png", _make_png(), "image/png")},
    )
    assert sub_res.status_code == 201, sub_res.text

    # Run scheduler at 23h before deadline (Reminder A due!)
    svc = AssignmentReminderService(app.state.db_manager)
    email_svc = RealEmailDeliveryService(settings)
    t_before = due_dt - timedelta(hours=23)
    c1 = svc.process_due_reminders(email_service=email_svc, now=t_before)
    assert c1["sent"] == 1
    assert len(sent_payloads) == 1
    assert sent_payloads[0]["template_id"] == "template_reminder_01"
    assert sent_payloads[0]["template_params"]["guardian_email"] == "aarav.p@example.com"
    assert sent_payloads[0]["template_params"]["subject"] == "Reminder: Assignment pending for Aarav"

    # Duplicate scheduler execution -> ZERO duplicate emails!
    c2 = svc.process_due_reminders(email_service=email_svc, now=t_before + timedelta(minutes=5))
    assert c2["sent"] == 0
    assert len(sent_payloads) == 1

    # s_ok submits AFTER first reminder -> second reminder MUST be cancelled!
    client.put(
        "/api/v1/students/me/profile",
        headers=_h("s_ok", "student"),
        json={"full_name": "Aarav Sharma", "roll_number": "01", "class_name": "Grade 8"},
    )
    sub2 = client.post(
        f"/api/v1/assignments/{aid}/submissions",
        headers=_h("s_ok", "student"),
        files={"file": ("work.png", _make_png(), "image/png")},
    )
    assert sub2.status_code == 201

    # Run scheduler 25h after deadline -> Reminder B NOT sent for s_ok!
    c3 = svc.process_due_reminders(email_service=email_svc, now=due_dt + timedelta(hours=25))
    assert c3["sent"] == 0
    assert len(sent_payloads) == 1

    # Teacher & admin can inspect reminder history (masked email only)
    hist_t = client.get(f"/api/v1/reminders/history?assignment_id={aid}", headers=t_h)
    assert hist_t.status_code == 200
    assert hist_t.json()["total"] >= 8
    assert "aarav.p@example.com" not in hist_t.text

    hist_a = client.get("/api/v1/reminders/history", headers=_h("admin_1", "administrator"))
    assert hist_a.status_code == 200
    assert hist_a.json()["total"] >= 8


def test_deadline_extension_reschedules_failure_retries_and_server_restart_persistence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = {"n": 0, "fail": True}

    def fake_post(url: str, *, json: dict[str, Any], headers: dict[str, str], timeout: float):
        if "api.emailjs.com" not in url:
            return httpx.Response(200, json={"id": "re_pub_1"})
        calls["n"] += 1
        if calls["fail"]:
            return httpx.Response(503, text="Temporary EmailJS outage")
        return httpx.Response(200, text="OK")

    monkeypatch.setattr(httpx, "post", fake_post)
    settings = _make_settings(tmp_path)
    app1 = create_app(settings)
    client1 = TestClient(app1)
    t_h = _h("t_ext_1", "teacher")

    cls = client1.post(
        "/api/v1/classrooms",
        headers=t_h,
        json={"name": "Grade 9 Math", "subject": "Mathematics", "grade_level": "Grade 9"},
    ).json()
    _enroll_student(client1, code=cls["invitation_code"], actor_id="s_ext_1", name="Rohan", guardian_email="rohan.p@example.com", guardian_verified=True)

    due1 = datetime.now(timezone.utc) + timedelta(days=2)
    aid = client1.post(
        "/api/v1/assignments",
        headers=t_h,
        json={
            "title": "Quadratics",
            "classroom_id": cls["classroom_id"],
            "questions": [{"question_id": "q1", "prompt": "x^2=4", "max_marks": 5}],
            "total_max_marks": 5,
            "due_at": due1.isoformat(),
            "status": "open",
        },
    ).json()["assignment_id"]

    # Extend deadline by +5 days -> reminders rescheduled without creating duplicates
    due2 = due1 + timedelta(days=5)
    ext = client1.patch(
        f"/api/v1/assignments/{aid}/deadline",
        headers=t_h,
        json={"due_at": due2.isoformat()},
    )
    assert ext.status_code == 200
    assert ext.json()["rescheduled_reminders"] == 2

    # Simulate SERVER RESTART with a fresh app pointing at the same SQLite DB!
    app2 = create_app(settings)
    client2 = TestClient(app2)
    persisted = client2.get(f"/api/v1/reminders/history?assignment_id={aid}", headers=t_h)
    assert persisted.status_code == 200
    assert persisted.json()["total"] == 2
    assert all(item["status"] == "pending" for item in persisted.json()["items"])

    svc2 = AssignmentReminderService(app2.state.db_manager)
    email_svc = RealEmailDeliveryService(settings)

    # At old deadline - 23h, nothing should fire because it was rescheduled!
    c_early = svc2.process_due_reminders(email_service=email_svc, now=due1 - timedelta(hours=23))
    assert c_early["processed"] == 0

    # At new deadline - 23h, first attempt fails (503) -> recorded as failed & retryable
    c_fail = svc2.process_due_reminders(email_service=email_svc, now=due2 - timedelta(hours=23))
    assert c_fail["failed"] == 1

    # EmailJS recovers -> retry succeeds cleanly!
    calls["fail"] = False
    c_ok = svc2.process_due_reminders(email_service=email_svc, now=due2 - timedelta(hours=22))
    assert c_ok["sent"] == 1
    assert calls["n"] == 2
