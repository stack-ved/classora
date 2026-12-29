"""Tests for Phase B: Intelligent Teacher Workbench, Evidence Display, Feedback & Approval."""

from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from app.api.dependencies import get_ocr_provider
from app.core.config import Settings
from app.integrations.ocr import (
    MockOCRProvider,
    OCRBlockType,
    OCRPageResult,
    OCRTextBlock,
)
from app.main import create_app


def _dev_headers(actor_id: str, role: str) -> dict[str, str]:
    return {"X-Dev-Actor-Id": actor_id, "X-Dev-Actor-Role": role}


def _make_png_bytes() -> bytes:
    img = Image.new("RGB", (260, 140), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.rectangle([12, 12, 248, 128], outline=(0, 0, 0), width=3)
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _mock_ocr_with_mistake() -> MockOCRProvider:
    blocks = [
        OCRTextBlock(
            reading_order=0,
            text="2x + 4 = 10",
            block_type=OCRBlockType.EQUATION,
            confidence=0.96,
        ),
        OCRTextBlock(
            reading_order=1,
            text="2x = 14",
            block_type=OCRBlockType.EQUATION,
            confidence=0.95,
        ),
        OCRTextBlock(
            reading_order=2,
            text="x = 7",
            block_type=OCRBlockType.EQUATION,
            confidence=0.95,
        ),
    ]
    return MockOCRProvider(
        canned_pages=[
            OCRPageResult(
                page_index=0,
                page_number=1,
                extracted_text="\n".join(b.text for b in blocks),
                blocks=blocks,
                confidence=0.95,
            )
        ]
    )


def _make_app(tmp_path: Path):
    app = create_app(
        Settings(
            _env_file=None,
            ENVIRONMENT="development",
            ENABLE_DEV_IDENTITY_HEADERS=True,
            SQLITE_DB_PATH=str(tmp_path / "workbench.sqlite3"),
            DOCUMENT_STORAGE_PATH=str(tmp_path / "wb_docs"),
        )
    )
    app.dependency_overrides[get_ocr_provider] = _mock_ocr_with_mistake
    return app


def test_teacher_workbench_inbox_evidence_reopen_feedback_and_security(
    tmp_path: Path,
) -> None:
    client = TestClient(_make_app(tmp_path))
    t1 = _dev_headers("teacher_1", "teacher")
    t2 = _dev_headers("teacher_2", "teacher")
    s1 = _dev_headers("student_1", "student")

    # Student cannot access teacher workbench (403)
    assert client.get("/api/v1/teacher/workbench", headers=s1).status_code == 403

    # Teacher 1 creates classroom & enrolls Student 1
    cls = client.post(
        "/api/v1/classrooms",
        json={"name": "Workbench 9A", "subject": "Mathematics", "grade_level": "Grade 9"},
        headers=t1,
    ).json()
    cls_id = cls["classroom_id"]
    code = cls["invitation_code"]

    client.post(
        f"/api/v1/classrooms/invitations/{code}/join",
        json={"display_name": "Aarav"},
        headers=s1,
    )
    client.put(
        "/api/v1/students/me/profile",
        json={
            "full_name": "Aarav",
            "roll_number": "01",
            "class_name": "Workbench 9A",
            "academic_year": "2026-2027",
        },
        headers=s1,
    )

    # Teacher 1 publishes assignment with future deadline and SymPy rubric
    due = (datetime.now(timezone.utc) + timedelta(days=5)).isoformat()
    a_id = client.post(
        "/api/v1/assignments",
        json={
            "assignment_id": "wb_assign_1",
            "classroom_id": cls_id,
            "title": "Linear Equations Check",
            "description": "Show steps.",
            "questions": [
                {
                    "question_id": "q1",
                    "prompt": "Solve 2x + 4 = 10",
                    "max_marks": 4.0,
                    "rubric": {
                        "question_id": "q1",
                        "rubric_version_id": "rubric_v1",
                        "max_marks": 4.0,
                        "criteria": [
                            {
                                "criterion_id": "c1",
                                "description": "Subtract 4 from both sides",
                                "marks": 2.0,
                                "criterion_type": "intermediate_step",
                                "expected_math": "2*x = 6",
                            },
                            {
                                "criterion_id": "c2",
                                "description": "Solve for x",
                                "marks": 2.0,
                                "criterion_type": "final_answer",
                                "expected_math": "x = 3",
                            },
                        ],
                    },
                }
            ],
            "total_max_marks": 4.0,
            "due_at": due,
            "status": "open",
        },
        headers=t1,
    ).json()["assignment_id"]

    # Student 1 uploads solution containing a real algebraic sign error (2x + 4 = 10 -> 2x = 14)
    sub_id = client.post(
        f"/api/v1/assignments/{a_id}/submissions",
        files={"file": ("work.png", _make_png_bytes(), "image/png")},
        headers=s1,
    ).json()["submission"]["submission_id"]

    # Workbench KPIs, upcoming deadlines, and filtered inbox for Teacher 1
    wb1 = client.get(
        "/api/v1/teacher/workbench",
        params={"classroom_id": cls_id, "q": "Aarav", "sort": "newest"},
        headers=t1,
    ).json()
    assert wb1["total_assignments"] == 1
    assert wb1["awaiting_teacher_review"] == 1
    assert wb1["evaluated_submissions"] == 0
    assert len(wb1["upcoming_deadlines"]) == 1
    assert wb1["inbox_total"] == 1
    assert wb1["inbox"][0]["submission_id"] == sub_id
    assert wb1["inbox"][0]["classroom_name"] == "Workbench 9A"

    # Teacher 2's workbench is completely isolated (0 assignments, 0 inbox items)
    wb2 = client.get("/api/v1/teacher/workbench", headers=t2).json()
    assert wb2["total_assignments"] == 0
    assert wb2["inbox_total"] == 0

    # Review package includes persisted byte-free OCR & math analysis evidence + feedback draft
    pkg = client.get(f"/api/v1/teacher/submissions/{sub_id}/review-package", headers=t1).json()
    ev = pkg["analysis_evidence"]
    assert ev is not None
    assert "2x = 14" in ev["extracted_text"]
    assert len(ev["step_transitions"]) >= 1
    assert len(ev["detected_mistakes"]) >= 1
    assert len(ev["feedback_draft"]["incorrect_steps"]) >= 1

    # Teacher starts review, modifies suggested marks, saves structured personalized feedback
    assert client.post(f"/api/v1/teacher/submissions/{sub_id}/review/start", headers=t1).status_code == 200
    r_save = client.post(
        f"/api/v1/teacher/submissions/{sub_id}/review",
        json={
            "ocr_corrections": [],
            "question_adjustments": [
                {"question_id": "q1", "max_marks": 4.0, "confirmed_marks": 1.5}
            ],
            "confirmed_total_marks": 1.5,
            "max_marks": 4.0,
            "teacher_feedback": "Subtract 4 from both sides instead of adding 4.",
            "structured_feedback": {
                "strengths": ["Correctly set up initial equation"],
                "misconceptions": ["Added 4 instead of subtracting 4"],
                "incorrect_steps": ["2x + 4 = 10 -> 2x = 14"],
                "suggested_corrections": ["Subtract 4 from both sides to get 2x = 6"],
                "recommended_practice_topics": ["Inverse operations in linear equations"],
            },
        },
        headers=t1,
    )
    assert r_save.status_code == 200

    # Teacher approves, then reopens/rejects before publication -> approval cleared!
    assert client.post(f"/api/v1/teacher/submissions/{sub_id}/review/approve", headers=t1).status_code == 200

    # Teacher 2 & Student 1 cannot reopen (403)
    assert client.post(f"/api/v1/teacher/submissions/{sub_id}/review/reopen", headers=t2).status_code == 403
    assert client.post(f"/api/v1/teacher/submissions/{sub_id}/review/reopen", headers=s1).status_code == 403

    r_reopen = client.post(f"/api/v1/teacher/submissions/{sub_id}/review/reopen", headers=t1)
    assert r_reopen.status_code == 200
    assert r_reopen.json()["status"] == "review_in_progress"
    assert r_reopen.json()["teacher_review"]["is_approved"] is False

    # Re-save, approve, and publish feedback
    assert (
        client.post(
            f"/api/v1/teacher/submissions/{sub_id}/review",
            json={
                "ocr_corrections": [],
                "question_adjustments": [
                    {"question_id": "q1", "max_marks": 4.0, "confirmed_marks": 2.0}
                ],
                "confirmed_total_marks": 2.0,
                "max_marks": 4.0,
                "teacher_feedback": "Good setup; remember to subtract 4 on both sides.",
            },
            headers=t1,
        ).status_code
        == 200
    )
    # Student still blocked before explicit publication (403)
    assert client.get(f"/api/v1/students/me/results/{sub_id}", headers=s1).status_code == 403

    assert client.post(f"/api/v1/teacher/submissions/{sub_id}/review/approve", headers=t1).status_code == 200
    r_rel = client.post(f"/api/v1/teacher/submissions/{sub_id}/review/release", headers=t1)
    assert r_rel.status_code == 200
    assert r_rel.json()["released_result"]["confirmed_total_marks"] == 2.0

    # Duplicate publication rejected (409)
    assert client.post(f"/api/v1/teacher/submissions/{sub_id}/review/release", headers=t1).status_code == 409

    # Student now sees published confirmed marks & feedback
    r_stu = client.get(f"/api/v1/students/me/results/{sub_id}", headers=s1)
    assert r_stu.status_code == 200
    assert r_stu.json()["confirmed_total_marks"] == 2.0
    assert "Good setup" in r_stu.json()["teacher_feedback"]
