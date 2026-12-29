"""Integration & authorization tests for Phase 5 Step 5.3 FastAPI Assignment & Submission API."""

from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
import pytest
from pydantic import ValidationError

from app.api.dependencies import get_ocr_provider
from app.core.config import Settings
from app.integrations.ocr import (
    MockOCRProvider,
    OCRBlockType,
    OCRPageResult,
    OCRProviderType,
    OCRRecognitionResult,
    OCRStatus,
    OCRTextBlock,
)
from app.main import create_app


def _make_png_bytes() -> bytes:
    img = Image.new("RGB", (320, 160), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.rectangle([20, 20, 300, 140], outline=(0, 0, 0), width=3)
    draw.line([40, 80, 280, 80], fill=(0, 0, 0), width=3)
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _mock_ocr_provider() -> MockOCRProvider:
    blocks = [
        OCRTextBlock(
            text="2x + 4 = 10",
            block_type=OCRBlockType.EQUATION,
            reading_order=0,
            confidence=0.95,
        ),
        OCRTextBlock(
            text="2x = 6",
            block_type=OCRBlockType.EQUATION,
            reading_order=1,
            confidence=0.94,
        ),
        OCRTextBlock(
            text="x = 3",
            block_type=OCRBlockType.EQUATION,
            reading_order=2,
            confidence=0.96,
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


class _FailingOCRProvider:
    @property
    def provider_type(self) -> OCRProviderType:
        return OCRProviderType.MOCK

    def recognize(self, request) -> OCRRecognitionResult:
        return OCRRecognitionResult(
            submission_id=request.submission_id,
            status=OCRStatus.FAILED,
            provider=OCRProviderType.MOCK,
            is_mock=True,
            page_count=0,
            pages=[],
            error_code="ocr_provider_unavailable",
            error_message="Provider temporarily unavailable.",
            requires_human_review=True,
        )


def _dev_headers(actor_id: str, role: str) -> dict[str, str]:
    return {"X-Dev-Actor-Id": actor_id, "X-Dev-Actor-Role": role}


def _assignment_payload(
    assignment_id: str = "assign_api_01",
    *,
    status: str = "open",
) -> dict:
    due_at = (datetime.now(timezone.utc) + timedelta(days=7)).isoformat()
    return {
        "assignment_id": assignment_id,
        "title": "Linear Equations Homework",
        "description": "Solve showing every algebraic step.",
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
                            "description": "Isolate 2x",
                            "marks": 2.0,
                            "criterion_type": "intermediate_step",
                            "expected_math": "2*x = 6",
                        },
                        {
                            "criterion_id": "c2",
                            "description": "Final answer x = 3",
                            "marks": 2.0,
                            "criterion_type": "final_answer",
                            "expected_math": "x = 3",
                        },
                    ],
                },
            }
        ],
        "total_max_marks": 4.0,
        "due_at": due_at,
        "status": status,
    }


def _make_dev_app(tmp_path: Path, *, ocr_provider=None):
    app_settings = Settings(
        ENVIRONMENT="development",
        ENABLE_DEV_IDENTITY_HEADERS=True,
        SQLITE_DB_PATH=str(tmp_path / "api_test.sqlite3"),
        DOCUMENT_STORAGE_PATH=str(tmp_path / "docs"),
    )
    app = create_app(app_settings)
    if ocr_provider is not None:
        app.dependency_overrides[get_ocr_provider] = lambda: ocr_provider
    return app


# ---------------------------------------------------------------------------
# 1. Authentication Boundary & Security Controls
# ---------------------------------------------------------------------------


def test_auth_boundary_defaults_and_production_guard(tmp_path: Path) -> None:
    # Dev identity headers disabled by default
    default_settings = Settings(
        _env_file=None,
        ENVIRONMENT="development",
        SQLITE_DB_PATH=str(tmp_path / "default.sqlite3"),
    )
    assert default_settings.ENABLE_DEV_IDENTITY_HEADERS is False

    app_default = create_app(default_settings)
    client_default = TestClient(app_default)
    # Even when headers are supplied, disabled mode rejects with 401
    resp = client_default.get(
        "/api/v1/assignments",
        headers=_dev_headers("teacher_1", "teacher"),
    )
    assert resp.status_code == 401

    # Missing identity in enabled dev mode also rejected with 401
    app_dev = _make_dev_app(tmp_path)
    client_dev = TestClient(app_dev)
    assert client_dev.get("/api/v1/assignments").status_code == 401

    # Production environment strictly forbids ENABLE_DEV_IDENTITY_HEADERS
    with pytest.raises(ValidationError, match="ENABLE_DEV_IDENTITY_HEADERS"):
        Settings(
            ENVIRONMENT="production",
            DEBUG=False,
            ENABLE_DEV_IDENTITY_HEADERS=True,
        )

    # Testing environment ignores dev identity headers even if flag is set
    testing_settings = Settings(
        ENVIRONMENT="testing",
        ENABLE_DEV_IDENTITY_HEADERS=True,
        SQLITE_DB_PATH=str(tmp_path / "testing.sqlite3"),
    )
    client_testing = TestClient(create_app(testing_settings))
    assert (
        client_testing.get(
            "/api/v1/assignments",
            headers=_dev_headers("teacher_1", "teacher"),
        ).status_code
        == 401
    )


# ---------------------------------------------------------------------------
# 2. Complete Authorized Teacher-Student Journey & Cross-Request Persistence
# ---------------------------------------------------------------------------


def _setup_class_and_students(
    client: TestClient,
    teacher_headers: dict[str, str],
    student_headers_list: list[tuple[dict[str, str], str, str]],
) -> str:
    cls = client.post(
        "/api/v1/classrooms",
        json={"name": "Grade 9 Math", "subject": "Mathematics", "grade_level": "Grade 9"},
        headers=teacher_headers,
    ).json()
    code = cls["invitation_code"]
    for s_h, name, roll in student_headers_list:
        client.post(
            f"/api/v1/classrooms/invitations/{code}/join",
            json={"display_name": name},
            headers=s_h,
        )
        client.put(
            "/api/v1/students/me/profile",
            json={
                "full_name": name,
                "roll_number": roll,
                "class_name": "Grade 9 Math",
                "academic_year": "2026-2027",
            },
            headers=s_h,
        )
    return cls["classroom_id"]


def test_end_to_end_assignment_submission_review_and_release_api(tmp_path: Path) -> None:
    app = _make_dev_app(tmp_path, ocr_provider=_mock_ocr_provider())
    client = TestClient(app)

    t1 = _dev_headers("teacher_1", "teacher")
    s1 = _dev_headers("student_1", "student")
    cls_id = _setup_class_and_students(client, t1, [(s1, "Student One", "01")])

    # 1. Teacher creates a draft assignment, then opens it
    r_create = client.post(
        "/api/v1/assignments",
        json={**_assignment_payload("assign_e2e", status="draft"), "classroom_id": cls_id},
        headers=t1,
    )
    assert r_create.status_code == 201
    assert r_create.json()["status"] == "draft"

    # Student cannot see draft assignment in list or submit to it
    assert client.get("/api/v1/assignments", headers=s1).json()["total"] == 0
    r_draft_sub = client.post(
        "/api/v1/assignments/assign_e2e/submissions",
        files={"file": ("work.png", _make_png_bytes(), "image/png")},
        headers=s1,
    )
    assert r_draft_sub.status_code == 409

    # Teacher opens assignment
    r_open = client.patch(
        "/api/v1/assignments/assign_e2e/status",
        json={"status": "open"},
        headers=t1,
    )
    assert r_open.status_code == 200
    assert r_open.json()["status"] == "open"
    assert client.get("/api/v1/assignments", headers=s1).json()["total"] == 1

    # 2. Invalid file upload rejected (422)
    r_bad_file = client.post(
        "/api/v1/assignments/assign_e2e/submissions",
        files={"file": ("notes.txt", b"not an image", "text/plain")},
        headers=s1,
    )
    assert r_bad_file.status_code == 422

    # 3. Valid document upload succeeds and triggers provisional evaluation
    r_upload = client.post(
        "/api/v1/assignments/assign_e2e/submissions",
        files={"file": ("algebra_p1.png", _make_png_bytes(), "image/png")},
        headers=s1,
    )
    assert r_upload.status_code == 201
    upload_data = r_upload.json()
    sub_id = upload_data["submission"]["submission_id"]
    assert upload_data["submission"]["status"] == "ready_for_teacher_review"
    assert upload_data["submission"]["is_released"] is False
    # Student response never exposes provisional marks or raw bytes
    assert "provisional_evaluation" not in upload_data["submission"]
    assert "image_bytes" not in upload_data["submission"]

    # Duplicate student submission rejected (409)
    r_dup = client.post(
        "/api/v1/assignments/assign_e2e/submissions",
        files={"file": ("algebra_p1.png", _make_png_bytes(), "image/png")},
        headers=s1,
    )
    assert r_dup.status_code == 409

    # Student cannot view unreleased result (403)
    assert client.get(f"/api/v1/students/me/results/{sub_id}", headers=s1).status_code == 403
    assert client.get("/api/v1/students/me/results", headers=s1).json()["total"] == 0

    # 4. Teacher inspects review queue and review package
    r_queue = client.get("/api/v1/teacher/review-queue", headers=t1)
    assert r_queue.status_code == 200
    assert r_queue.json()["total"] == 1

    r_pkg = client.get(f"/api/v1/teacher/submissions/{sub_id}/review-package", headers=t1)
    assert r_pkg.status_code == 200
    pkg = r_pkg.json()
    assert pkg["submission"]["provisional_evaluation"]["provisional_awarded_marks"] == 4.0
    assert pkg["submission"]["provisional_evaluation"]["is_teacher_approved"] is False
    assert pkg["original_document_stored"] is True

    # 5. Teacher starts review, submits corrections & feedback, approves, and releases
    r_start = client.post(f"/api/v1/teacher/submissions/{sub_id}/review/start", headers=t1)
    assert r_start.status_code == 200
    assert r_start.json()["status"] == "review_in_progress"

    review_payload = {
        "ocr_corrections": [
            {
                "page_index": 0,
                "page_number": 1,
                "block_reading_order": 1,
                "original_ocr_text": "2x = 6",
                "corrected_text": "2x = 6",
                "note": "Verified legible",
            }
        ],
        "question_adjustments": [
            {
                "question_id": "q1",
                "max_marks": 4.0,
                "provisional_marks": 4.0,
                "confirmed_marks": 3.5,
                "adjustment_reason": "Minor formatting deduction.",
            }
        ],
        "confirmed_total_marks": 3.5,
        "max_marks": 4.0,
        "teacher_feedback": "Strong algebraic reasoning.",
    }
    r_rev = client.post(
        f"/api/v1/teacher/submissions/{sub_id}/review",
        json=review_payload,
        headers=t1,
    )
    assert r_rev.status_code == 200
    assert r_rev.json()["status"] == "reviewed"

    # Releasing before explicit approval fails (409)
    assert (
        client.post(f"/api/v1/teacher/submissions/{sub_id}/review/release", headers=t1).status_code
        == 409
    )

    # Explicit approval (still unreleased to student)
    r_app = client.post(f"/api/v1/teacher/submissions/{sub_id}/review/approve", headers=t1)
    assert r_app.status_code == 200
    assert r_app.json()["teacher_review"]["is_approved"] is True
    assert client.get(f"/api/v1/students/me/results/{sub_id}", headers=s1).status_code == 403

    # Explicit release
    r_rel = client.post(f"/api/v1/teacher/submissions/{sub_id}/review/release", headers=t1)
    assert r_rel.status_code == 200
    assert r_rel.json()["submission"]["status"] == "released"
    assert r_rel.json()["released_result"]["confirmed_total_marks"] == 3.5

    # Duplicate release rejected (409)
    assert (
        client.post(f"/api/v1/teacher/submissions/{sub_id}/review/release", headers=t1).status_code
        == 409
    )

    # 6. Persistence across a brand-new FastAPI app instance on the same SQLite DB
    client2 = TestClient(_make_dev_app(tmp_path))
    r_student_res = client2.get(f"/api/v1/students/me/results/{sub_id}", headers=s1)
    assert r_student_res.status_code == 200
    res_body = r_student_res.json()
    assert res_body["confirmed_total_marks"] == 3.5
    assert res_body["teacher_feedback"] == "Strong algebraic reasoning."
    assert res_body["is_teacher_approved"] is True
    assert res_body["is_released"] is True
    assert "provisional_evaluation" not in res_body


# ---------------------------------------------------------------------------
# 3. Role & Ownership Authorization Matrix
# ---------------------------------------------------------------------------


def test_role_and_ownership_authorization_matrix(tmp_path: Path) -> None:
    app = _make_dev_app(tmp_path, ocr_provider=_mock_ocr_provider())
    client = TestClient(app)

    t1 = _dev_headers("teacher_1", "teacher")
    t2 = _dev_headers("teacher_2", "teacher")
    s1 = _dev_headers("student_1", "student")
    s2 = _dev_headers("student_2", "student")
    cls_id = _setup_class_and_students(client, t1, [(s1, "Student One", "01")])

    # Student cannot create assignments (403)
    assert (
        client.post(
            "/api/v1/assignments",
            json={**_assignment_payload("assign_student_try"), "classroom_id": cls_id},
            headers=s1,
        ).status_code
        == 403
    )

    # Teacher 1 creates open assignment
    assert (
        client.post(
            "/api/v1/assignments",
            json={**_assignment_payload("assign_t1", status="open"), "classroom_id": cls_id},
            headers=t1,
        ).status_code
        == 201
    )

    # Teacher 2 cannot modify Teacher 1's assignment (403)
    assert (
        client.patch(
            "/api/v1/assignments/assign_t1/status",
            json={"status": "closed"},
            headers=t2,
        ).status_code
        == 403
    )

    # Student 1 submits
    r_sub = client.post(
        "/api/v1/assignments/assign_t1/submissions",
        files={"file": ("work.png", _make_png_bytes(), "image/png")},
        headers=s1,
    )
    assert r_sub.status_code == 201
    sub_id = r_sub.json()["submission"]["submission_id"]

    # Student 2 cannot retrieve Student 1's submission (403, no data leaked)
    r_s2_sub = client.get(f"/api/v1/submissions/{sub_id}", headers=s2)
    assert r_s2_sub.status_code == 403
    assert "work.png" not in r_s2_sub.text

    # Student cannot approve or release grades (403)
    assert (
        client.post(f"/api/v1/teacher/submissions/{sub_id}/review/approve", headers=s1).status_code
        == 403
    )
    assert (
        client.post(f"/api/v1/teacher/submissions/{sub_id}/review/release", headers=s1).status_code
        == 403
    )

    # Teacher 2 cannot review or inspect submissions belonging to Teacher 1's assignment (403)
    assert (
        client.get(f"/api/v1/assignments/assign_t1/submissions", headers=t2).status_code == 403
    )
    assert (
        client.get(f"/api/v1/teacher/submissions/{sub_id}/review-package", headers=t2).status_code
        == 403
    )
    assert (
        client.post(f"/api/v1/teacher/submissions/{sub_id}/review/start", headers=t2).status_code
        == 403
    )


# ---------------------------------------------------------------------------
# 4. OCR Failure Preserves Submission for Manual Teacher Review
# ---------------------------------------------------------------------------


def test_ocr_failure_preserves_submission_for_manual_teacher_review(tmp_path: Path) -> None:
    app = _make_dev_app(tmp_path, ocr_provider=_FailingOCRProvider())
    client = TestClient(app)

    t1 = _dev_headers("teacher_1", "teacher")
    s1 = _dev_headers("student_1", "student")
    cls_id = _setup_class_and_students(client, t1, [(s1, "Student One", "01")])

    assert (
        client.post(
            "/api/v1/assignments",
            json={**_assignment_payload("assign_ocr_fail", status="open"), "classroom_id": cls_id},
            headers=t1,
        ).status_code
        == 201
    )

    r_up = client.post(
        "/api/v1/assignments/assign_ocr_fail/submissions",
        files={"file": ("scan.png", _make_png_bytes(), "image/png")},
        headers=s1,
    )
    assert r_up.status_code == 201
    body = r_up.json()
    sub_id = body["submission"]["submission_id"]
    assert body["submission"]["status"] == "evaluation_unavailable"
    assert len(body["warnings"]) >= 1

    # Submission still appears in teacher review queue and can be manually reviewed
    queue = client.get("/api/v1/teacher/review-queue", headers=t1).json()
    assert any(item["submission_id"] == sub_id for item in queue["items"])

    assert (
        client.post(f"/api/v1/teacher/submissions/{sub_id}/review/start", headers=t1).status_code
        == 200
    )
