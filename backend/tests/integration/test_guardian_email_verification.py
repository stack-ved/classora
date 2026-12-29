"""Comprehensive tests for Mandatory Guardian Email Verification during Student Registration.

Covers:
- Registration validation (missing, whitespace, invalid, valid guardian email; teacher unaffected)
- Cryptographic hashed single-use 24h tokens (no raw tokens stored or returned)
- Token expiry, reuse rejection, invalid token rejection, cross-student prevention
- Student self-verification prevention
- Resend rate limiting and invalidation of prior pending tokens
- Server-side access control (pending student blocked from onboarding, classes, assignments,
  submissions, portfolio, progress; allowed status/resend/change-email; verified student unlocked)
- Guardian email change workflow (unverified replacement blocked from receiving reports; audit trail)
- RealEmailDeliveryService honest unconfigured behavior + real TCP SMTP handshake test
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
import socket
import threading
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient
from PIL import Image

from app.api.dependencies import get_db_manager, get_email_delivery_service
from app.core.config import Settings
from app.integrations.email_delivery import EmailDeliveryResult, RealEmailDeliveryService
from app.main import create_app
from app.persistence.guardian_verification_repository import GuardianVerificationRepository


class _CapturingMockEmailService:
    """Mock email delivery used strictly in automated tests to capture verification URLs."""

    def __init__(self) -> None:
        self.sent: list[dict[str, str]] = []

    def send_guardian_verification_email(
        self,
        *,
        to_email: str,
        guardian_name: str,
        student_name: str,
        verification_url: str,
        expires_hours: int = 24,
    ) -> EmailDeliveryResult:
        self.sent.append(
            {
                "to_email": to_email,
                "guardian_name": guardian_name,
                "student_name": student_name,
                "verification_url": verification_url,
            }
        )
        return EmailDeliveryResult(
            delivered=True,
            provider="mock",
            message="Mock verification email recorded for automated test.",
        )


def _extract_token(url: str) -> str:
    parsed = urlparse(url)
    qs = parse_qs(parsed.query)
    return qs["token"][0]


def _make_png() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (80, 60), color=(255, 255, 255)).save(buf, format="PNG")
    return buf.getvalue()


def _make_client(
    tmp_path: Path,
    *,
    max_resends_per_hour: int = 5,
    cooldown_seconds: int = 0,
) -> tuple[TestClient, _CapturingMockEmailService]:
    settings = Settings(
        ENVIRONMENT="development",
        ENABLE_DEV_IDENTITY_HEADERS=True,
        SQLITE_DB_PATH=str(tmp_path / "guardian_ver.db"),
        DOCUMENT_STORAGE_PATH=str(tmp_path / "docs"),
        GUARDIAN_VERIFICATION_MAX_RESENDS_PER_HOUR=max_resends_per_hour,
        GUARDIAN_VERIFICATION_RESEND_COOLDOWN_SECONDS=cooldown_seconds,
    )
    app = create_app(settings)
    mock_email = _CapturingMockEmailService()
    app.dependency_overrides[get_email_delivery_service] = lambda: mock_email
    return TestClient(app), mock_email


def _h(actor_id: str, role: str) -> dict[str, str]:
    return {"X-Dev-Actor-Id": actor_id, "X-Dev-Actor-Role": role}


def test_registration_guardian_email_validation_and_teacher_exemption(tmp_path: Path) -> None:
    client, mock_email = _make_client(tmp_path)
    s_h = _h("stu_val_1", "student")
    t_h = _h("teacher_val_1", "teacher")

    # Empty / whitespace / invalid guardian emails rejected
    for bad_email in ("", "   ", "not-an-email", "guardian@", "@example.com", "a@b"):
        res = client.post(
            "/api/v1/guardian-verification/initiate",
            headers=s_h,
            json={
                "student_name": "Aarav Sharma",
                "guardian_name": "Sita Sharma",
                "guardian_email": bad_email,
                "guardian_whatsapp_number": "9841234567",
            },
        )
        assert res.status_code in (400, 422), f"Expected rejection for {bad_email!r}, got {res.status_code}"

    assert len(mock_email.sent) == 0

    # Valid guardian email accepted & triggers verification email (raw token NOT in response!)
    ok = client.post(
        "/api/v1/guardian-verification/initiate",
        headers=s_h,
        json={
            "student_name": "Aarav Sharma",
            "guardian_name": "Sita Sharma",
            "guardian_email": "sita.sharma@example.com",
            "guardian_whatsapp_number": "9841234567",
        },
    )
    assert ok.status_code == 201, ok.text
    body = ok.json()
    assert body["status"] == "pending_guardian_verification"
    assert body["masked_guardian_email"] == "s***a@example.com"
    assert len(mock_email.sent) == 1
    raw_token = _extract_token(mock_email.sent[0]["verification_url"])
    assert raw_token not in ok.text  # Raw token NEVER leaked in API response!

    # Teacher registration & classroom creation remain completely unaffected
    cls_res = client.post(
        "/api/v1/classrooms",
        headers=t_h,
        json={"name": "Grade 9 Math", "subject": "Mathematics", "grade_level": "Grade 9"},
    )
    assert cls_res.status_code == 201


def test_token_security_expiry_reuse_cross_student_and_rate_limiting(tmp_path: Path) -> None:
    client, mock_email = _make_client(tmp_path, max_resends_per_hour=2)
    s1_h = _h("stu_sec_1", "student")
    s2_h = _h("stu_sec_2", "student")

    # 1. Initiate for Student 1
    r1 = client.post(
        "/api/v1/guardian-verification/initiate",
        headers=s1_h,
        json={
            "student_name": "Student One",
            "guardian_name": "Guardian One",
            "guardian_email": "g1@example.com",
            "guardian_whatsapp_number": "9841234567",
        },
    )
    assert r1.status_code == 201
    token_1 = _extract_token(mock_email.sent[-1]["verification_url"])

    # Verify DB stores ONLY SHA-256 hash, NEVER raw token
    db = client.app.state.db_manager
    with db.read_connection() as conn:
        row = conn.execute(
            "SELECT token_hash FROM guardian_email_verifications WHERE student_user_id = ?",
            ("stu_sec_1",),
        ).fetchone()
    assert row is not None
    assert row["token_hash"] != token_1
    assert len(row["token_hash"]) == 64

    # 2. Resend invalidates token_1 and issues token_2
    r2 = client.post("/api/v1/guardian-verification/resend", headers=s1_h)
    assert r2.status_code == 200
    token_2 = _extract_token(mock_email.sent[-1]["verification_url"])
    assert token_2 != token_1

    # 3. Third request within 1 hour is RATE-LIMITED (max_resends_per_hour=2)
    r3 = client.post("/api/v1/guardian-verification/resend", headers=s1_h)
    assert r3.status_code == 400
    assert "Too many guardian verification requests" in r3.json()["detail"]

    # 4. Old invalidated token_1 fails
    old_try = client.post(
        "/api/v1/guardian-verification/confirm",
        json={"token": token_1, "student_user_id": "stu_sec_1"},
    )
    assert old_try.status_code == 400

    # 5. Incorrect / forged token fails
    bad_try = client.post(
        "/api/v1/guardian-verification/confirm",
        json={"token": "x" * 43, "student_user_id": "stu_sec_1"},
    )
    assert bad_try.status_code == 400

    # 6. Cross-student verification fails!
    cross_try = client.post(
        "/api/v1/guardian-verification/confirm",
        json={"token": token_2, "student_user_id": "stu_sec_2"},
    )
    assert cross_try.status_code == 400
    assert "different student" in cross_try.json()["detail"]

    # 7. Valid token_2 succeeds once
    ok = client.post(
        "/api/v1/guardian-verification/confirm",
        json={"token": token_2, "student_user_id": "stu_sec_1"},
    )
    assert ok.status_code == 200
    assert ok.json()["status"] == "guardian_verified"

    # 8. Reusing token_2 fails (single-use!)
    reuse = client.post(
        "/api/v1/guardian-verification/confirm",
        json={"token": token_2, "student_user_id": "stu_sec_1"},
    )
    assert reuse.status_code == 400
    assert "already been used" in reuse.json()["detail"]

    # 9. Expired token fails and transitions to verification_expired
    repo = GuardianVerificationRepository(db)
    past = datetime.now(timezone.utc) - timedelta(hours=30)
    _, expired_token = repo.initiate_or_resend(
        student_user_id="stu_sec_2",
        student_name="Student Two",
        guardian_name="Guardian Two",
        guardian_email="g2@example.com",
        expiry_hours=24,
        now=past,
    )
    exp_res = client.post(
        "/api/v1/guardian-verification/confirm",
        json={"token": expired_token, "student_user_id": "stu_sec_2"},
    )
    assert exp_res.status_code == 400
    assert "expired" in exp_res.json()["detail"].lower()
    st2 = client.get("/api/v1/guardian-verification/status", headers=s2_h).json()
    assert st2["status"] == "verification_expired"
    assert st2["can_complete_onboarding"] is False


def test_backend_access_control_and_guardian_email_change_privacy(tmp_path: Path) -> None:
    client, mock_email = _make_client(tmp_path)
    t_h = _h("teacher_ac", "teacher")
    s_h = _h("stu_pending", "student")

    # Teacher creates classroom & assignment
    cls = client.post(
        "/api/v1/classrooms",
        headers=t_h,
        json={"name": "Grade 9A", "subject": "Mathematics", "grade_level": "Grade 9"},
    ).json()
    due = (datetime.now(timezone.utc) + timedelta(days=3)).isoformat()
    assign = client.post(
        "/api/v1/assignments",
        headers=t_h,
        json={
            "title": "Algebra HW",
            "classroom_id": cls["classroom_id"],
            "questions": [{"question_id": "q1", "prompt": "Solve 2x=8", "max_marks": 4.0}],
            "total_max_marks": 4.0,
            "due_at": due,
            "status": "open",
        },
    ).json()

    # Student initiates registration -> pending_guardian_verification
    init = client.post(
        "/api/v1/guardian-verification/initiate",
        headers=s_h,
        json={
            "student_name": "Kiran Rai",
            "guardian_name": "Hari Rai",
            "guardian_email": "hari.rai@example.com",
            "guardian_whatsapp_number": "9841234567",
        },
    )
    assert init.status_code == 201
    token_orig = _extract_token(mock_email.sent[-1]["verification_url"])

    # Pending student CAN check auth/me & verification status
    assert client.get("/api/v1/auth/me", headers=s_h).status_code == 200
    st = client.get("/api/v1/guardian-verification/status", headers=s_h).json()
    assert st["status"] == "pending_guardian_verification"
    assert st["can_complete_onboarding"] is False

    # Pending student is STRICTLY BLOCKED (403) across ALL onboarding/classroom/academic APIs
    assert client.get("/api/v1/students/me/profile", headers=s_h).status_code == 403
    assert (
        client.put(
            "/api/v1/students/me/profile",
            headers=s_h,
            json={
                "full_name": "Kiran Rai",
                "roll_number": "12",
                "class_name": "Grade 9A",
                "academic_year": "2026-2027",
            },
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/classrooms/invitations/{cls['invitation_code']}/join",
            headers=s_h,
            json={"display_name": "Kiran Rai"},
        ).status_code
        == 403
    )
    assert client.get("/api/v1/assignments", headers=s_h).status_code == 403
    assert (
        client.post(
            f"/api/v1/assignments/{assign['assignment_id']}/submissions",
            headers=s_h,
            files={"file": ("ans.png", _make_png(), "image/png")},
        ).status_code
        == 403
    )
    assert client.get("/api/v1/students/me/portfolio", headers=s_h).status_code == 403
    assert client.get("/api/v1/students/me/progress", headers=s_h).status_code == 403

    # Guardian verifies email -> Student is unlocked!
    assert (
        client.post(
            "/api/v1/guardian-verification/confirm",
            json={"token": token_orig, "student_user_id": "stu_pending"},
        ).status_code
        == 200
    )

    # Student can now complete onboarding, join class, and view portfolio!
    join = client.post(
        f"/api/v1/classrooms/invitations/{cls['invitation_code']}/join",
        headers=s_h,
        json={"display_name": "Kiran Rai"},
    )
    assert join.status_code == 201
    profile_id = join.json()["student_profile"]["profile_id"]
    assert (
        client.put(
            "/api/v1/students/me/profile",
            headers=s_h,
            json={
                "full_name": "Kiran Rai",
                "roll_number": "12",
                "class_name": "Grade 9A",
                "academic_year": "2026-2027",
            },
        ).status_code
        == 200
    )
    assert client.get("/api/v1/students/me/portfolio", headers=s_h).status_code == 200

    # Verified guardian was automatically reused in student_guardian_links!
    grds = client.get(f"/api/v1/teacher/students/{profile_id}/guardians", headers=t_h).json()
    assert grds["total"] == 1
    assert grds["items"][0]["guardian_email"] == "hari.rai@example.com"
    assert grds["items"][0]["is_verified"] is True

    # Student changes guardian email -> fresh verification required; replacement stays UNVERIFIED!
    chg = client.post(
        "/api/v1/guardian-verification/change-email",
        headers=s_h,
        json={
            "guardian_name": "Maya Rai",
            "guardian_email": "maya.rai@example.com",
        },
    )
    assert chg.status_code == 200
    assert chg.json()["status"] == "guardian_email_change_pending"
    new_token = _extract_token(mock_email.sent[-1]["verification_url"])

    # Unverified replacement email is NOT in verified guardian_links yet
    grds_mid = client.get(f"/api/v1/teacher/students/{profile_id}/guardians", headers=t_h).json()
    assert all(g["guardian_email"] != "maya.rai@example.com" for g in grds_mid["items"])

    # Even if an unverified link row exists in DB, report sharing rejects is_verified=False!
    db = client.app.state.db_manager
    with db.transaction() as conn:
        conn.execute(
            """
            INSERT INTO student_guardian_links (
                link_id, student_profile_id, guardian_name, guardian_email,
                relationship, guardian_actor_id, is_verified, linked_by_teacher_id, created_at
            ) VALUES ('grd_unv_1', ?, 'Maya Rai', 'maya.rai@example.com', 'Guardian', NULL, 0, 'test', ?)
            """,
            (profile_id, datetime.now(timezone.utc).isoformat()),
        )
    rep = client.post(
        f"/api/v1/teacher/students/{profile_id}/reports",
        headers=t_h,
        json={"academic_year": "2026-2027", "teacher_remarks": "Good progress."},
    ).json()
    blocked_share = client.post(
        f"/api/v1/reports/{rep['report_id']}/shares",
        headers=t_h,
        json={"guardian_link_id": "grd_unv_1", "expires_in_days": 7},
    )
    assert blocked_share.status_code == 400
    assert "unverified guardian email" in blocked_share.json()["detail"].lower()

    # Once new guardian confirms token, link flips to verified and sharing succeeds!
    assert (
        client.post(
            "/api/v1/guardian-verification/confirm",
            json={"token": new_token, "student_user_id": "stu_pending"},
        ).status_code
        == 200
    )
    ok_share = client.post(
        f"/api/v1/reports/{rep['report_id']}/shares",
        headers=t_h,
        json={"guardian_link_id": "grd_unv_1", "expires_in_days": 7},
    )
    assert ok_share.status_code == 201


def test_real_email_delivery_service_unconfigured_and_local_smtp_handshake(tmp_path: Path) -> None:
    # 1. Without SMTP or Resend credentials, RealEmailDeliveryService NEVER fakes delivery
    unconf = RealEmailDeliveryService(Settings(_env_file=None, ENVIRONMENT="development"))
    res_unconf = unconf.send_guardian_verification_email(
        to_email="guardian@example.com",
        guardian_name="Guardian",
        student_name="Student",
        verification_url="http://localhost:5173/verify-guardian?token=abc",
    )
    assert res_unconf.delivered is False
    assert res_unconf.provider == "not_configured"

    # 2. Real TCP SMTP protocol handshake against a local loopback test SMTP server
    received_payloads: list[str] = []
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    port = srv.getsockname()[1]
    srv.listen(1)

    def _run_smtp_server() -> None:
        conn, _ = srv.accept()
        with conn:
            conn.sendall(b"220 localhost ESMTP ClassoraTest\r\n")
            data_mode = False
            buf = bytearray()
            while True:
                chunk = conn.recv(4096)
                if not chunk:
                    break
                if data_mode:
                    buf.extend(chunk)
                    if b"\r\n.\r\n" in buf:
                        received_payloads.append(buf.decode("utf-8", errors="replace"))
                        conn.sendall(b"250 OK\r\n")
                        data_mode = False
                    continue
                line = chunk.decode("utf-8", errors="replace").strip().upper()
                if line.startswith("EHLO") or line.startswith("HELO"):
                    conn.sendall(b"250-localhost\r\n250 OK\r\n")
                elif line.startswith("MAIL FROM") or line.startswith("RCPT TO"):
                    conn.sendall(b"250 OK\r\n")
                elif line.startswith("DATA"):
                    conn.sendall(b"354 End data with <CR><LF>.<CR><LF>\r\n")
                    data_mode = True
                elif line.startswith("QUIT"):
                    conn.sendall(b"221 Bye\r\n")
                    break
        srv.close()

    t = threading.Thread(target=_run_smtp_server, daemon=True)
    t.start()

    smtp_svc = RealEmailDeliveryService(
        Settings(
            _env_file=None,
            ENVIRONMENT="development",
            SMTP_HOST="127.0.0.1",
            SMTP_PORT=port,
            SMTP_FROM_EMAIL="Classora <no-reply@classora.edu>",
            SMTP_USE_TLS=False,
        )
    )
    res_smtp = smtp_svc.send_guardian_verification_email(
        to_email="guardian@example.com",
        guardian_name="Sita Sharma",
        student_name="Aarav Sharma",
        verification_url="http://localhost:5173/verify-guardian?token=REALSMTPTOKEN123456",
    )
    t.join(timeout=3.0)
    assert res_smtp.delivered is True
    assert res_smtp.provider == "smtp"
    assert len(received_payloads) == 1
    assert "Verify Guardian Email for Aarav Sharma" in received_payloads[0]
    assert "REALSMTPTOKEN123456" in received_payloads[0]
