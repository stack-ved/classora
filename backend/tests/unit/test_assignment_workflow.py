"""Unit tests for the unified assignment evaluation preparation workflow (Step 4.4)."""

import io
import json
import sys
from pathlib import Path

import httpx
import pymupdf
from PIL import Image, ImageDraw

# Ensure backend root is on sys.path regardless of execution working directory
backend_dir = Path(__file__).resolve().parent.parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.document_processing import (
    DocumentValidationErrorCode,
    DocumentValidationResult,
    validate_document,
)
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
    OCRProviderType,
    OCRTextBlock,
)


def _linear_rubric() -> MarkingRubric:
    return MarkingRubric(
        question_id="q_wf_1",
        rubric_version_id="rubric_v1",
        max_marks=5.0,
        criteria=[
            RubricCriterion(
                criterion_id="c1_init",
                description="Correct initial equation",
                marks=1.0,
                criterion_type=CriterionType.INITIAL_EQUATION,
                expected_math="2x + 4 = 10",
            ),
            RubricCriterion(
                criterion_id="c2_sub",
                description="Correct subtraction",
                marks=1.0,
                criterion_type=CriterionType.INTERMEDIATE_STEP,
                expected_math="2x = 6",
            ),
            RubricCriterion(
                criterion_id="c3_div",
                description="Correct division",
                marks=1.0,
                criterion_type=CriterionType.INTERMEDIATE_STEP,
                expected_math="x = 3",
            ),
            RubricCriterion(
                criterion_id="c4_final",
                description="Correct final answer",
                marks=2.0,
                criterion_type=CriterionType.FINAL_ANSWER,
                expected_math="x = 3",
            ),
        ],
    )


def _make_good_png() -> bytes:
    img = Image.new("RGB", (200, 200), color=(248, 248, 248))
    draw = ImageDraw.Draw(img)
    for y in range(20, 180, 18):
        draw.line([(20, y), (180, y)], fill=(20, 20, 20), width=2)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_dark_png() -> bytes:
    img = Image.new("RGB", (200, 200), color=(25, 25, 25))
    draw = ImageDraw.Draw(img)
    for y in range(20, 180, 20):
        draw.line([(20, y), (180, y)], fill=(50, 50, 50), width=2)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_two_page_pdf() -> bytes:
    doc = pymupdf.open()
    for _ in range(2):
        page = doc.new_page(width=300, height=300)
        for y in range(30, 270, 25):
            page.draw_line((20, y), (280, y), color=(0, 0, 0), width=2)
    data = doc.tobytes()
    doc.close()
    return data


def test_single_and_multi_page_workflow_with_gemini_and_mock_providers(
    tmp_path: Path, monkeypatch
) -> None:
    """1–13, 22–24, 28, 30: Single/multi-page workflow, Gemini & Mock, traceability, JSON, no disk."""
    monkeypatch.chdir(tmp_path)
    rubric = _linear_rubric()

    # 1. Single-page PNG with MockOCRProvider
    png_bytes = _make_good_png()
    val_png = validate_document(png_bytes, filename="hw.png", content_type="image/png")
    mock_provider = MockOCRProvider(
        canned_pages=[
            OCRPageResult(
                page_index=0,
                page_number=1,
                extracted_text="2x + 4 = 10\n2x = 6\nx = 3",
                blocks=[
                    OCRTextBlock(reading_order=0, text="2x + 4 = 10", block_type=OCRBlockType.EQUATION),
                    OCRTextBlock(reading_order=1, text="2x = 6", block_type=OCRBlockType.EQUATION),
                    OCRTextBlock(reading_order=2, text="x = 3", block_type=OCRBlockType.EQUATION),
                ],
            )
        ]
    )
    res_mock = prepare_assignment_for_teacher_review(
        png_bytes, val_png, rubric, mock_provider, submission_id="sub_wf_01"
    )

    assert res_mock.status == AssignmentWorkflowStatus.EVALUATION_READY_FOR_REVIEW
    assert res_mock.submission_id == "sub_wf_01"
    assert res_mock.is_provisional is True
    assert res_mock.requires_teacher_review is True
    assert res_mock.is_teacher_approved is False
    assert res_mock.is_published is False
    assert res_mock.review_package is not None
    pkg = res_mock.review_package
    assert pkg.provisional_awarded_marks == 5.0
    assert pkg.prepared_document.pages[0].original_image_bytes == png_bytes
    assert pkg.ocr_result.is_mock is True
    assert pkg.ocr_evaluation.solution_candidate is not None
    assert pkg.ocr_evaluation.solution_candidate.steps[0].source.page_number == 1
    assert pkg.ocr_evaluation.pipeline_result is not None
    assert pkg.ocr_evaluation.pipeline_result.evaluation is not None
    assert pkg.ocr_evaluation.pipeline_result.evaluation.evidence_summary is not None

    # 2. Multi-page PDF with mocked-HTTP GeminiVisionOCRProvider
    pdf_bytes = _make_two_page_pdf()
    val_pdf = validate_document(pdf_bytes, filename="hw.pdf", content_type="application/pdf")
    gemini_payloads = [
        {
            "extracted_text": "2x + 4 = 10\n2x = 6",
            "blocks": [
                {"text": "2x + 4 = 10", "block_type": "equation"},
                {"text": "2x = 6", "block_type": "equation"},
            ],
            "warnings": [],
            "is_uncertain": False,
        },
        {
            "extracted_text": "x = 4",
            "blocks": [{"text": "x = 4", "block_type": "equation"}],
            "warnings": [],
            "is_uncertain": False,
        },
    ]
    call_idx = 0

    def _handler(_req: httpx.Request) -> httpx.Response:
        nonlocal call_idx
        body = {"candidates": [{"content": {"parts": [{"text": json.dumps(gemini_payloads[call_idx])}]}}]}
        call_idx += 1
        return httpx.Response(200, json=body)

    secret = "TEST-SECRET-KEY-NEVER-LEAK"
    gemini = GeminiVisionOCRProvider(
        api_key=secret,
        http_client=httpx.Client(transport=httpx.MockTransport(_handler)),
    )
    res_gem = prepare_assignment_for_teacher_review(
        pdf_bytes, val_pdf, rubric, gemini, submission_id="sub_wf_02"
    )
    assert res_gem.status == AssignmentWorkflowStatus.EVALUATION_READY_FOR_REVIEW
    assert res_gem.review_package is not None
    assert res_gem.review_package.page_count == 2
    assert res_gem.review_package.ocr_result.provider == OCRProviderType.GEMINI_VISION
    assert res_gem.review_package.ocr_result.is_mock is False
    # Partial credit: 2/5 marks (initial + subtraction valid; division/final wrong)
    assert res_gem.review_package.provisional_awarded_marks == 2.0
    assert secret not in res_gem.model_dump_json()

    # JSON round-trip & zero disk writes
    raw_json = res_gem.model_dump_json()
    assert AssignmentWorkflowResult.model_validate_json(raw_json) == res_gem
    assert list(tmp_path.iterdir()) == []


def test_ambiguous_empty_poor_quality_and_non_math_outcomes() -> None:
    """14, 15, 18, 21, 29: Ambiguous/empty OCR, poor quality warnings, and non-math prose."""
    rubric = _linear_rubric()
    png_bytes = _make_good_png()
    val_png = validate_document(png_bytes, filename="hw.png")

    # 15: Empty OCR -> NEEDS_MANUAL_TRANSCRIPTION, no fabricated marks
    res_empty = prepare_assignment_for_teacher_review(png_bytes, val_png, rubric, MockOCRProvider())
    assert res_empty.status == AssignmentWorkflowStatus.NEEDS_MANUAL_TRANSCRIPTION
    assert res_empty.review_package is not None
    assert res_empty.review_package.provisional_awarded_marks is None

    # 14: Ambiguous OCR -> NEEDS_MANUAL_TRANSCRIPTION
    ambig_provider = MockOCRProvider(
        canned_pages=[
            OCRPageResult(
                page_index=0,
                page_number=1,
                extracted_text="2x + ? = 10",
                blocks=[OCRTextBlock(reading_order=0, text="2x + ? = 10", block_type=OCRBlockType.MIXED)],
                warnings=["Ambiguous handwritten digit."],
                requires_human_review=True,
            )
        ]
    )
    res_ambig = prepare_assignment_for_teacher_review(png_bytes, val_png, rubric, ambig_provider)
    assert res_ambig.status == AssignmentWorkflowStatus.NEEDS_MANUAL_TRANSCRIPTION
    assert res_ambig.review_package is not None
    assert res_ambig.review_package.provisional_awarded_marks is None

    # 21: Non-mathematical text -> EVALUATION_UNAVAILABLE
    prose_provider = MockOCRProvider(
        canned_pages=[
            OCRPageResult(
                page_index=0,
                page_number=1,
                extracted_text="Please check my notebook.",
                blocks=[
                    OCRTextBlock(
                        reading_order=0,
                        text="Please check my notebook.",
                        block_type=OCRBlockType.TEXT,
                    )
                ],
            )
        ]
    )
    res_prose = prepare_assignment_for_teacher_review(png_bytes, val_png, rubric, prose_provider)
    assert res_prose.status == AssignmentWorkflowStatus.EVALUATION_UNAVAILABLE
    assert res_prose.review_package is not None
    assert res_prose.review_package.provisional_awarded_marks is None

    # 18: Poor visual quality continues with warnings and still requires teacher review
    dark_bytes = _make_dark_png()
    val_dark = validate_document(dark_bytes, filename="dark.png")
    ok_provider = MockOCRProvider(
        canned_pages=[
            OCRPageResult(
                page_index=0,
                page_number=1,
                extracted_text="2x + 4 = 10\n2x = 6\nx = 3",
                blocks=[
                    OCRTextBlock(reading_order=0, text="2x + 4 = 10", block_type=OCRBlockType.EQUATION),
                    OCRTextBlock(reading_order=1, text="2x = 6", block_type=OCRBlockType.EQUATION),
                    OCRTextBlock(reading_order=2, text="x = 3", block_type=OCRBlockType.EQUATION),
                ],
            )
        ]
    )
    res_dark = prepare_assignment_for_teacher_review(dark_bytes, val_dark, rubric, ok_provider)
    assert res_dark.status == AssignmentWorkflowStatus.EVALUATION_READY_FOR_REVIEW
    assert res_dark.review_package is not None
    assert len(res_dark.review_package.document_warnings) >= 1
    assert res_dark.requires_teacher_review is True


def test_ocr_failure_missing_key_doc_failure_and_invalid_rubric() -> None:
    """16, 17, 19, 20, 25, 26, 27: Failures preserve safety, never leak secrets or auto-mock."""
    rubric = _linear_rubric()
    png_bytes = _make_good_png()
    val_png = validate_document(png_bytes, filename="hw.png")

    # 17, 27: Missing Gemini API key -> OCR_FAILED (never silently falls back to mock)
    no_key_gemini = GeminiVisionOCRProvider(api_key="")
    res_no_key = prepare_assignment_for_teacher_review(png_bytes, val_png, rubric, no_key_gemini)
    assert res_no_key.status == AssignmentWorkflowStatus.OCR_FAILED
    assert res_no_key.error_code == "missing_api_key"
    assert res_no_key.review_package is not None
    assert res_no_key.review_package.ocr_result.is_mock is False
    assert res_no_key.review_package.provisional_awarded_marks is None
    # Original student pages remain preserved for manual teacher review
    assert res_no_key.review_package.prepared_document.pages[0].original_image_bytes == png_bytes

    # 16, 25: Unexpected provider crash caught safely without traceback leakage
    class _CrashingProvider:
        provider_type = OCRProviderType.GEMINI_VISION

        def recognize(self, _req):
            raise RuntimeError("internal secret crash detail")

    res_crash = prepare_assignment_for_teacher_review(
        png_bytes, val_png, rubric, _CrashingProvider()
    )
    assert res_crash.status == AssignmentWorkflowStatus.OCR_FAILED
    assert res_crash.error_code == "provider_unexpected_error"
    assert "internal secret crash detail" not in res_crash.model_dump_json()

    # 19: Document preparation failure (invalid validation)
    bad_val = DocumentValidationResult(
        is_valid=False,
        file_size_bytes=0,
        error_code=DocumentValidationErrorCode.EMPTY_FILE,
        message="Empty.",
    )
    res_doc_fail = prepare_assignment_for_teacher_review(b"", bad_val, rubric, MockOCRProvider())
    assert res_doc_fail.status == AssignmentWorkflowStatus.DOCUMENT_PREPARATION_FAILED
    assert res_doc_fail.review_package is None

    # 20: Invalid rubric
    res_bad_rubric = prepare_assignment_for_teacher_review(
        png_bytes, val_png, None, MockOCRProvider()  # type: ignore[arg-type]
    )
    assert res_bad_rubric.status == AssignmentWorkflowStatus.INVALID_INPUT
    assert res_bad_rubric.error_code == "invalid_rubric"
    assert res_bad_rubric.review_package is None
