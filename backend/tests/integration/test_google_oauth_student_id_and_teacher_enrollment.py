"""Comprehensive tests for Google OAuth Guardian Gate, Random Non-Sequential Student IDs,
Secure Profile Photo Upload, and Teacher Student-ID Classroom Enrollment.
"""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
import re
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient
from PIL import Image

from app.api.dependencies import get_email_delivery_service
from app.core.config import Settings
from app.integrations.email_delivery import EmailDeliveryResult
from app.main import create_app
from app.persistence.classroom_repositories import StudentProfileRepository


class _MockEmailService:
    def __init__(self) -> None:
        self.urls: list[str] = []

    def send_guardian_verification_email(
        self,
        *,
        to_email: str,
        guardian_name: str,
        student_name: str,
        verification_url: str,
        expires_hours: int = 24,
    ) -> EmailDeliveryResult:
        self.urls.append(verification_url)
        return EmailDeliveryResult(delivered=True, provider="mock", message="Mock sent.")


def _make_png() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (96, 96), color=(30, 90, 180)).save(buf, format="PNG")
    return buf.getvalue()


def _make_client(tmp_path: Path) -> tuple[TestClient, _MockEmailService]:
    settings = Settings(
        ENVIRONMENT="development",
        ENABLE_DEV_IDENTITY_HEADERS=True,
        SQLITE_DB_PATH=str(tmp_path / "oauth_enroll.db"),
        DOCUMENT_STORAGE_PATH=str(tmp_path / "uploads"),
    )
    app = create_app(settings)
    mock_email = _MockEmailService()
    app.dependency_overrides[get_email_delivery_service] = lambda: mock_email
    return TestClient(app), mock_email


def _h(actor_id: str, role: str) -> dict[str, str]:
    return {"X-Dev-Actor-Id": actor_id, "X-Dev-Actor-Role": role}


def test_google_oauth_student_cannot_bypass_guardian_verification_and_no_duplicates(
    tmp_path: Path,
) -> None:
    client, mock_email = _make_client(tmp_path)
    s_h = _h("google_stu_1", "student")

    # 1. Google OAuth student selects role='student' via POST /api/v1/auth/role
    r_role = client.post("/api/v1/auth/role", headers=s_h, json={"role": "student"})
    assert r_role.status_code == 200

    # Student MUST immediately enter pending_guardian_verification on the backend!
    st = client.get("/api/v1/guardian-verification/status", headers=s_h).json()
    assert st["status"] == "pending_guardian_verification"
    assert st["can_complete_onboarding"] is False

    # Student CANNOT bypass into assignments, portfolio, or profile!
    assert client.get("/api/v1/assignments", headers=s_h).status_code == 403
    assert client.get("/api/v1/students/me/portfolio", headers=s_h).status_code == 403
    assert client.get("/api/v1/students/me/profile", headers=s_h).status_code == 403

    # 2. Student submits guardian email -> Resend/email triggered -> guardian confirms
    r_init = client.post(
        "/api/v1/guardian-verification/initiate",
        headers=s_h,
        json={
            "student_name": "Google Student",
            "guardian_name": "Google Guardian",
            "guardian_email": "guardian.google@example.com",
            "guardian_whatsapp_number": "9841234567",
        },
    )
    assert r_init.status_code == 201
    token = parse_qs(urlparse(mock_email.urls[-1]).query)["token"][0]
    assert (
        client.post(
            "/api/v1/guardian-verification/confirm",
            json={"token": token, "student_user_id": "google_stu_1"},
        ).status_code
        == 200
    )

    # 3. Repeated OAuth onboarding gate calls NEVER create duplicate profiles and NEVER reset verified state!
    db = client.app.state.db_manager
    repo = StudentProfileRepository(db)
    p1 = repo.ensure_google_student_onboarding_gate(
        "google_stu_1", email="google.stu@example.com", display_name="Google Student"
    )
    p2 = repo.ensure_google_student_onboarding_gate(
        "google_stu_1", email="google.stu@example.com", display_name="Google Student"
    )
    assert p1.profile_id == p2.profile_id
    assert p1.public_student_id == p2.public_student_id
    assert p2.guardian_verification_status == "guardian_verified"


def test_random_student_id_immutability_photo_upload_and_teacher_enrollment(
    tmp_path: Path,
) -> None:
    client, mock_email = _make_client(tmp_path)
    t1_h = _h("teacher_enroll_1", "teacher")
    t2_h = _h("teacher_enroll_2", "teacher")
    s1_h = _h("stu_enroll_1", "student")
    s2_h = _h("stu_enroll_2", "student")

    # Teacher 1 creates classroom
    cls = client.post(
        "/api/v1/classrooms",
        headers=t1_h,
        json={"name": "Grade 10 Math A", "subject": "Mathematics", "grade_level": "Grade 10"},
    ).json()
    cls_id = cls["classroom_id"]

    # Student 1 starts onboarding (unverified initially)
    assert client.post("/api/v1/auth/role", headers=s1_h, json={"role": "student"}).status_code == 200
    db = client.app.state.db_manager
    p1_raw = StudentProfileRepository(db).get_by_actor_id("stu_enroll_1")
    assert p1_raw is not None and p1_raw.public_student_id is not None
    pub_id_1 = p1_raw.public_student_id
    assert re.fullmatch(r"^CLS-[A-Z0-9]{8}$", pub_id_1)

    # Unverified student CANNOT be enrolled by teacher
    unv_enroll = client.post(
        f"/api/v1/classrooms/{cls_id}/enroll-student",
        headers=t1_h,
        json={"student_id": pub_id_1},
    )
    assert unv_enroll.status_code == 400
    assert unv_enroll.json()["error"] == "student_guardian_unverified"

    # Verify Student 1's guardian email
    r_init = client.post(
        "/api/v1/guardian-verification/initiate",
        headers=s1_h,
        json={
            "student_name": "Nisha Karki",
            "guardian_name": "Ramesh Karki",
            "guardian_email": "ramesh.karki@example.com",
            "guardian_whatsapp_number": "9841234567",
        },
    )
    assert r_init.status_code == 201
    tok = parse_qs(urlparse(mock_email.urls[-1]).query)["token"][0]
    assert (
        client.post(
            "/api/v1/guardian-verification/confirm",
            json={"token": tok, "student_user_id": "stu_enroll_1"},
        ).status_code
        == 200
    )

    # Verified student with INCOMPLETE profile still cannot be enrolled
    inc_enroll = client.post(
        f"/api/v1/classrooms/{cls_id}/enroll-student",
        headers=t1_h,
        json={"student_id": pub_id_1},
    )
    assert inc_enroll.status_code == 400
    assert inc_enroll.json()["error"] == "student_profile_incomplete"

    # Student 1 cannot modify public_student_id through profile update (422 extra_forbidden)
    tamper = client.put(
        "/api/v1/students/me/profile",
        headers=s1_h,
        json={
            "full_name": "Nisha Karki",
            "roll_number": "14",
            "academic_level": "Secondary",
            "class_name": "Grade 10",
            "academic_year": "2026-2027",
            "institution": "Classora High School",
            "public_student_id": "CLS-00000001",
        },
    )
    assert tamper.status_code == 422

    # Student 1 completes profile + uploads photo
    upd = client.put(
        "/api/v1/students/me/profile",
        headers=s1_h,
        json={
            "full_name": "Nisha Karki",
            "roll_number": "14",
            "academic_level": "Secondary",
            "class_name": "Grade 10",
            "section": "A",
            "academic_year": "2026-2027",
            "institution": "Classora High School",
        },
    )
    assert upd.status_code == 200
    assert upd.json()["public_student_id"] == pub_id_1  # Never regenerated!
    assert upd.json()["is_identity_complete"] is True
    profile_id_1 = upd.json()["profile_id"]

    # Reject non-image photo upload
    bad_photo = client.post(
        "/api/v1/students/me/photo",
        headers=s1_h,
        files={"file": ("hack.txt", b"not an image", "text/plain")},
    )
    assert bad_photo.status_code == 422

    # Valid PNG photo upload succeeds & is protected from other students
    ok_photo = client.post(
        "/api/v1/students/me/photo",
        headers=s1_h,
        files={"file": ("avatar.png", _make_png(), "image/png")},
    )
    assert ok_photo.status_code == 200
    assert ok_photo.json()["has_uploaded_photo"] is True
    assert client.get(f"/api/v1/students/{profile_id_1}/photo", headers=s1_h).status_code == 200
    assert client.get(f"/api/v1/students/{profile_id_1}/photo", headers=t1_h).status_code == 200
    assert client.get(f"/api/v1/students/{profile_id_1}/photo", headers=s2_h).status_code == 403

    # Teacher exact lookup returns accurate preview and NEVER exposes guardian_email!
    prev = client.get(f"/api/v1/teacher/students/lookup?student_id={pub_id_1}", headers=t1_h)
    assert prev.status_code == 200
    pbody = prev.json()
    assert pbody["full_name"] == "Nisha Karki"
    assert pbody["roll_number"] == "14"
    assert pbody["academic_level"] == "Secondary"
    assert pbody["guardian_verified"] is True
    assert pbody["can_be_enrolled"] is True
    assert "ramesh.karki@example.com" not in prev.text
    assert "guardian_email" not in pbody

    # Partial prefix search returns 404 (prevents Student ID enumeration!)
    assert (
        client.get(f"/api/v1/teacher/students/lookup?student_id={pub_id_1[:6]}", headers=t1_h).status_code
        == 404
    )

    # Unauthorized Teacher 2 CANNOT enroll Student 1 into Teacher 1's classroom (403 Forbidden)
    unauth = client.post(
        f"/api/v1/classrooms/{cls_id}/enroll-student",
        headers=t2_h,
        json={"student_id": pub_id_1},
    )
    assert unauth.status_code == 403
    assert unauth.json()["error"] == "classroom_owner_mismatch"

    # Owning Teacher 1 enrolls Student 1 -> 201, classroom count becomes 1
    enr = client.post(
        f"/api/v1/classrooms/{cls_id}/enroll-student",
        headers=t1_h,
        json={"student_id": pub_id_1},
    )
    assert enr.status_code == 201
    cls_after = client.get(f"/api/v1/classrooms/{cls_id}", headers=t1_h).json()
    assert cls_after["student_count"] == 1

    # Duplicate enrollment rejected (409 Conflict)
    dup_enr = client.post(
        f"/api/v1/classrooms/{cls_id}/enroll-student",
        headers=t1_h,
        json={"student_id": pub_id_1},
    )
    assert dup_enr.status_code == 409
    assert dup_enr.json()["error"] == "already_enrolled"

    # Second student gets a distinct non-sequential random CLS-XXXXXXXX ID
    assert client.post("/api/v1/auth/role", headers=s2_h, json={"role": "student"}).status_code == 200
    p2_raw = StudentProfileRepository(db).get_by_actor_id("stu_enroll_2")
    assert p2_raw is not None and p2_raw.public_student_id is not None
    assert re.fullmatch(r"^CLS-[A-Z0-9]{8}$", p2_raw.public_student_id)
    assert p2_raw.public_student_id != pub_id_1
