"""Tests for Step 6.4: Teacher Submission Tracking and Student Progress Dashboard."""

from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from app.core.config import Settings
from app.main import create_app


def _dev_headers(actor_id: str, role: str) -> dict[str, str]:
    return {"X-Dev-Actor-Id": actor_id, "X-Dev-Actor-Role": role}


def _make_png_bytes() -> bytes:
    img = Image.new("RGB", (240, 120), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.rectangle([10, 10, 230, 110], outline=(0, 0, 0), width=3)
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_app(tmp_path: Path):
    return create_app(
        Settings(
            ENVIRONMENT="development",
            ENABLE_DEV_IDENTITY_HEADERS=True,
            SQLITE_DB_PATH=str(tmp_path / "tracking.sqlite3"),
            DOCUMENT_STORAGE_PATH=str(tmp_path / "tracking_docs"),
        )
    )


def test_empty_classroom_overview_and_authorization(tmp_path: Path) -> None:
    client = TestClient(_make_app(tmp_path))
    t1 = _dev_headers("teacher_1", "teacher")
    t2 = _dev_headers("teacher_2", "teacher")
    s1 = _dev_headers("student_1", "student")

    cls_id = client.post(
        "/api/v1/classrooms",
        json={"name": "Empty Algebra", "subject": "Math", "grade_level": "Grade 8"},
        headers=t1,
    ).json()["classroom_id"]

    r_ov = client.get(f"/api/v1/teacher/classrooms/{cls_id}/overview", headers=t1)
    assert r_ov.status_code == 200
    ov = r_ov.json()
    assert ov["total_enrolled_students"] == 0
    assert ov["total_published_assignments"] == 0
    assert ov["total_submissions"] == 0
    assert ov["pending_submissions"] == 0
    assert ov["assignments"] == []

    # Teacher 2 and Student 1 cannot view Teacher 1's classroom overview (403)
    assert client.get(f"/api/v1/teacher/classrooms/{cls_id}/overview", headers=t2).status_code == 403
    assert client.get(f"/api/v1/teacher/classrooms/{cls_id}/overview", headers=s1).status_code == 403


def test_tracking_analytics_eligibility_filters_student_history_and_privacy(
    tmp_path: Path,
) -> None:
    client = TestClient(_make_app(tmp_path))
    t1 = _dev_headers("teacher_1", "teacher")
    t2 = _dev_headers("teacher_2", "teacher")
    s1 = _dev_headers("student_1", "student")
    s2 = _dev_headers("student_2", "student")
    s3 = _dev_headers("student_3", "student")

    # 1. Teacher 1 creates classroom; Student 1 & Student 2 enroll BEFORE publication
    cls = client.post(
        "/api/v1/classrooms",
        json={
            "name": "Grade 9 Algebra Track",
            "subject": "Mathematics",
            "grade_level": "Grade 9",
        },
        headers=t1,
    ).json()
    cls_id = cls["classroom_id"]
    code = cls["invitation_code"]

    j1 = client.post(
        f"/api/v1/classrooms/invitations/{code}/join",
        json={"display_name": "Aarav"},
        headers=s1,
    ).json()
    client.put(
        "/api/v1/students/me/profile",
        json={
            "full_name": "Aarav",
            "roll_number": "01",
            "class_name": "Grade 9 Algebra Track",
            "academic_year": "2026-2027",
        },
        headers=s1,
    )
    j2 = client.post(
        f"/api/v1/classrooms/invitations/{code}/join",
        json={"display_name": "Diya"},
        headers=s2,
    ).json()
    s1_profile_id = j1["student_profile"]["profile_id"]
    s1_code = j1["student_profile"]["student_code"]
    s2_code = j2["student_profile"]["student_code"]

    # 2. Teacher 1 publishes Assignment 1 (eligible: s1, s2 = 2)
    due = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
    a1_id = client.post(
        "/api/v1/assignments",
        json={
            "assignment_id": "trk_a1",
            "classroom_id": cls_id,
            "title": "Linear Equations Set 1",
            "description": "Show steps.",
            "questions": [{"question_id": "q1", "prompt": "Solve 2x = 6", "max_marks": 4.0}],
            "total_max_marks": 4.0,
            "due_at": due,
            "status": "open",
        },
        headers=t1,
    ).json()["assignment_id"]

    # 3. Student 3 joins AFTER Assignment 1 publication -> NOT eligible for trk_a1
    client.post(
        f"/api/v1/classrooms/invitations/{code}/join",
        json={"display_name": "Late Joiner"},
        headers=s3,
    )

    # 4. Student 1 submits trk_a1; Student 2 does NOT submit
    sub1_id = client.post(
        f"/api/v1/assignments/{a1_id}/submissions",
        files={"file": ("ans.png", _make_png_bytes(), "image/png")},
        headers=s1,
    ).json()["submission"]["submission_id"]

    # 5. Verify classroom overview counts (eligible=2, submitted=1, pending=1, awaiting_review=1)
    ov = client.get(f"/api/v1/teacher/classrooms/{cls_id}/overview", headers=t1).json()
    assert ov["total_enrolled_students"] == 3
    assert ov["total_published_assignments"] == 1
    assert ov["total_submissions"] == 1
    assert ov["pending_submissions"] == 1
    assert ov["awaiting_teacher_review"] == 1
    assert ov["assignments"][0]["eligible_students"] == 2

    # 6. Verify assignment tracking table: s1 submitted, s2 not_submitted (NOT an OCR failure!)
    trk = client.get(f"/api/v1/teacher/assignments/{a1_id}/tracking", headers=t1).json()
    assert trk["eligible_students"] == 2
    assert trk["submitted_count"] == 1
    assert trk["pending_count"] == 1
    by_code = {row["student_code"]: row for row in trk["items"]}
    assert by_code[s1_code]["submission_id"] == sub1_id
    assert by_code[s1_code]["timeliness"] == "on_time"
    assert by_code[s2_code]["tracking_status"] == "not_submitted"
    assert by_code[s2_code]["ocr_evaluation_status"] == "not_submitted"
    assert by_code[s2_code]["teacher_review_status"] == "not_submitted"

    # Search by NYM student ID & filter by status
    trk_search = client.get(
        f"/api/v1/teacher/assignments/{a1_id}/tracking",
        params={"q": s2_code, "status_filter": "not_submitted"},
        headers=t1,
    ).json()
    assert len(trk_search["items"]) == 1
    assert trk_search["items"][0]["student_code"] == s2_code

    # 7. Teacher 1 reviews, approves, and releases Student 1's submission
    assert client.post(f"/api/v1/teacher/submissions/{sub1_id}/review/start", headers=t1).status_code == 200
    assert (
        client.post(
            f"/api/v1/teacher/submissions/{sub1_id}/review",
            json={
                "ocr_corrections": [],
                "question_adjustments": [
                    {"question_id": "q1", "max_marks": 4.0, "confirmed_marks": 4.0}
                ],
                "confirmed_total_marks": 4.0,
                "max_marks": 4.0,
                "teacher_feedback": "Well done!",
            },
            headers=t1,
        ).status_code
        == 200
    )
    assert client.post(f"/api/v1/teacher/submissions/{sub1_id}/review/approve", headers=t1).status_code == 200
    assert client.post(f"/api/v1/teacher/submissions/{sub1_id}/review/release", headers=t1).status_code == 200

    # 8. Teacher 1 views Student 1's progress history; Teacher 2 is blocked (403)
    prog = client.get(
        f"/api/v1/teacher/students/{s1_profile_id}/progress",
        headers=t1,
    ).json()
    assert prog["student_code"] == s1_code
    assert prog["total_eligible_assignments"] == 1
    assert prog["submitted_assignments"] == 1
    assert prog["released_results"] == 1
    assert prog["history"][0]["confirmed_marks"] == 4.0

    assert (
        client.get(
            f"/api/v1/teacher/students/{s1_profile_id}/progress",
            headers=t2,
        ).status_code
        == 403
    )
    assert (
        client.get(f"/api/v1/teacher/assignments/{a1_id}/tracking", headers=t2).status_code == 403
    )

    # 9. Student self-progress returns ONLY own safe counts (zero provisional/unreleased marks)
    s1_prog = client.get("/api/v1/students/me/progress", headers=s1).json()
    assert s1_prog["enrolled_classrooms"] == 1
    assert s1_prog["submitted_assignments"] == 1
    assert s1_prog["released_results"] == 1
    assert "provisional_marks" not in s1_prog

    s2_prog = client.get("/api/v1/students/me/progress", headers=s2).json()
    assert s2_prog["pending_assignments"] == 1
    assert s2_prog["submitted_assignments"] == 0
