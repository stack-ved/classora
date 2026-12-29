"""Unit and integration tests for Phase 5 Step 5.4: Persistent Original Document Storage."""

from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path

from fastapi.testclient import TestClient
import pymupdf
from PIL import Image, ImageDraw
import pytest

from app.api.dependencies import get_ocr_provider
from app.core.config import Settings
from app.document_processing import DocumentFormat
from app.integrations.ocr import (
    OCRProviderType,
    OCRRecognitionResult,
    OCRStatus,
)
from app.main import create_app
from app.persistence import (
    DocumentNotFoundError,
    InvalidStorageKeyError,
    LocalDocumentStorage,
)


def _make_png_bytes() -> bytes:
    img = Image.new("RGB", (240, 120), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.rectangle([10, 10, 230, 110], outline=(0, 0, 0), width=3)
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_pdf_bytes() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=200)
    page.insert_text((40, 80), "2x + 4 = 10\n2x = 6\nx = 3", fontsize=16)
    data = doc.tobytes()
    doc.close()
    return data


def _dev_headers(actor_id: str, role: str) -> dict[str, str]:
    return {"X-Dev-Actor-Id": actor_id, "X-Dev-Actor-Role": role}


def _assignment_payload(assignment_id: str, *, status: str = "open") -> dict:
    return {
        "assignment_id": assignment_id,
        "title": "Document Storage Test Assignment",
        "description": "Upload PDF or image work.",
        "questions": [
            {
                "question_id": "q1",
                "prompt": "Solve 2x + 4 = 10",
                "max_marks": 4.0,
            }
        ],
        "total_max_marks": 4.0,
        "due_at": (datetime.now(timezone.utc) + timedelta(days=5)).isoformat(),
        "status": status,
    }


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
            error_code="ocr_failed",
            error_message="Simulated OCR failure.",
            requires_human_review=True,
        )


def _make_app(tmp_path: Path, *, ocr_provider=None):
    app_settings = Settings(
        ENVIRONMENT="development",
        ENABLE_DEV_IDENTITY_HEADERS=True,
        SQLITE_DB_PATH=str(tmp_path / "storage_test.sqlite3"),
        DOCUMENT_STORAGE_PATH=str(tmp_path / "stored_docs"),
    )
    app = create_app(app_settings)
    if ocr_provider is not None:
        app.dependency_overrides[get_ocr_provider] = lambda: ocr_provider
    return app


# ---------------------------------------------------------------------------
# 1. LocalDocumentStorage Unit & Security Tests
# ---------------------------------------------------------------------------


def test_local_document_storage_roundtrip_and_path_traversal_rejection(
    tmp_path: Path,
) -> None:
    storage = LocalDocumentStorage(tmp_path / "docs")

    # Byte-for-byte preservation for PDF and PNG
    pdf_bytes = _make_pdf_bytes()
    png_bytes = _make_png_bytes()

    pdf_key = storage.store(pdf_bytes, DocumentFormat.PDF)
    png_key = storage.store(png_bytes, DocumentFormat.PNG)

    assert pdf_key.endswith(".pdf")
    assert png_key.endswith(".png")
    assert storage.retrieve(pdf_key) == pdf_bytes
    assert storage.retrieve(png_key) == png_bytes
    assert storage.exists(pdf_key) is True

    # Path traversal and invalid storage key rejection
    bad_keys = [
        "../secret.pdf",
        "..\\secret.pdf",
        "subdir/abc.png",
        "C:\\Windows\\win.ini",
        "not_a_hex_key.pdf",
        "0" * 32 + ".exe",
        "",
        "../" + pdf_key,
    ]
    for bad_key in bad_keys:
        with pytest.raises(InvalidStorageKeyError):
            storage.retrieve(bad_key)
        assert storage.exists(bad_key) is False

    # Missing valid-format key raises DocumentNotFoundError
    with pytest.raises(DocumentNotFoundError):
        storage.retrieve("f" * 32 + ".pdf")


# ---------------------------------------------------------------------------
# 2. End-to-End Upload, Restart Durability, Authorization & OCR-Failure Preservation
# ---------------------------------------------------------------------------


def test_document_persistence_across_restart_authorization_and_ocr_failure(
    tmp_path: Path,
) -> None:
    app1 = _make_app(tmp_path, ocr_provider=_FailingOCRProvider())
    client1 = TestClient(app1)

    t1 = _dev_headers("teacher_1", "teacher")
    t2 = _dev_headers("teacher_2", "teacher")
    s1 = _dev_headers("student_1", "student")
    s2 = _dev_headers("student_2", "student")

    cls = client1.post(
        "/api/v1/classrooms",
        json={"name": "Storage Class", "subject": "Mathematics", "grade_level": "Grade 9"},
        headers=t1,
    ).json()
    cls_id = cls["classroom_id"]
    client1.post(
        f"/api/v1/classrooms/invitations/{cls['invitation_code']}/join",
        json={"display_name": "Student One"},
        headers=s1,
    )
    client1.put(
        "/api/v1/students/me/profile",
        json={
            "full_name": "Student One",
            "roll_number": "01",
            "class_name": "Storage Class",
            "academic_year": "2026-2027",
        },
        headers=s1,
    )

    assert (
        client1.post(
            "/api/v1/assignments",
            json={**_assignment_payload("assign_pdf", status="open"), "classroom_id": cls_id},
            headers=t1,
        ).status_code
        == 201
    )

    original_pdf = _make_pdf_bytes()
    r_up = client1.post(
        "/api/v1/assignments/assign_pdf/submissions",
        files={"file": ("algebra_solution.pdf", original_pdf, "application/pdf")},
        headers=s1,
    )
    assert r_up.status_code == 201
    sub_id = r_up.json()["submission"]["submission_id"]
    # Storage path must never leak into API JSON
    assert str(tmp_path) not in r_up.text
    assert "stored_docs" not in r_up.text

    # Simulate application restart with a fresh FastAPI app instance on same DB + storage dir
    app2 = _make_app(tmp_path)
    client2 = TestClient(app2)

    # Owning teacher retrieves exact original PDF bytes even though OCR failed
    r_teacher_doc = client2.get(
        f"/api/v1/teacher/submissions/{sub_id}/document",
        headers=t1,
    )
    assert r_teacher_doc.status_code == 200
    assert r_teacher_doc.content == original_pdf
    assert r_teacher_doc.headers["content-type"] == "application/pdf"
    assert 'filename="algebra_solution.pdf"' in r_teacher_doc.headers["content-disposition"]
    assert r_teacher_doc.headers["x-content-type-options"] == "nosniff"

    # Owning student can also retrieve their own uploaded PDF
    r_student_doc = client2.get(f"/api/v1/submissions/{sub_id}/document", headers=s1)
    assert r_student_doc.status_code == 200
    assert r_student_doc.content == original_pdf

    # Other student cannot access Student 1's document (403)
    assert client2.get(f"/api/v1/submissions/{sub_id}/document", headers=s2).status_code == 403
    assert (
        client2.get(f"/api/v1/teacher/submissions/{sub_id}/document", headers=s1).status_code
        == 403
    )

    # Other teacher cannot access Teacher 1's assignment document (403)
    assert (
        client2.get(f"/api/v1/teacher/submissions/{sub_id}/document", headers=t2).status_code
        == 403
    )
    assert client2.get(f"/api/v1/submissions/{sub_id}/document", headers=t2).status_code == 403

    # Missing file on disk returns clean 404 without leaking host paths
    docs_dir = tmp_path / "stored_docs"
    for f in docs_dir.iterdir():
        f.unlink()
    r_missing = client2.get(f"/api/v1/teacher/submissions/{sub_id}/document", headers=t1)
    assert r_missing.status_code == 404
    assert str(tmp_path) not in r_missing.text


# ---------------------------------------------------------------------------
# 3. Orphan File Cleanup When DB Persistence Fails
# ---------------------------------------------------------------------------


def test_failed_db_persistence_cleans_up_uploaded_file(tmp_path: Path) -> None:
    app = _make_app(tmp_path)
    client = TestClient(app)

    t1 = _dev_headers("teacher_1", "teacher")
    s1 = _dev_headers("student_1", "student")

    cls = client.post(
        "/api/v1/classrooms",
        json={"name": "Orphan Class", "subject": "Mathematics", "grade_level": "Grade 9"},
        headers=t1,
    ).json()
    cls_id = cls["classroom_id"]
    client.post(
        f"/api/v1/classrooms/invitations/{cls['invitation_code']}/join",
        json={"display_name": "Student One"},
        headers=s1,
    )
    client.put(
        "/api/v1/students/me/profile",
        json={
            "full_name": "Student One",
            "roll_number": "01",
            "class_name": "Orphan Class",
            "academic_year": "2026-2027",
        },
        headers=s1,
    )

    # Closed assignment rejects submission during DB creation
    assert (
        client.post(
            "/api/v1/assignments",
            json={
                **_assignment_payload("assign_closed_orphan", status="closed"),
                "classroom_id": cls_id,
            },
            headers=t1,
        ).status_code
        == 201
    )

    r_fail = client.post(
        "/api/v1/assignments/assign_closed_orphan/submissions",
        files={"file": ("work.png", _make_png_bytes(), "image/png")},
        headers=s1,
    )
    assert r_fail.status_code == 409

    # Verify zero orphan files remain in storage directory
    docs_dir = tmp_path / "stored_docs"
    remaining = list(docs_dir.iterdir()) if docs_dir.exists() else []
    assert remaining == []
