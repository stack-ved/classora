"""Offline end-to-end integration tests for the complete assignment preparation pipeline (Step 4.5).

Exercises real module integration from raw document bytes through:
    validate_document -> prepare_document_for_ocr -> OCRProvider -> validate_provider_response
    -> evaluate_ocr_recognition -> evaluate_submission -> TeacherReviewPackage
"""

import io
import json
import sys
from pathlib import Path

import pymupdf
import pytest
from PIL import Image, ImageDraw

# Ensure backend root is on sys.path regardless of execution working directory
backend_dir = Path(__file__).resolve().parent.parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.document_processing import validate_document
from app.evaluation import (
    AssignmentWorkflowResult,
    AssignmentWorkflowStatus,
    CriterionType,
    MarkingRubric,
    RubricCriterion,
    prepare_assignment_for_teacher_review,
)
from app.integrations.ocr import (
    GeminiVisionOCRProvider,
    MockOCRProvider,
    OCRBlockType,
    OCRPageResult,
    OCRTextBlock,
)
from app.math_engine import ComparisonStatus, compare_answers


def _assert_teacher_safeguards(result: AssignmentWorkflowResult) -> None:
    """Enforce mandatory NyayaMath teacher-authority invariants on every workflow result."""
    assert result.is_provisional is True
    assert result.requires_teacher_review is True
    assert result.is_teacher_approved is False
    assert result.is_published is False
    if result.review_package is not None:
        pkg = result.review_package
        assert pkg.is_provisional is True
        assert pkg.requires_teacher_review is True
        assert pkg.is_teacher_approved is False
        assert pkg.is_published is False


def _make_clean_png() -> bytes:
    img = Image.new("RGB", (240, 200), color=(248, 248, 248))
    draw = ImageDraw.Draw(img)
    for y in range(24, 180, 22):
        draw.line([(20, y), (220, y)], fill=(20, 20, 20), width=2)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_dark_png() -> bytes:
    img = Image.new("RGB", (240, 200), color=(22, 22, 22))
    draw = ImageDraw.Draw(img)
    for y in range(24, 180, 22):
        draw.line([(20, y), (220, y)], fill=(48, 48, 48), width=2)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_multi_page_pdf(pages: int = 2) -> bytes:
    doc = pymupdf.open()
    for i in range(pages):
        page = doc.new_page(width=320, height=320)
        for y in range(30, 280, 26):
            page.draw_line((20, y), (300, y), color=(0, 0, 0), width=2)
        page.insert_text((30, 295), f"Page {i + 1}")
    data = doc.tobytes()
    doc.close()
    return data


def _linear_rubric() -> MarkingRubric:
    return MarkingRubric(
        question_id="q_e2e_lin",
        rubric_version_id="rubric_v1",
        max_marks=5.0,
        criteria=[
            RubricCriterion(
                criterion_id="c1",
                description="Initial equation",
                marks=1.0,
                criterion_type=CriterionType.INITIAL_EQUATION,
                expected_math="2x + 4 = 10",
            ),
            RubricCriterion(
                criterion_id="c2",
                description="Subtraction step",
                marks=1.0,
                criterion_type=CriterionType.INTERMEDIATE_STEP,
                expected_math="2x = 6",
            ),
            RubricCriterion(
                criterion_id="c3",
                description="Division step",
                marks=1.0,
                criterion_type=CriterionType.INTERMEDIATE_STEP,
                expected_math="x = 3",
            ),
            RubricCriterion(
                criterion_id="c4",
                description="Final answer",
                marks=2.0,
                criterion_type=CriterionType.FINAL_ANSWER,
                expected_math="x = 3",
            ),
        ],
    )


def build_recognition_quality_entry(
    expected_text: str,
    recognized_text: str,
    result: AssignmentWorkflowResult,
) -> dict[str, object]:
    """Build a concise, deterministic recognition quality report entry (no invented percentages)."""
    pkg = result.review_package
    ocr_res = pkg.ocr_result if pkg is not None else None
    has_conf = bool(
        ocr_res
        and any(
            p.confidence is not None or any(b.confidence is not None for b in p.blocks)
            for p in ocr_res.pages
        )
    )

    if result.status == AssignmentWorkflowStatus.NEEDS_MANUAL_TRANSCRIPTION:
        outcome = "uncertain"
    elif recognized_text.strip() == expected_text.strip():
        outcome = "exact_match"
    else:
        cmp_res = compare_answers(recognized_text, expected_text)
        outcome = (
            "equivalent_notation"
            if cmp_res.status == ComparisonStatus.EQUIVALENT
            else "incorrect_or_incomplete"
        )

    return {
        "expected_text": expected_text,
        "recognized_text": recognized_text,
        "transcription_outcome": outcome,
        "confidence_provided": has_conf,
        "manual_review_requested": result.requires_teacher_review,
        "evaluation_available": result.status == AssignmentWorkflowStatus.EVALUATION_READY_FOR_REVIEW,
    }


def test_e2e_single_and_multi_page_assignments_with_full_traceability(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """1–9, 17–20: Full offline E2E for single-page PNG and multi-page PDF with JSON roundtrip."""
    monkeypatch.chdir(tmp_path)
    rubric = _linear_rubric()

    # Single-page PNG: printed header + 3 handwritten steps -> 5/5 provisional marks
    png_bytes = _make_clean_png()
    val_png = validate_document(png_bytes, filename="student1.png", content_type="image/png")
    assert val_png.is_valid
    provider_single = MockOCRProvider(
        canned_pages=[
            OCRPageResult(
                page_index=0,
                page_number=1,
                extracted_text="Q1. Solve for x\n2x + 4 = 10\n2x = 6\nx = 3",
                blocks=[
                    OCRTextBlock(reading_order=0, text="Q1. Solve for x", block_type=OCRBlockType.TEXT),
                    OCRTextBlock(reading_order=1, text="2x + 4 = 10", block_type=OCRBlockType.EQUATION),
                    OCRTextBlock(reading_order=2, text="2x = 6", block_type=OCRBlockType.EQUATION),
                    OCRTextBlock(reading_order=3, text="x = 3", block_type=OCRBlockType.EQUATION),
                ],
            )
        ]
    )
    res_single = prepare_assignment_for_teacher_review(
        png_bytes, val_png, rubric, provider_single, submission_id="sub_e2e_single"
    )
    _assert_teacher_safeguards(res_single)
    assert res_single.status == AssignmentWorkflowStatus.EVALUATION_READY_FOR_REVIEW
    assert res_single.submission_id == "sub_e2e_single"
    assert res_single.review_package is not None
    assert res_single.review_package.provisional_awarded_marks == 5.0
    assert res_single.review_package.prepared_document.pages[0].original_image_bytes == png_bytes
    assert res_single.review_package.ocr_result.pages[0].confidence is None  # No fabricated conf

    # Multi-page PDF: partial credit (2/5) across 2 pages
    pdf_bytes = _make_multi_page_pdf(pages=2)
    val_pdf = validate_document(pdf_bytes, filename="student2.pdf", content_type="application/pdf")
    assert val_pdf.is_valid
    provider_multi = MockOCRProvider(
        canned_pages=[
            OCRPageResult(
                page_index=0,
                page_number=1,
                extracted_text="2x + 4 = 10\n2x = 6",
                blocks=[
                    OCRTextBlock(reading_order=0, text="2x + 4 = 10", block_type=OCRBlockType.EQUATION),
                    OCRTextBlock(reading_order=1, text="2x = 6", block_type=OCRBlockType.EQUATION),
                ],
            ),
            OCRPageResult(
                page_index=1,
                page_number=2,
                extracted_text="x = 4",
                blocks=[OCRTextBlock(reading_order=0, text="x = 4", block_type=OCRBlockType.EQUATION)],
            ),
        ]
    )
    res_multi = prepare_assignment_for_teacher_review(
        pdf_bytes, val_pdf, rubric, provider_multi, submission_id="sub_e2e_multi"
    )
    _assert_teacher_safeguards(res_multi)
    assert res_multi.status == AssignmentWorkflowStatus.EVALUATION_READY_FOR_REVIEW
    assert res_multi.review_package is not None
    pkg = res_multi.review_package
    assert pkg.page_count == 2
    assert [p.page_number for p in pkg.prepared_document.pages] == [1, 2]
    assert pkg.provisional_awarded_marks == 2.0
    assert pkg.ocr_evaluation.solution_candidate is not None
    assert pkg.ocr_evaluation.solution_candidate.steps[2].source.page_number == 2
    assert pkg.ocr_evaluation.pipeline_result is not None
    assert pkg.ocr_evaluation.pipeline_result.evaluation is not None

    # Complete review package JSON serialization round-trip & zero disk writes
    raw_json = res_multi.model_dump_json()
    assert json.loads(raw_json)["submission_id"] == "sub_e2e_multi"
    assert AssignmentWorkflowResult.model_validate_json(raw_json) == res_multi
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    ("expected_math", "recognized_text", "expected_outcome"),
    [
        ("x^2 + 2x + 1", "(x + 1)^2", "equivalent_notation"),  # Algebraic simplification / exponents
        ("1/2", "0.5", "equivalent_notation"),                 # Fractions vs decimals
        ("sqrt(8)", "2*sqrt(2)", "equivalent_notation"),       # Square roots
        ("x = 3", "x = 3", "exact_match"),                     # Linear equation exact match
    ],
)
def test_e2e_realistic_math_scenarios_and_quality_report(
    expected_math: str, recognized_text: str, expected_outcome: str
) -> None:
    """Verify realistic algebra topics (fractions, exponents, roots, simplification) & report."""
    png_bytes = _make_clean_png()
    val = validate_document(png_bytes, filename="topic.png")
    rubric = MarkingRubric(
        question_id="q_topic",
        max_marks=2.0,
        criteria=[
            RubricCriterion(
                criterion_id="c_ans",
                description="Expected expression",
                marks=2.0,
                criterion_type=CriterionType.FINAL_ANSWER,
                expected_math=expected_math,
            )
        ],
    )
    provider = MockOCRProvider(
        canned_pages=[
            OCRPageResult(
                page_index=0,
                page_number=1,
                extracted_text=recognized_text,
                blocks=[
                    OCRTextBlock(
                        reading_order=0,
                        text=recognized_text,
                        block_type=OCRBlockType.MATH_EXPRESSION,
                    )
                ],
            )
        ]
    )
    res = prepare_assignment_for_teacher_review(png_bytes, val, rubric, provider)
    _assert_teacher_safeguards(res)
    assert res.status == AssignmentWorkflowStatus.EVALUATION_READY_FOR_REVIEW
    assert res.review_package is not None
    assert res.review_package.provisional_awarded_marks == 2.0

    report_entry = build_recognition_quality_entry(expected_math, recognized_text, res)
    assert report_entry["transcription_outcome"] == expected_outcome
    assert report_entry["confidence_provided"] is False
    assert report_entry["manual_review_requested"] is True
    assert report_entry["evaluation_available"] is True


def test_e2e_failure_edge_cases_warnings_and_no_silent_zero() -> None:
    """10–16: Ambiguous/empty/failed OCR, poor quality warnings, bad doc, bad rubric, non-math."""
    rubric = _linear_rubric()
    png_bytes = _make_clean_png()
    val_png = validate_document(png_bytes, filename="ok.png")

    # 10: Ambiguous handwriting -> NEEDS_MANUAL_TRANSCRIPTION (not math wrong)
    ambig = prepare_assignment_for_teacher_review(
        png_bytes,
        val_png,
        rubric,
        MockOCRProvider(
            canned_pages=[
                OCRPageResult(
                    page_index=0,
                    page_number=1,
                    extracted_text="2x + ? = 10",
                    blocks=[
                        OCRTextBlock(reading_order=0, text="2x + ? = 10", block_type=OCRBlockType.MIXED)
                    ],
                    warnings=["Smudged handwriting."],
                    requires_human_review=True,
                )
            ]
        ),
    )
    _assert_teacher_safeguards(ambig)
    assert ambig.status == AssignmentWorkflowStatus.NEEDS_MANUAL_TRANSCRIPTION
    assert build_recognition_quality_entry("2x + 4 = 10", "2x + ? = 10", ambig)[
        "transcription_outcome"
    ] == "uncertain"

    # 11: Empty OCR -> NEEDS_MANUAL_TRANSCRIPTION
    empty = prepare_assignment_for_teacher_review(png_bytes, val_png, rubric, MockOCRProvider())
    _assert_teacher_safeguards(empty)
    assert empty.status == AssignmentWorkflowStatus.NEEDS_MANUAL_TRANSCRIPTION

    # 12: Failed OCR (missing Gemini key) -> OCR_FAILED with original document still preserved
    failed_ocr = prepare_assignment_for_teacher_review(
        png_bytes, val_png, rubric, GeminiVisionOCRProvider(api_key="")
    )
    _assert_teacher_safeguards(failed_ocr)
    assert failed_ocr.status == AssignmentWorkflowStatus.OCR_FAILED
    assert failed_ocr.review_package is not None
    assert failed_ocr.review_package.prepared_document.pages[0].original_image_bytes == png_bytes

    # 13: Poor visual quality -> warnings carried into review package
    dark_bytes = _make_dark_png()
    val_dark = validate_document(dark_bytes, filename="dark.png")
    dark_res = prepare_assignment_for_teacher_review(
        dark_bytes,
        val_dark,
        rubric,
        MockOCRProvider(
            canned_pages=[
                OCRPageResult(
                    page_index=0,
                    page_number=1,
                    extracted_text="2x + 4 = 10",
                    blocks=[
                        OCRTextBlock(reading_order=0, text="2x + 4 = 10", block_type=OCRBlockType.EQUATION)
                    ],
                )
            ]
        ),
    )
    _assert_teacher_safeguards(dark_res)
    assert dark_res.review_package is not None
    assert len(dark_res.review_package.document_warnings) >= 1

    # 14: Invalid document rejected before OCR
    bad_val = validate_document(b"not an image", filename="bad.txt")
    bad_doc = prepare_assignment_for_teacher_review(b"not an image", bad_val, rubric, MockOCRProvider())
    _assert_teacher_safeguards(bad_doc)
    assert bad_doc.status == AssignmentWorkflowStatus.DOCUMENT_PREPARATION_FAILED

    # 15: Invalid rubric handled safely
    bad_rubric = prepare_assignment_for_teacher_review(
        png_bytes, val_png, None, MockOCRProvider()  # type: ignore[arg-type]
    )
    _assert_teacher_safeguards(bad_rubric)
    assert bad_rubric.status == AssignmentWorkflowStatus.INVALID_INPUT

    # 16: Non-mathematical content -> EVALUATION_UNAVAILABLE
    non_math = prepare_assignment_for_teacher_review(
        png_bytes,
        val_png,
        rubric,
        MockOCRProvider(
            canned_pages=[
                OCRPageResult(
                    page_index=0,
                    page_number=1,
                    extracted_text="Name: Student A",
                    blocks=[
                        OCRTextBlock(reading_order=0, text="Name: Student A", block_type=OCRBlockType.TEXT)
                    ],
                )
            ]
        ),
    )
    _assert_teacher_safeguards(non_math)
    assert non_math.status == AssignmentWorkflowStatus.EVALUATION_UNAVAILABLE
