"""Tests for PDF-based teacher assignment creation, extraction, confirmation, and security."""

from io import BytesIO
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
import pymupdf

from app.api.dependencies import get_ocr_provider
from app.core.config import Settings
from app.document_processing import (
    PDFQuestionExtractionStatus,
    extract_questions_from_pdf,
)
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


def _make_text_pdf(pages: list[str]) -> bytes:
    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page(width=595, height=842)
        page.insert_text((48, 64), text, fontsize=12)
    data = doc.tobytes()
    doc.close()
    return data


def _make_scanned_image_pdf() -> bytes:
    """Create a PDF whose page contains only a raster image (zero embedded text)."""
    img = Image.new("RGB", (400, 200), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.rectangle([10, 10, 390, 190], outline=(0, 0, 0), width=3)
    buf = BytesIO()
    img.save(buf, format="PNG")
    img_bytes = buf.getvalue()

    doc = pymupdf.open()
    page = doc.new_page(width=400, height=200)
    page.insert_image(page.rect, stream=img_bytes)
    data = doc.tobytes()
    doc.close()
    return data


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
            error_message="Simulated OCR failure",
            requires_human_review=True,
        )


def _dev_headers(actor_id: str, role: str) -> dict[str, str]:
    return {"X-Dev-Actor-Id": actor_id, "X-Dev-Actor-Role": role}


def _make_app(tmp_path: Path, *, ocr_provider=None, max_size: int | None = None):
    kwargs: dict = {
        "ENVIRONMENT": "development",
        "ENABLE_DEV_IDENTITY_HEADERS": True,
        "SQLITE_DB_PATH": str(tmp_path / "pdf_assign.sqlite3"),
        "DOCUMENT_STORAGE_PATH": str(tmp_path / "pdf_docs"),
    }
    if max_size is not None:
        kwargs["MAX_UPLOAD_FILE_SIZE_BYTES"] = max_size
    app = create_app(Settings(**kwargs))
    if ocr_provider is not None:
        app.dependency_overrides[get_ocr_provider] = lambda: ocr_provider
    return app


# ---------------------------------------------------------------------------
# 1. Extraction Unit Scenarios
# ---------------------------------------------------------------------------


def test_single_multi_page_math_symbols_and_subparts_extraction() -> None:
    # Single-question PDF
    single_pdf = _make_text_pdf(["1. Solve 2x + 4 = 10 (4 marks)"])
    res_single = extract_questions_from_pdf(single_pdf, filename="single.pdf")
    assert res_single.status == PDFQuestionExtractionStatus.EXTRACTED
    assert len(res_single.questions) == 1
    assert res_single.questions[0].source_page_number == 1
    assert res_single.questions[0].suggested_marks == 4.0
    assert res_single.requires_teacher_confirmation is True
    assert res_single.is_published is False

    # Multi-question single-page + multi-page PDF with math notation & sub-parts
    multi_pdf = _make_text_pdf(
        [
            "1. Expand (x + 1)^2 and simplify (3 marks)\n(a) Show all steps\n2. Factor x^2 - 1 = (x - 1)(x + 1) (4 marks)",
            "3. Solve 3x - 5 = 16 (5 marks)",
        ]
    )
    res_multi = extract_questions_from_pdf(multi_pdf, filename="multi.pdf")
    assert res_multi.status == PDFQuestionExtractionStatus.EXTRACTED
    assert res_multi.page_count == 2
    assert len(res_multi.questions) == 3
    assert "(a) Show all steps" in res_multi.questions[0].prompt
    assert "x^2 - 1 = (x - 1)(x + 1)" in res_multi.questions[1].prompt
    assert res_multi.questions[0].source_page_number == 1
    assert res_multi.questions[1].source_page_number == 1
    assert res_multi.questions[2].source_page_number == 2
    assert res_multi.questions[2].suggested_marks == 5.0


def test_ambiguous_boundaries_scanned_ocr_and_manual_fallback() -> None:
    # Non-sequential numbering (1 -> 3) flagged as uncertain
    ambig_pdf = _make_text_pdf(["1. Solve x + 2 = 5\n3. Solve 2x = 8"])
    res_ambig = extract_questions_from_pdf(ambig_pdf, filename="ambig.pdf")
    assert res_ambig.status == PDFQuestionExtractionStatus.EXTRACTED_WITH_WARNINGS
    assert res_ambig.questions[1].is_uncertain is True
    assert len(res_ambig.warnings) >= 1

    # Scanned PDF without OCR provider -> clean manual fallback (no silent mock)
    scanned_pdf = _make_scanned_image_pdf()
    res_no_ocr = extract_questions_from_pdf(
        scanned_pdf, filename="scanned.pdf", ocr_provider=None
    )
    assert res_no_ocr.status == PDFQuestionExtractionStatus.NEEDS_MANUAL_ENTRY
    assert res_no_ocr.manual_fallback_required is True
    assert res_no_ocr.questions == []

    # Scanned PDF with OCR failure -> clean manual fallback
    res_fail_ocr = extract_questions_from_pdf(
        scanned_pdf, filename="scanned.pdf", ocr_provider=_FailingOCRProvider()
    )
    assert res_fail_ocr.status == PDFQuestionExtractionStatus.NEEDS_MANUAL_ENTRY
    assert res_fail_ocr.manual_fallback_required is True

    # Scanned PDF with working OCR provider -> extracted via OCR & flagged for teacher verification
    mock_ocr = MockOCRProvider(
        canned_pages=[
            OCRPageResult(
                page_index=0,
                page_number=1,
                extracted_text="Q1. Solve 5x = 25\nQ2. Simplify 2x + 3x",
                blocks=[
                    OCRTextBlock(
                        reading_order=0,
                        text="Q1. Solve 5x = 25",
                        block_type=OCRBlockType.EQUATION,
                        confidence=0.92,
                    ),
                    OCRTextBlock(
                        reading_order=1,
                        text="Q2. Simplify 2x + 3x",
                        block_type=OCRBlockType.EQUATION,
                        confidence=0.91,
                    ),
                ],
                confidence=0.91,
            )
        ]
    )
    res_ocr = extract_questions_from_pdf(
        scanned_pdf, filename="scanned.pdf", ocr_provider=mock_ocr
    )
    assert res_ocr.status == PDFQuestionExtractionStatus.EXTRACTED_WITH_WARNINGS
    assert res_ocr.used_ocr_pages == [1]
    assert len(res_ocr.questions) == 2
    assert res_ocr.questions[0].extraction_source == "ocr"
    assert res_ocr.questions[0].is_uncertain is True


# ---------------------------------------------------------------------------
# 2. End-to-End API: Confirmation Gate, Teacher Editing, PDF Preservation & Security
# ---------------------------------------------------------------------------


def test_pdf_assignment_api_confirmation_editing_preservation_and_auth(
    tmp_path: Path,
) -> None:
    app = _make_app(tmp_path)
    client = TestClient(app)

    t1 = _dev_headers("teacher_1", "teacher")
    t2 = _dev_headers("teacher_2", "teacher")
    s1 = _dev_headers("student_1", "student")

    pdf_bytes = _make_text_pdf(
        [
            "1. Solve 2x + 4 = 10 (4 marks)\n2. Factor x^2 - 9 (3 marks)",
        ]
    )

    # Student cannot access PDF extraction endpoint (403)
    assert (
        client.post(
            "/api/v1/assignments/extract-from-pdf",
            files={"file": ("sheet.pdf", pdf_bytes, "application/pdf")},
            headers=s1,
        ).status_code
        == 403
    )

    # Invalid PDF rejected (422)
    assert (
        client.post(
            "/api/v1/assignments/extract-from-pdf",
            files={"file": ("bad.pdf", b"not a real pdf", "application/pdf")},
            headers=t1,
        ).status_code
        == 422
    )

    # Oversized PDF rejected (422)
    small_limit_client = TestClient(_make_app(tmp_path / "small", max_size=1024))
    assert (
        small_limit_client.post(
            "/api/v1/assignments/extract-from-pdf",
            files={"file": ("big.pdf", pdf_bytes + b"0" * 2000, "application/pdf")},
            headers=t1,
        ).status_code
        == 422
    )

    # Teacher extracts questions from valid PDF
    r_ext = client.post(
        "/api/v1/assignments/extract-from-pdf",
        files={"file": ("algebra_sheet.pdf", pdf_bytes, "application/pdf")},
        headers=t1,
    )
    assert r_ext.status_code == 200
    ext = r_ext.json()
    assert ext["is_published"] is False
    assert ext["requires_teacher_confirmation"] is True
    assert len(ext["questions"]) == 2
    source_ref = ext["source_document_ref"]
    assert str(tmp_path) not in r_ext.text

    # Teacher 1 creates a classroom and enrolls Student 1 (class selection is mandatory)
    cls = client.post(
        "/api/v1/classrooms",
        json={"name": "PDF Math 9A", "subject": "Mathematics", "grade_level": "Grade 9"},
        headers=t1,
    ).json()
    cls_id = cls["classroom_id"]
    client.post(
        f"/api/v1/classrooms/invitations/{cls['invitation_code']}/join",
        json={"display_name": "Student One"},
        headers=s1,
    )

    # Attempting to save without explicit teacher confirmation is rejected (422)
    unconfirmed_payload = {
        "assignment_id": "assign_pdf_01",
        "classroom_id": cls_id,
        "title": "Grade 9 Algebra Sheet",
        "description": "Show working.",
        "questions": [
            {"question_id": "q1", "prompt": "Edited Q2 first: Factor x^2 - 9", "max_marks": 3.0},
            {"question_id": "q2", "prompt": "Edited Q1 second: Solve 2x + 4 = 10", "max_marks": 5.0},
            {"question_id": "q3", "prompt": "Teacher-added Q3: Solve 3x = 12", "max_marks": 2.0},
        ],
        "total_max_marks": 10.0,
        "status": "open",
        "source_document_ref": source_ref,
        "teacher_confirmed_extraction": False,
    }
    assert (
        client.post("/api/v1/assignments", json=unconfirmed_payload, headers=t1).status_code
        == 422
    )

    # Mismatched total marks rejected (422)
    bad_total_payload = {
        **unconfirmed_payload,
        "teacher_confirmed_extraction": True,
        "total_max_marks": 99.0,
    }
    assert (
        client.post("/api/v1/assignments", json=bad_total_payload, headers=t1).status_code
        == 422
    )

    # Teacher confirms edited/reordered/added questions and publishes
    confirmed_payload = {
        **unconfirmed_payload,
        "teacher_confirmed_extraction": True,
    }
    r_pub = client.post("/api/v1/assignments", json=confirmed_payload, headers=t1)
    assert r_pub.status_code == 201
    assert r_pub.json()["total_max_marks"] == 10.0
    assert len(r_pub.json()["questions"]) == 3

    # Student sees ONLY teacher-confirmed finalized questions
    r_student = client.get("/api/v1/assignments/assign_pdf_01", headers=s1)
    assert r_student.status_code == 200
    assert r_student.json()["questions"][0]["prompt"] == "Edited Q2 first: Factor x^2 - 9"
    assert r_student.json()["questions"][2]["prompt"] == "Teacher-added Q3: Solve 3x = 12"

    # Original PDF preserved byte-for-byte for owning teacher and authorized student on published assignment
    r_src = client.get("/api/v1/assignments/assign_pdf_01/source-document", headers=t1)
    assert r_src.status_code == 200
    assert r_src.content == pdf_bytes
    assert r_src.headers["content-type"] == "application/pdf"

    r_src_student = client.get("/api/v1/assignments/assign_pdf_01/source-document", headers=s1)
    assert r_src_student.status_code == 200
    assert r_src_student.content == pdf_bytes

    # Other teacher cannot access source assignment PDF (403)
    assert (
        client.get("/api/v1/assignments/assign_pdf_01/source-document", headers=t2).status_code
        == 403
    )
