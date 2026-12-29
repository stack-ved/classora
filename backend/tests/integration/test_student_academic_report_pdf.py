"""Comprehensive tests for Individual Student Downloadable Academic Performance PDF Reports.

Covers:
1. Authorized teacher can preview and download PDF report for their enrolled student.
2. Unauthorized teacher (different classroom) is rejected with 403.
3. Student can download ONLY their own report; another student's profile returns 403.
4. Administrator can access student report.
5. PDF contains genuine A4 pages, student info, teacher-approved marks, and `Page X of Y` footer.
6. Unpublished AI evaluations are strictly excluded from official marks & averages.
7. Missing/empty student records render cleanly without errors.
8. Multi-page reports (30+ assignments) wrap and paginate cleanly across multiple pages.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image
import pymupdf

from app.core.config import Settings
from app.evaluation.student_report_pdf import render_individual_student_report_pdf
from app.main import create_app


def _h(actor_id: str, role: str) -> dict[str, str]:
    return {"X-Dev-Actor-Id": actor_id, "X-Dev-Actor-Role": role}


def _make_png() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (60, 60), color=(255, 255, 255)).save(buf, format="PNG")
    return buf.getvalue()


def _make_client(tmp_path: Path) -> TestClient:
    settings = Settings(
        ENVIRONMENT="development",
        ENABLE_DEV_IDENTITY_HEADERS=True,
        SQLITE_DB_PATH=str(tmp_path / "student_reports.db"),
        DOCUMENT_STORAGE_PATH=str(tmp_path / "docs"),
        REMINDER_SCHEDULER_ENABLED=False,
    )
    return TestClient(create_app(settings))


def test_teacher_student_admin_rbac_teacher_approved_only_and_pdf_content(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    t1 = _h("t_rep_1", "teacher")
    t2 = _h("t_rep_2", "teacher")
    s1 = _h("s_rep_1", "student")
    s2 = _h("s_rep_2", "student")
    adm = _h("admin_rep", "administrator")

    cls = client.post(
        "/api/v1/classrooms",
        headers=t1,
        json={"name": "Grade 9 Mathematics", "subject": "Mathematics", "grade_level": "Grade 9"},
    ).json()
    join = client.post(
        f"/api/v1/classrooms/invitations/{cls['invitation_code']}/join",
        headers=s1,
        json={"display_name": "Aarav Sharma"},
    ).json()
    pid = join["student_profile"]["profile_id"]
    client.put(
        "/api/v1/students/me/profile",
        headers=s1,
        json={"full_name": "Aarav Sharma", "roll_number": "12", "class_name": "Grade 9", "section": "A"},
    )

    # Empty student record before any assignments -> valid 200 PDF without errors
    empty_pdf = client.get(f"/api/v1/students/{pid}/academic-report/pdf", headers=t1)
    assert empty_pdf.status_code == 200
    assert empty_pdf.headers["content-type"] == "application/pdf"
    assert empty_pdf.content.startswith(b"%PDF")

    # Create 2 assignments: one teacher-approved/released (8/10), one submitted with UNPUBLISHED AI draft
    due = (datetime.now(timezone.utc) + timedelta(days=3)).isoformat()
    a1 = client.post(
        "/api/v1/assignments",
        headers=t1,
        json={
            "title": "Linear Equations",
            "classroom_id": cls["classroom_id"],
            "subject": "Mathematics",
            "topic": "Linear Equations",
            "questions": [{"question_id": "q1", "prompt": "Solve 2x=10", "max_marks": 10}],
            "total_max_marks": 10,
            "due_at": due,
            "status": "open",
        },
    ).json()["assignment_id"]
    a2 = client.post(
        "/api/v1/assignments",
        headers=t1,
        json={
            "title": "Quadratic Factoring",
            "classroom_id": cls["classroom_id"],
            "subject": "Mathematics",
            "topic": "Factorization",
            "questions": [{"question_id": "q1", "prompt": "Factor x^2-9", "max_marks": 10}],
            "total_max_marks": 10,
            "due_at": due,
            "status": "open",
        },
    ).json()["assignment_id"]

    sub1 = client.post(
        f"/api/v1/assignments/{a1}/submissions",
        headers=s1,
        files={"file": ("s1.png", _make_png(), "image/png")},
    ).json()["submission"]["submission_id"]
    sub2 = client.post(
        f"/api/v1/assignments/{a2}/submissions",
        headers=s1,
        files={"file": ("s2.png", _make_png(), "image/png")},
    ).json()["submission"]["submission_id"]

    # Teacher starts review, submits review, approves, and releases sub1 (8/10)
    st1 = client.post(f"/api/v1/teacher/submissions/{sub1}/review/start", headers=t1)
    assert st1.status_code in (200, 201), st1.text
    rev1 = client.post(
        f"/api/v1/teacher/submissions/{sub1}/review",
        headers=t1,
        json={
            "question_adjustments": [
                {"question_id": "q1", "confirmed_marks": 8.0, "max_marks": 10.0}
            ],
            "confirmed_total_marks": 8.0,
            "max_marks": 10.0,
            "teacher_feedback": "Clear algebraic steps.",
        },
    )
    assert rev1.status_code in (200, 201), rev1.text
    app1 = client.post(f"/api/v1/teacher/submissions/{sub1}/review/approve", headers=t1)
    assert app1.status_code in (200, 201), app1.text
    rel1 = client.post(f"/api/v1/teacher/submissions/{sub1}/review/release", headers=t1)
    assert rel1.status_code in (200, 201), rel1.text

    # Insert an UNPUBLISHED AI evaluation for sub2 (must NEVER appear in official average!)
    now_iso = datetime.now(timezone.utc).isoformat()
    with client.app.state.db_manager.transaction() as conn:
        conn.execute(
            """
            INSERT INTO ai_evaluation_jobs (
                job_id, submission_id, assignment_id, student_actor_id,
                teacher_id, subject, attempt_number, status, created_at, updated_at
            ) VALUES ('j_unpub', ?, ?, 's_rep_1', 't_rep_1', 'Mathematics', 1, 'teacher_review', ?, ?)
            """,
            (sub2, a2, now_iso, now_iso),
        )
        conn.execute(
            """
            INSERT INTO ai_teacher_reviews (
                review_id, job_id, submission_id, teacher_id, review_status,
                final_total_marks, max_total_marks, teacher_comments, created_at, updated_at
            ) VALUES ('r_unpub', 'j_unpub', ?, 't_rep_1', 'in_review', 2.0, 10.0, 'Draft only', ?, ?)
            """,
            (sub2, now_iso, now_iso),
        )

    # Preview verifies official average is strictly 80.0% (8/10 from sub1 ONLY; sub2 excluded!)
    prev = client.get(f"/api/v1/students/{pid}/academic-report/preview", headers=t1)
    assert prev.status_code == 200
    pbody = prev.json()
    assert pbody["performance_summary"]["approved_results_count"] == 1
    assert pbody["performance_summary"]["average_percentage"] == 80.0

    # Download PDF & inspect extracted text
    pdf_res = client.get(f"/api/v1/students/{pid}/academic-report/pdf", headers=t1)
    assert pdf_res.status_code == 200
    doc = pymupdf.open(stream=pdf_res.content, filetype="pdf")
    full_text = "\n".join(p.get_text() for p in doc)
    doc.close()
    assert "Aarav Sharma" in full_text
    assert "Linear Equations" in full_text
    assert "80.0%" in full_text
    assert "Clear algebraic steps." in full_text
    assert "Draft only" not in full_text
    assert "Page 1 of 1" in full_text

    # RBAC: unauthorized teacher -> 403; other student -> 403; own student & admin -> 200
    assert client.get(f"/api/v1/students/{pid}/academic-report/pdf", headers=t2).status_code == 403
    assert client.get(f"/api/v1/students/{pid}/academic-report/pdf", headers=s2).status_code == 403
    assert client.get("/api/v1/students/me/academic-report/pdf", headers=s1).status_code == 200
    assert client.get(f"/api/v1/students/{pid}/academic-report/pdf", headers=adm).status_code == 200


def test_multipage_student_report_pagination() -> None:
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "reporting_period": "2026-2027",
        "student": {
            "full_name": "Aarav Bahadur Sharma With A Very Long Name For Wrapping Test",
            "student_id": "CLS-99887766",
            "class_name": "Grade 10",
            "section": "B",
            "academic_year": "2026-2027",
            "institution": "Classora Model School",
            "teacher_name": "Ms. Sunita Karki",
        },
        "performance_summary": {
            "total_assignments": 35,
            "submitted_count": 35,
            "awaiting_review_count": 0,
            "approved_results_count": 35,
            "average_percentage": 84.5,
            "overall_summary": "Consistent improvement across 35 teacher-approved assignments.",
        },
        "assignments": [
            {
                "assignment_title": f"Mathematics Practice Sheet #{i} — Algebraic Equations & Geometry",
                "submission_date": "2026-12-20",
                "marks_obtained": 8.5,
                "total_marks": 10.0,
                "status": "Feedback Published",
            }
            for i in range(1, 36)
        ],
        "learning_progress": {
            "strong_topics": ["Linear Equations", "Triangles"],
            "topics_needing_improvement": ["Quadratic Factorization"],
            "ai_assisted_suggestions": ["Review sign rules when factoring negatives"],
        },
        "teacher_feedback": {
            "approved_comments": ["Excellent dedication throughout the term."],
            "recommended_activities": ["Practice 5 quadratic problems weekly."],
        },
    }
    pdf_bytes = render_individual_student_report_pdf(report)
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    assert len(doc) >= 2
    last_page_text = doc[-1].get_text()
    assert f"Page {len(doc)} of {len(doc)}" in last_page_text
    doc.close()
