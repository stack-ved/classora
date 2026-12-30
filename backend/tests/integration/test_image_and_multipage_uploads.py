"""Comprehensive tests for multi-format image & PDF upload support across Classora.

Covers:
- Validation & page extraction for PDF, PNG, JPG, JPEG, WEBP, BMP, TIFF, GIF (static frame).
- EXIF orientation correction for rotated phone photos.
- Rejection of executables, renamed/spoofed extensions, and corrupted images.
- Large files within size limits vs. oversized rejection.
- Direct student submission of JPG, PNG, WEBP, BMP, TIFF images (without PDF conversion).
- Multi-image student submission (3 ordered photos -> page_count=3, per-page PNG preview,
  and AI evaluation reading all pages in order with unreadable flagging + SymPy verification).
- Multi-page PDF submission preserved intact.
- Teacher question-paper upload accepting images (JPG/PNG) as well as PDFs.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from io import BytesIO
import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
import httpx
from PIL import Image, ImageDraw
import pymupdf
import pytest

from app.core.config import Settings
from app.document_processing import (
    DocumentFormat,
    DocumentValidationErrorCode,
    PageExtractionStatus,
    extract_document_pages,
    validate_document,
)
from app.main import create_app


def _h(actor_id: str, role: str) -> dict[str, str]:
    return {"X-Dev-Actor-Id": actor_id, "X-Dev-Actor-Role": role}


def _make_img(fmt: str, size: tuple[int, int] = (320, 200), text: str = "2x = 10 => x = 5") -> bytes:
    img = Image.new("RGB", size, color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.text((20, 60), text, fill=(0, 0, 0))
    buf = BytesIO()
    img.save(buf, format=fmt)
    return buf.getvalue()


def _make_pdf(pages: int = 2) -> bytes:
    doc = pymupdf.open()
    for i in range(1, pages + 1):
        p = doc.new_page(width=400, height=300)
        p.insert_text((36, 72), f"Page {i}: 2x = 10 => x = 5", fontsize=14)
    raw = doc.tobytes()
    doc.close()
    return raw


def _make_exif_rotated_jpeg() -> bytes:
    """Create a 300x150 JPEG with EXIF Orientation=6 (90 deg CW -> should transpose to 150x300)."""
    img = Image.new("RGB", (300, 150), color=(240, 240, 240))
    exif = img.getexif()
    exif[274] = 6  # Rotate 90 CW
    buf = BytesIO()
    img.save(buf, format="JPEG", exif=exif.tobytes())
    return buf.getvalue()


def _make_app(tmp_path: Path) -> TestClient:
    settings = Settings(
        ENVIRONMENT="development",
        ENABLE_DEV_IDENTITY_HEADERS=True,
        SQLITE_DB_PATH=str(tmp_path / "img_uploads.db"),
        DOCUMENT_STORAGE_PATH=str(tmp_path / "docs"),
        ENABLE_AI_EVALUATION_ENGINE=True,
        GEMINI_API_KEY="test_gemini_secret_key",
        AI_EVALUATION_MODEL="gemini-3.1-flash-lite",
        REMINDER_SCHEDULER_ENABLED=False,
    )
    return TestClient(create_app(settings))


@pytest.mark.parametrize(
    ("pil_fmt", "ext", "mime", "expected_fmt"),
    [
        ("PNG", ".png", "image/png", DocumentFormat.PNG),
        ("JPEG", ".jpg", "image/jpeg", DocumentFormat.JPEG),
        ("JPEG", ".jpeg", "image/jpeg", DocumentFormat.JPEG),
        ("WEBP", ".webp", "image/webp", DocumentFormat.WEBP),
        ("BMP", ".bmp", "image/bmp", DocumentFormat.BMP),
        ("TIFF", ".tiff", "image/tiff", DocumentFormat.TIFF),
        ("TIFF", ".tif", "image/tiff", DocumentFormat.TIFF),
        ("GIF", ".gif", "image/gif", DocumentFormat.GIF),
    ],
)
def test_validate_and_extract_all_supported_image_formats(
    pil_fmt: str,
    ext: str,
    mime: str,
    expected_fmt: DocumentFormat,
) -> None:
    raw = _make_img(pil_fmt)
    val = validate_document(raw, filename=f"answer{ext}", content_type=mime)
    assert val.is_valid is True, val.message
    assert val.detected_format == expected_fmt

    ext_res = extract_document_pages(raw, val)
    assert ext_res.status == PageExtractionStatus.SUCCESS
    assert ext_res.page_count == 1
    assert ext_res.pages[0].width == 320
    assert ext_res.pages[0].height == 200


def test_exif_orientation_corrupt_spoofed_and_size_limits() -> None:
    # 1. EXIF rotated JPEG (300x150 with Orientation=6 -> transposed to 150x300)
    rot = _make_exif_rotated_jpeg()
    val_rot = validate_document(rot, filename="phone_photo.jpg", content_type="image/jpeg")
    assert val_rot.is_valid is True
    ext_rot = extract_document_pages(rot, val_rot)
    assert ext_rot.status == PageExtractionStatus.SUCCESS
    assert ext_rot.pages[0].width == 150
    assert ext_rot.pages[0].height == 300

    # 2. Renamed/spoofed extensions & executables rejected
    exe_as_jpg = b"MZ\x90\x00" + b"A" * 200
    assert validate_document(exe_as_jpg, filename="virus.jpg").error_code == DocumentValidationErrorCode.UNSUPPORTED_FORMAT

    png = _make_img("PNG")
    assert validate_document(png, filename="renamed.jpg").error_code == DocumentValidationErrorCode.EXTENSION_MISMATCH
    assert validate_document(png, filename="renamed.pdf").error_code == DocumentValidationErrorCode.EXTENSION_MISMATCH

    # 3. Corrupted image rejected cleanly
    corrupt_png = b"\x89PNG\r\n\x1a\n" + b"corrupt_truncated_bytes"
    res_corrupt = validate_document(corrupt_png, filename="broken.png", content_type="image/png")
    assert res_corrupt.is_valid is False
    assert res_corrupt.error_code == DocumentValidationErrorCode.CORRUPT_IMAGE

    # 4. Large file within limit succeeds; exceeding limit is rejected
    large_ok = _make_img("BMP", size=(1000, 1000))  # ~3 MB uncompressed BMP (< 10 MB limit)
    assert validate_document(large_ok, filename="highres.bmp", content_type="image/bmp").is_valid is True
    res_too_big = validate_document(
        large_ok, filename="highres.bmp", content_type="image/bmp", max_file_size_bytes=500_000
    )
    assert res_too_big.is_valid is False
    assert res_too_big.error_code == DocumentValidationErrorCode.FILE_TOO_LARGE


def test_student_single_image_multi_image_pdf_and_teacher_image_question_upload(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen_page_counts: list[int] = []

    def fake_gemini_post(url: str, *, json: dict[str, Any], **kwargs: Any):
        if "generativelanguage.googleapis.com" not in url:
            return httpx.Response(200, json={"id": "ok"})
        parts = json["contents"][0]["parts"]
        prompt_text = parts[0]["text"]
        if len(parts) > 1:
            # Track page counts for WEBP (1), PDF (2), and multi-image (3)
            seen_page_counts.append(len(parts) - 1)
            resp_obj = {
                "raw_pages_text": ["Q1: 2x=10 => x=5", "Q2: 3x=12 => x=4", "Q3: [blurry]"],
                "matched_answers": [
                    {
                        "question_id": "q1",
                        "question_number": "1",
                        "page_numbers": [1],
                        "extracted_answer": "x = 5",
                        "working_steps": ["2x = 10", "x = 5"],
                        "is_unanswered": False,
                        "is_unreadable": False,
                        "confidence": 0.96,
                    },
                    {
                        "question_id": "q2",
                        "question_number": "2",
                        "page_numbers": [2],
                        "extracted_answer": "x = 4",
                        "working_steps": ["3x = 12", "x = 4"],
                        "is_unanswered": False,
                        "is_unreadable": False,
                        "confidence": 0.94,
                    },
                    {
                        "question_id": "q3",
                        "question_number": "3",
                        "page_numbers": [3],
                        "extracted_answer": "",
                        "working_steps": [],
                        "is_unanswered": False,
                        "is_unreadable": True,
                        "unreadable_notes": "Handwriting smudged on photo 3.",
                        "confidence": 0.2,
                    },
                ],
                "unmatched_notes": [],
                "has_unreadable_sections": True,
            }
        elif "Generate a supportive, educational improvement plan" in prompt_text:
            resp_obj = {
                "strengths": ["Clear algebraic working on photos 1 and 2."],
                "concepts_to_revise": ["Linear equations"],
                "recommended_practice_topics": ["Linear equations"],
                "practice_questions": [
                    {"topic": "Algebra", "question": "Solve 2x = 14", "hints": ["Divide by 2"]},
                    {"topic": "Algebra", "question": "Solve 3x = 18", "hints": ["Divide by 3"]},
                    {"topic": "Algebra", "question": "Solve 4x = 20", "hints": ["Divide by 4"]},
                ],
                "suggested_resources": ["Classora Algebra Notes"],
            }
        else:
            expected = "x = 5" if "Question 1" in prompt_text else "x = 4"
            resp_obj = {
                "status": "correct",
                "suggested_marks": 5.0,
                "confidence": 0.98,
                "is_uncertain": False,
                "marking_reasoning": "Correct handwritten solution.",
                "recommended_next_step": "Well done!",
                "mistake_diagnosis": {
                    "student_wrote": expected,
                    "exact_incorrect_step": "",
                    "what_is_wrong": "",
                    "why_it_is_wrong": "",
                    "underlying_concept": "Linear equations",
                    "correct_answer": expected,
                    "step_by_step_solution": [expected],
                    "how_to_avoid_next_time": "Great job!",
                    "correct_portions": "All steps correct.",
                },
            }
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": __import__("json").dumps(resp_obj)}]}}]},
        )

    monkeypatch.setattr(httpx, "post", fake_gemini_post)
    client = _make_app(tmp_path)
    t_h = _h("t_img_1", "teacher")
    s1_h = _h("s_img_1", "student")
    s2_h = _h("s_img_2", "student")
    s3_h = _h("s_img_3", "student")

    cls = client.post(
        "/api/v1/classrooms",
        headers=t_h,
        json={"name": "Grade 9 Math", "subject": "Mathematics", "grade_level": "Grade 9"},
    ).json()

    for idx, sh in enumerate([s1_h, s2_h, s3_h], start=1):
        client.post(
            f"/api/v1/classrooms/invitations/{cls['invitation_code']}/join",
            headers=sh,
            json={"display_name": f"Student {idx}"},
        )
        client.put(
            "/api/v1/students/me/profile",
            headers=sh,
            json={"full_name": f"Student {idx}", "roll_number": f"0{idx}", "class_name": "Grade 9"},
        )

    # Teacher uploads an IMAGE question paper (JPG) -> accepted (no longer PDF-only!)
    q_extract = client.post(
        "/api/v1/assignments/extract-from-pdf",
        headers=t_h,
        files={"file": ("question_photo.jpg", _make_img("JPEG"), "image/jpeg")},
    )
    assert q_extract.status_code == 200, q_extract.text
    assert q_extract.json()["source_document_ref"].endswith(".jpg")

    due = (datetime.now(timezone.utc) + timedelta(days=3)).isoformat()
    assign = client.post(
        "/api/v1/assignments",
        headers=t_h,
        json={
            "title": "Handwritten Algebra Sheet",
            "classroom_id": cls["classroom_id"],
            "subject": "Mathematics",
            "questions": [
                {"question_id": "q1", "prompt": "Solve 2x = 10", "max_marks": 5},
                {"question_id": "q2", "prompt": "Solve 3x = 12", "max_marks": 5},
                {"question_id": "q3", "prompt": "Solve x + 5 = 11", "max_marks": 5},
            ],
            "total_max_marks": 15,
            "due_at": due,
            "status": "open",
        },
    ).json()
    aid = assign["assignment_id"]

    # Student 1: uploads a single WEBP image directly (preserved as WEBP without PDF conversion!)
    sub_webp = client.post(
        f"/api/v1/assignments/{aid}/submissions",
        headers=s1_h,
        files={"file": ("answer.webp", _make_img("WEBP"), "image/webp")},
    )
    assert sub_webp.status_code == 201, sub_webp.text
    assert sub_webp.json()["submission"]["document_metadata"]["source_format"] == "webp"

    # Student 2: uploads a multi-page PDF (preserved intact!)
    sub_pdf = client.post(
        f"/api/v1/assignments/{aid}/submissions",
        headers=s2_h,
        files={"file": ("homework.pdf", _make_pdf(2), "application/pdf")},
    )
    assert sub_pdf.status_code == 201, sub_pdf.text
    assert sub_pdf.json()["submission"]["document_metadata"]["page_count"] == 2

    # Student 3: uploads 3 ordered handwritten photos (JPG + PNG + TIFF) in a single submission!
    sub_multi = client.post(
        f"/api/v1/assignments/{aid}/submissions",
        headers=s3_h,
        files=[
            ("files", ("page1.jpg", _make_img("JPEG", text="Q1: x=5"), "image/jpeg")),
            ("files", ("page2.png", _make_img("PNG", text="Q2: x=4"), "image/png")),
            ("files", ("page3.tiff", _make_img("TIFF", text="Q3: blurry"), "image/tiff")),
        ],
    )
    assert sub_multi.status_code == 201, sub_multi.text
    multi_sid = sub_multi.json()["submission"]["submission_id"]
    assert sub_multi.json()["submission"]["document_metadata"]["page_count"] == 3

    # Teacher can preview every page individually as a crisp image
    for page_num in (1, 2, 3):
        p_resp = client.get(f"/api/v1/submissions/{multi_sid}/pages/{page_num}", headers=t_h)
        assert p_resp.status_code == 200
        assert p_resp.headers["content-type"].startswith("image/")

    # Run AI worker until multi_sid job is processed (queue has s1, s2, s3)
    bundle = None
    for _ in range(4):
        r = client.post("/api/v1/ai-evaluation/admin/process-next", headers=t_h)
        assert r.status_code == 200
        b = r.json().get("bundle")
        if b and b["job"]["submission_id"] == multi_sid:
            bundle = b
            break
    assert bundle is not None
    assert seen_page_counts == [1, 2, 3]
    assert bundle["extraction"]["page_count"] == 3
    q_by_id = {q["question_id"]: q for q in bundle["ai_question_evaluations"]}
    assert q_by_id["q1"]["status"] == "correct"
    assert q_by_id["q1"]["sympy_checked"] is True
    assert q_by_id["q2"]["status"] == "correct"
    assert q_by_id["q3"]["status"] == "unreadable"
    assert q_by_id["q3"]["is_uncertain"] is True
