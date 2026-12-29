"""End-to-End Integration Tests (Tests A–G) for Real Classroom Assignment Management,
Mandatory Student Identity, Class-Restricted Submission & Versioning, Permanent Digital
Student Portfolio, Practical Examination Mark Management, Guardian Progress PDF Reports,
and Multi-Year Historical Record Preservation.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

from app.core.config import Settings
from app.main import create_app


def _make_png_bytes() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (120, 80), color=(255, 255, 255)).save(buf, format="PNG")
    return buf.getvalue()


def _make_client(tmp_path: Path) -> TestClient:
    settings = Settings(
        ENVIRONMENT="development",
        ENABLE_DEV_IDENTITY_HEADERS=True,
        SQLITE_DB_PATH=str(tmp_path / "school_e2e.db"),
        DOCUMENT_STORAGE_PATH=str(tmp_path / "uploads"),
    )
    return TestClient(create_app(settings))


def _headers(actor_id: str, role: str) -> dict[str, str]:
    return {"X-Dev-Actor-Id": actor_id, "X-Dev-Actor-Role": role}


def _create_class_and_enroll(
    client: TestClient,
    *,
    teacher_id: str,
    class_name: str,
    student_id: str,
    full_name: str | None = None,
    roll_number: str | None = None,
    academic_year: str = "2026-2027",
) -> tuple[str, str]:
    """Create a classroom, enroll a student, and optionally complete their identity."""
    t_h = _headers(teacher_id, "teacher")
    s_h = _headers(student_id, "student")
    cls_res = client.post(
        "/api/v1/classrooms",
        headers=t_h,
        json={
            "name": class_name,
            "subject": "Mathematics",
            "grade_level": "Grade 9",
            "teacher_name": f"Teacher {teacher_id}",
        },
    )
    assert cls_res.status_code == 201, cls_res.text
    classroom = cls_res.json()

    join_res = client.post(
        f"/api/v1/classrooms/invitations/{classroom['invitation_code']}/join",
        headers=s_h,
        json={"display_name": full_name or student_id},
    )
    assert join_res.status_code == 201, join_res.text
    profile_id = join_res.json()["student_profile"]["profile_id"]

    if full_name and roll_number:
        id_res = client.put(
            "/api/v1/students/me/profile",
            headers=s_h,
            json={
                "full_name": full_name,
                "roll_number": roll_number,
                "class_name": class_name,
                "section": "A",
                "academic_year": academic_year,
                "institution": "Classora High School",
            },
        )
        assert id_res.status_code == 200, id_res.text

    return classroom["classroom_id"], profile_id


def test_a_and_b_assignment_creation_and_strict_class_isolation(tmp_path: Path) -> None:
    """Test A (Assignment Creation) + Test B (Strict Class Isolation)."""
    client = _make_client(tmp_path)
    t_h = _headers("teacher_a", "teacher")
    s_a_h = _headers("student_a", "student")
    s_b_h = _headers("student_b", "student")

    class_a_id, _ = _create_class_and_enroll(
        client,
        teacher_id="teacher_a",
        class_name="Grade 9A",
        student_id="student_a",
        full_name="Aarav Sharma",
        roll_number="01",
    )
    class_b_id, _ = _create_class_and_enroll(
        client,
        teacher_id="teacher_a",
        class_name="Grade 9B",
        student_id="student_b",
        full_name="Bina Thapa",
        roll_number="02",
    )

    # Reject assignment without mandatory classroom_id
    due = (datetime.now(timezone.utc) + timedelta(days=3)).isoformat()
    no_class = client.post(
        "/api/v1/assignments",
        headers=t_h,
        json={
            "title": "Orphan Assignment",
            "questions": [{"question_id": "q1", "prompt": "Solve 2x=6", "max_marks": 4.0}],
            "total_max_marks": 4.0,
            "due_at": due,
            "status": "open",
        },
    )
    assert no_class.status_code == 422

    # Create assignment for Class A (draft first, verify hidden from Student A)
    draft_res = client.post(
        "/api/v1/assignments",
        headers=t_h,
        json={
            "title": "Linear Equations Sheet",
            "description": "Show full working.",
            "subject": "Mathematics",
            "topic": "Linear Equations",
            "assessment_instructions": "Use algebraic transposition.",
            "academic_year": "2026-2027",
            "classroom_id": class_a_id,
            "questions": [{"question_id": "q1", "prompt": "Solve 2x + 4 = 10", "max_marks": 4.0}],
            "total_max_marks": 4.0,
            "due_at": due,
            "status": "draft",
        },
    )
    assert draft_res.status_code == 201, draft_res.text
    draft_id = draft_res.json()["assignment_id"]
    assert client.get("/api/v1/assignments", headers=s_a_h).json()["total"] == 0

    # Publish assignment for Class A
    pub_res = client.patch(
        f"/api/v1/assignments/{draft_id}/status",
        headers=t_h,
        json={"status": "open"},
    )
    assert pub_res.status_code == 200

    # Student A (enrolled in Class A) sees it; Student B (Class B) CANNOT view or submit it!
    s_a_list = client.get("/api/v1/assignments", headers=s_a_h).json()
    assert s_a_list["total"] == 1
    assert s_a_list["items"][0]["classroom_id"] == class_a_id
    assert s_a_list["items"][0]["subject"] == "Mathematics"
    assert s_a_list["items"][0]["topic"] == "Linear Equations"
    assert s_a_list["items"][0]["student_state"] == "open"

    s_b_list = client.get("/api/v1/assignments", headers=s_b_h).json()
    assert s_b_list["total"] == 0

    # Direct access & submission by Student B are rejected with 403
    assert client.get(f"/api/v1/assignments/{draft_id}", headers=s_b_h).status_code == 403
    sub_b = client.post(
        f"/api/v1/assignments/{draft_id}/submissions",
        headers=s_b_h,
        files={"file": ("work.png", _make_png_bytes(), "image/png")},
    )
    assert sub_b.status_code == 403
    assert class_b_id != class_a_id


def test_c_mandatory_student_identity_and_unique_roll_number(tmp_path: Path) -> None:
    """Test C: Submission rejected without full name & roll number; duplicate roll rejected."""
    client = _make_client(tmp_path)
    t_h = _headers("teacher_id", "teacher")
    s1_h = _headers("student_incomplete", "student")
    s2_h = _headers("student_dup_roll", "student")

    class_id, _ = _create_class_and_enroll(
        client,
        teacher_id="teacher_id",
        class_name="Grade 10A",
        student_id="student_incomplete",
        full_name=None,
        roll_number=None,
    )

    due = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
    a_res = client.post(
        "/api/v1/assignments",
        headers=t_h,
        json={
            "title": "Quadratics HW",
            "classroom_id": class_id,
            "questions": [{"question_id": "q1", "prompt": "Solve x^2 = 9", "max_marks": 5.0}],
            "total_max_marks": 5.0,
            "due_at": due,
            "status": "open",
        },
    )
    assert a_res.status_code == 201
    assign_id = a_res.json()["assignment_id"]

    # Attempt submission before completing identity -> 422
    blocked = client.post(
        f"/api/v1/assignments/{assign_id}/submissions",
        headers=s1_h,
        files={"file": ("hw.png", _make_png_bytes(), "image/png")},
    )
    assert blocked.status_code == 422
    assert "Complete your student profile" in blocked.json()["detail"]

    # Complete Student 1 identity
    ok_id = client.put(
        "/api/v1/students/me/profile",
        headers=s1_h,
        json={
            "full_name": "Kiran Gurung",
            "roll_number": "10A-07",
            "class_name": "Grade 10A",
            "section": "A",
            "academic_year": "2026-2027",
            "institution": "Classora High School",
        },
    )
    assert ok_id.status_code == 200
    assert ok_id.json()["is_identity_complete"] is True

    # Student 2 trying the same roll number in the same class/section/year -> 409
    dup_id = client.put(
        "/api/v1/students/me/profile",
        headers=s2_h,
        json={
            "full_name": "Another Student",
            "roll_number": "10A-07",
            "class_name": "Grade 10A",
            "section": "A",
            "academic_year": "2026-2027",
            "institution": "Classora High School",
        },
    )
    assert dup_id.status_code == 409

    # Now Student 1 CAN submit!
    sub_ok = client.post(
        f"/api/v1/assignments/{assign_id}/submissions",
        headers=s1_h,
        files={"file": ("hw.png", _make_png_bytes(), "image/png")},
    )
    assert sub_ok.status_code == 201, sub_ok.text


def test_d_e_f_g_portfolio_practicals_guardian_pdf_and_multi_year_history(
    tmp_path: Path,
) -> None:
    """Tests D (Submission + Portfolio), E (Practical Marks), F (Guardian PDF + Privacy),
    and G (Multi-Year Historical Records Preservation).
    """
    client = _make_client(tmp_path)
    t_h = _headers("teacher_main", "teacher")
    s_h = _headers("student_main", "student")

    class_id, profile_id = _create_class_and_enroll(
        client,
        teacher_id="teacher_main",
        class_name="Grade 9A",
        student_id="student_main",
        full_name="Maya Adhikari",
        roll_number="09",
        academic_year="2025-2026",
    )

    due = (datetime.now(timezone.utc) + timedelta(days=5)).isoformat()
    # Assignment in 2025-2026 with allow_resubmission=True
    a_2025 = client.post(
        "/api/v1/assignments",
        headers=t_h,
        json={
            "title": "Algebra Term 1",
            "subject": "Mathematics",
            "academic_year": "2025-2026",
            "classroom_id": class_id,
            "questions": [{"question_id": "q1", "prompt": "Solve 3x = 12", "max_marks": 10.0}],
            "total_max_marks": 10.0,
            "due_at": due,
            "allow_resubmission": True,
            "status": "open",
        },
    )
    assert a_2025.status_code == 201
    assign_id = a_2025.json()["assignment_id"]

    # Test D: Submit v1 then resubmit v2 (previous version preserved!)
    s1 = client.post(
        f"/api/v1/assignments/{assign_id}/submissions",
        headers=s_h,
        files={"file": ("v1.png", _make_png_bytes(), "image/png")},
    )
    assert s1.status_code == 201
    sub_id = s1.json()["submission"]["submission_id"]

    s2 = client.post(
        f"/api/v1/assignments/{assign_id}/submissions",
        headers=s_h,
        files={"file": ("v2.png", _make_png_bytes(), "image/png")},
    )
    assert s2.status_code == 201
    t_sub = client.get(f"/api/v1/submissions/{sub_id}", headers=t_h).json()
    assert t_sub["version_number"] == 2
    assert t_sub["previous_versions_count"] == 1

    # Teacher reviews, approves, and releases 8.5 / 10
    assert (
        client.post(f"/api/v1/teacher/submissions/{sub_id}/review/start", headers=t_h).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/teacher/submissions/{sub_id}/review",
            headers=t_h,
            json={
                "ocr_corrections": [],
                "question_adjustments": [
                    {
                        "question_id": "q1",
                        "confirmed_marks": 8.5,
                        "max_marks": 10.0,
                        "adjustment_reason": "Clear steps, minor arithmetic slip.",
                    }
                ],
                "confirmed_total_marks": 8.5,
                "max_marks": 10.0,
                "teacher_feedback": "Very good algebraic setup; double-check final division.",
            },
        ).status_code
        == 200
    )
    assert client.post(f"/api/v1/teacher/submissions/{sub_id}/review/approve", headers=t_h).status_code == 200
    assert client.post(f"/api/v1/teacher/submissions/{sub_id}/review/release", headers=t_h).status_code == 200

    # Test E: Practical examination creation, validation, draft vs approved, audit trail
    prac_res = client.post(
        f"/api/v1/classrooms/{class_id}/practicals",
        headers=t_h,
        json={
            "title": "Geometry Construction Practical",
            "subject": "Mathematics",
            "academic_year": "2025-2026",
            "exam_date": "2026-03-15",
            "criteria": [
                {"criterion_id": "prep", "name": "Preparation", "max_marks": 5},
                {"criterion_id": "proc", "name": "Procedure", "max_marks": 5},
                {"criterion_id": "exec", "name": "Practical execution", "max_marks": 5},
                {"criterion_id": "obs", "name": "Observation", "max_marks": 5},
                {"criterion_id": "viva", "name": "Viva and explanation", "max_marks": 5},
            ],
        },
    )
    assert prac_res.status_code == 201, prac_res.text
    practical_id = prac_res.json()["practical_id"]
    assert prac_res.json()["total_max_marks"] == 25.0

    # Sheet automatically lists Maya Adhikari with roll number 09
    sheet = client.get(f"/api/v1/practicals/{practical_id}/sheet", headers=t_h).json()
    assert len(sheet["entries"]) == 1
    assert sheet["entries"][0]["roll_number"] == "09"
    assert sheet["entries"][0]["total_marks"] is None  # Missing != 0!

    # Reject mark exceeding criterion max (6 > 5)
    bad_mark = client.put(
        f"/api/v1/practicals/{practical_id}/marks/{profile_id}",
        headers=t_h,
        json={
            "criterion_marks": {"prep": 6, "proc": 5, "exec": 5, "obs": 5, "viva": 5},
            "remarks": "Invalid mark",
            "approve": True,
        },
    )
    assert bad_mark.status_code == 400

    # Save draft first -> must NOT appear in student portfolio yet!
    draft_m = client.put(
        f"/api/v1/practicals/{practical_id}/marks/{profile_id}",
        headers=t_h,
        json={
            "criterion_marks": {"prep": 4, "proc": 5, "exec": None, "obs": 4, "viva": 5},
            "remarks": "Draft in progress",
            "approve": False,
        },
    )
    assert draft_m.status_code == 200
    assert draft_m.json()["total_marks"] is None  # Missing criterion keeps total NULL
    stu_port_before = client.get("/api/v1/students/me/portfolio", headers=s_h).json()
    assert len(stu_port_before["practical_records"]) == 0

    # Approve complete practical marks (22 / 25) -> appears in student portfolio!
    app_m = client.put(
        f"/api/v1/practicals/{practical_id}/marks/{profile_id}",
        headers=t_h,
        json={
            "criterion_marks": {"prep": 4, "proc": 5, "exec": 4, "obs": 4, "viva": 5},
            "remarks": "Accurate compass work and confident viva.",
            "approve": True,
        },
    )
    assert app_m.status_code == 200
    assert app_m.json()["total_marks"] == 22.0
    assert app_m.json()["status"] == "approved"

    # Revise approved mark -> creates audit log entry!
    rev_m = client.put(
        f"/api/v1/practicals/{practical_id}/marks/{profile_id}",
        headers=t_h,
        json={
            "criterion_marks": {"prep": 5, "proc": 5, "exec": 4, "obs": 4, "viva": 5},
            "remarks": "Rechecked preparation rubric; awarded 23/25.",
            "approve": True,
            "correction_reason": "Preparation step verified on re-check.",
        },
    )
    assert rev_m.status_code == 200
    assert rev_m.json()["total_marks"] == 23.0
    audits = client.get(
        f"/api/v1/teacher/audit-logs?student_profile_id={profile_id}", headers=t_h
    ).json()
    assert any(a["action"] == "revised_approved" for a in audits["items"])

    # Verify Student Digital Portfolio (Section A, B, C, D)
    port = client.get("/api/v1/students/me/portfolio?academic_year=2025-2026", headers=s_h).json()
    assert port["identity"]["full_name"] == "Maya Adhikari"
    assert port["identity"]["roll_number"] == "09"
    assert len(port["assignment_history"]) == 1
    assert port["assignment_history"][0]["teacher_approved_marks"] == 8.5
    assert port["assignment_history"][0]["suggested_ai_marks"] is None  # Hidden from student
    assert len(port["practical_records"]) == 1
    assert port["practical_records"][0]["total_marks"] == 23.0

    # Test F: Guardian link, progress report, PDF download, controlled share & revocation
    grd_res = client.post(
        f"/api/v1/teacher/students/{profile_id}/guardians",
        headers=t_h,
        json={
            "guardian_name": "Sita Adhikari",
            "guardian_email": "sita.guardian@example.com",
            "relationship": "Mother",
        },
    )
    assert grd_res.status_code == 201
    link_id = grd_res.json()["link_id"]

    rep_res = client.post(
        f"/api/v1/teacher/students/{profile_id}/reports",
        headers=t_h,
        json={
            "academic_year": "2025-2026",
            "classroom_id": class_id,
            "teacher_remarks": "Maya shows strong conceptual understanding and neat practical work.",
        },
    )
    assert rep_res.status_code == 201
    report_id = rep_res.json()["report_id"]

    # Download real PDF report
    pdf_res = client.get(f"/api/v1/reports/{report_id}/pdf", headers=t_h)
    assert pdf_res.status_code == 200
    assert pdf_res.headers["content-type"] == "application/pdf"
    assert pdf_res.content.startswith(b"%PDF")

    # Create revocable share bound to verified guardian
    share_res = client.post(
        f"/api/v1/reports/{report_id}/shares",
        headers=t_h,
        json={"guardian_link_id": link_id, "expires_in_days": 7},
    )
    assert share_res.status_code == 201
    token = share_res.json()["share_token"]
    share_id = share_res.json()["share_id"]

    # Unauthorized email is REJECTED (400)
    wrong_email = client.post(
        f"/api/v1/guardian/shared-reports/{token}/access",
        json={"guardian_email": "stranger@example.com"},
    )
    assert wrong_email.status_code == 400

    # Authorized guardian accesses report & downloads PDF
    ok_access = client.post(
        f"/api/v1/guardian/shared-reports/{token}/access",
        json={"guardian_email": "sita.guardian@example.com"},
    )
    assert ok_access.status_code == 200
    assert ok_access.json()["identity"]["full_name"] == "Maya Adhikari"
    ok_pdf = client.post(
        f"/api/v1/guardian/shared-reports/{token}/pdf",
        json={"guardian_email": "sita.guardian@example.com"},
    )
    assert ok_pdf.status_code == 200 and ok_pdf.content.startswith(b"%PDF")

    # Revoke share -> subsequent access is blocked!
    assert client.post(f"/api/v1/report-shares/{share_id}/revoke", headers=t_h).status_code == 200
    revoked_try = client.post(
        f"/api/v1/guardian/shared-reports/{token}/access",
        json={"guardian_email": "sita.guardian@example.com"},
    )
    assert revoked_try.status_code == 400

    # Test G: Student moves to next academic year (2026-2027, Grade 10A) -> 2025-2026 preserved!
    upd_year = client.put(
        "/api/v1/students/me/profile",
        headers=s_h,
        json={
            "full_name": "Maya Adhikari",
            "roll_number": "04",
            "class_name": "Grade 10A",
            "section": "A",
            "academic_year": "2026-2027",
            "institution": "Classora High School",
        },
    )
    assert upd_year.status_code == 200

    port_2025 = client.get("/api/v1/students/me/portfolio?academic_year=2025-2026", headers=s_h).json()
    port_2026 = client.get("/api/v1/students/me/portfolio?academic_year=2026-2027", headers=s_h).json()
    assert "2025-2026" in port_2025["available_academic_years"]
    assert "2026-2027" in port_2025["available_academic_years"]
    assert len(port_2025["assignment_history"]) == 1
    assert len(port_2025["practical_records"]) == 1
    assert len(port_2026["assignment_history"]) == 0
    assert len(port_2026["practical_records"]) == 0
