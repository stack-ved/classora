"""Tests for Step 6.3: Classroom Assignments, Deadlines, Late Submissions & Notifications."""

from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
import pymupdf
import pytest

from app.core.config import Settings
from app.domain import (
    Assignment,
    AssignmentQuestion,
    AssignmentStatus,
    DomainRuleViolationError,
    SubmissionDocumentMetadata,
    create_student_submission,
)
from app.document_processing import DocumentFormat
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


def _make_pdf_bytes(text: str = "1. Solve 2x + 4 = 10 (4 marks)") -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((48, 64), text, fontsize=12)
    data = doc.tobytes()
    doc.close()
    return data


def _make_app(tmp_path: Path):
    return create_app(
        Settings(
            ENVIRONMENT="development",
            ENABLE_DEV_IDENTITY_HEADERS=True,
            SQLITE_DB_PATH=str(tmp_path / "step63.sqlite3"),
            DOCUMENT_STORAGE_PATH=str(tmp_path / "step63_docs"),
        )
    )


# ---------------------------------------------------------------------------
# 1. Domain Deadline & Late-Submission Enforcement
# ---------------------------------------------------------------------------


def test_deadline_and_late_submission_domain_rules() -> None:
    t0 = datetime(2026, 6, 1, 9, 0, tzinfo=timezone.utc)
    due = datetime(2026, 6, 2, 12, 0, tzinfo=timezone.utc)
    meta = SubmissionDocumentMetadata(
        filename="work.png",
        source_format=DocumentFormat.PNG,
        mime_type="image/png",
        file_size_bytes=1024,
        page_count=1,
    )

    strict_assign = Assignment(
        assignment_id="a_strict",
        teacher_id="teacher_1",
        title="Strict Deadline",
        questions=[AssignmentQuestion(question_id="q1", prompt="Solve x=1", max_marks=4.0)],
        total_max_marks=4.0,
        created_at=t0,
        due_at=due,
        allow_late_submissions=False,
        status=AssignmentStatus.OPEN,
    )
    late_assign = Assignment(
        assignment_id="a_late",
        teacher_id="teacher_1",
        title="Late Allowed",
        questions=[AssignmentQuestion(question_id="q1", prompt="Solve x=1", max_marks=4.0)],
        total_max_marks=4.0,
        created_at=t0,
        due_at=due,
        allow_late_submissions=True,
        status=AssignmentStatus.OPEN,
    )

    # On-time submission
    sub_ontime = create_student_submission(
        strict_assign,
        submission_id="s_ontime",
        student_id="student_1",
        document_metadata=meta,
        submitted_at=due - timedelta(minutes=5),
    )
    assert sub_ontime.is_late is False

    # Late submission rejected when allow_late_submissions=False
    with pytest.raises(DomainRuleViolationError) as exc:
        create_student_submission(
            strict_assign,
            submission_id="s_late_rej",
            student_id="student_2",
            document_metadata=meta,
            submitted_at=due + timedelta(minutes=5),
        )
    assert exc.value.code == "submission_past_deadline"

    # Late submission accepted and flagged is_late=True when allow_late_submissions=True
    sub_late = create_student_submission(
        late_assign,
        submission_id="s_late_ok",
        student_id="student_2",
        document_metadata=meta,
        submitted_at=due + timedelta(minutes=5),
    )
    assert sub_late.is_late is True


# ---------------------------------------------------------------------------
# 2. Classroom Assignments, Scoped Visibility, Notifications & Authorization
# ---------------------------------------------------------------------------


def test_classroom_assignments_visibility_notifications_and_deadlines_api(
    tmp_path: Path,
) -> None:
    client = TestClient(_make_app(tmp_path))

    t1 = _dev_headers("teacher_1", "teacher")
    t2 = _dev_headers("teacher_2", "teacher")
    s1 = _dev_headers("student_1", "student")
    s2 = _dev_headers("student_2", "student")
    s3 = _dev_headers("student_3", "student")

    # 1. Teacher 1 creates classroom and Student 1 enrolls BEFORE publication
    r_cls = client.post(
        "/api/v1/classrooms",
        json={
            "name": "Grade 9 Algebra A",
            "subject": "Mathematics",
            "grade_level": "Grade 9",
            "teacher_name": "Ms. Sharma",
        },
        headers=t1,
    )
    assert r_cls.status_code == 201
    cls_id = r_cls.json()["classroom_id"]
    invite_code = r_cls.json()["invitation_code"]

    assert (
        client.post(
            f"/api/v1/classrooms/invitations/{invite_code}/join",
            json={"display_name": "Aarav"},
            headers=s1,
        ).status_code
        == 201
    )
    assert (
        client.put(
            "/api/v1/students/me/profile",
            json={
                "full_name": "Aarav",
                "roll_number": "01",
                "class_name": "Grade 9 Algebra A",
                "academic_year": "2026-2027",
            },
            headers=s1,
        ).status_code
        == 200
    )

    # 2. Teacher 2 cannot create an assignment in Teacher 1's classroom (403)
    future_due = (datetime.now(timezone.utc) + timedelta(days=3)).isoformat()
    base_payload = {
        "assignment_id": "cls_assign_01",
        "classroom_id": cls_id,
        "title": "Classroom Linear Equations",
        "description": "Show steps.",
        "questions": [{"question_id": "q1", "prompt": "Solve 2x + 4 = 10", "max_marks": 4.0}],
        "total_max_marks": 4.0,
        "due_at": future_due,
        "due_timezone": "Asia/Kathmandu",
        "allow_late_submissions": False,
        "status": "draft",
    }
    assert (
        client.post("/api/v1/assignments", json=base_payload, headers=t2).status_code == 403
    )

    # 3. Publishing with an already-expired deadline is rejected (422)
    expired_payload = {
        **base_payload,
        "assignment_id": "cls_assign_expired",
        "due_at": (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(),
        "status": "open",
    }
    assert (
        client.post("/api/v1/assignments", json=expired_payload, headers=t1).status_code == 422
    )

    # 4. Teacher 1 uploads PDF, extracts questions, creates DRAFT assignment in classroom
    pdf_bytes = _make_pdf_bytes()
    r_ext = client.post(
        "/api/v1/assignments/extract-from-pdf",
        files={"file": ("worksheet.pdf", pdf_bytes, "application/pdf")},
        headers=t1,
    )
    assert r_ext.status_code == 200
    src_ref = r_ext.json()["source_document_ref"]

    r_draft = client.post(
        "/api/v1/assignments",
        json={
            **base_payload,
            "source_document_ref": src_ref,
            "teacher_confirmed_extraction": True,
        },
        headers=t1,
    )
    assert r_draft.status_code == 201

    # Draft assignment is private: Student 1 cannot view it, download PDF, or receive notifications yet
    assert client.get("/api/v1/assignments/cls_assign_01", headers=s1).status_code == 403
    assert (
        client.get("/api/v1/assignments/cls_assign_01/source-document", headers=s1).status_code
        == 403
    )
    assert client.get("/api/v1/students/me/notifications", headers=s1).json()["total"] == 0

    # 5. Teacher 1 publishes the assignment -> transactional notification created for Student 1 ONLY
    r_pub = client.patch(
        "/api/v1/assignments/cls_assign_01/status",
        json={"status": "open"},
        headers=t1,
    )
    assert r_pub.status_code == 200
    assert r_pub.json()["published_at"] is not None

    # Re-closing and re-opening must NOT create duplicate notifications
    assert (
        client.patch(
            "/api/v1/assignments/cls_assign_01/status",
            json={"status": "closed"},
            headers=t1,
        ).status_code
        == 200
    )
    assert (
        client.patch(
            "/api/v1/assignments/cls_assign_01/status",
            json={"status": "open"},
            headers=t1,
        ).status_code
        == 200
    )

    # Student 1 received exactly 1 unread notification; non-enrolled Student 2 received 0
    s1_notifs = client.get("/api/v1/students/me/notifications", headers=s1).json()
    assert s1_notifs["total"] == 1
    assert s1_notifs["unread_count"] == 1
    notif_id = s1_notifs["items"][0]["notification_id"]
    assert s1_notifs["items"][0]["classroom_name"] == "Grade 9 Algebra A"

    assert client.get("/api/v1/students/me/notifications", headers=s2).json()["total"] == 0

    # Student 2 CANNOT mark Student 1's notification as read (403)
    assert (
        client.post(f"/api/v1/students/me/notifications/{notif_id}/read", headers=s2).status_code
        == 403
    )

    # Student 1 marks own notification as read
    r_read = client.post(f"/api/v1/students/me/notifications/{notif_id}/read", headers=s1)
    assert r_read.status_code == 200
    assert r_read.json()["is_read"] is True
    assert client.get("/api/v1/students/me/notifications", headers=s1).json()["unread_count"] == 0

    # 6. Classroom-scoped access: Student 1 sees assignment & PDF; Student 2 (not enrolled) gets 403
    assert client.get("/api/v1/assignments", headers=s1).json()["total"] == 1
    assert client.get("/api/v1/assignments", headers=s2).json()["total"] == 0
    assert client.get("/api/v1/assignments/cls_assign_01", headers=s2).status_code == 403
    assert (
        client.get("/api/v1/assignments/cls_assign_01/source-document", headers=s2).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/assignments/cls_assign_01/submissions",
            files={"file": ("ans.png", _make_png_bytes(), "image/png")},
            headers=s2,
        ).status_code
        == 403
    )

    # Enrolled Student 1 CAN download original assignment PDF and submit on time
    r_pdf = client.get("/api/v1/assignments/cls_assign_01/source-document", headers=s1)
    assert r_pdf.status_code == 200
    assert r_pdf.content == pdf_bytes

    r_sub = client.post(
        "/api/v1/assignments/cls_assign_01/submissions",
        files={"file": ("ans.png", _make_png_bytes(), "image/png")},
        headers=s1,
    )
    assert r_sub.status_code == 201
    assert r_sub.json()["submission"]["is_late"] is False

    # 7. Student 3 joins AFTER publication -> does NOT automatically see past assignment or notification
    assert (
        client.post(
            f"/api/v1/classrooms/invitations/{invite_code}/join",
            json={"display_name": "Rohan"},
            headers=s3,
        ).status_code
        == 201
    )
    assert client.get("/api/v1/assignments", headers=s3).json()["total"] == 0
    assert client.get("/api/v1/students/me/notifications", headers=s3).json()["total"] == 0
    assert client.get("/api/v1/assignments/cls_assign_01", headers=s3).status_code == 403
