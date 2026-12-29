r"""Opt-in live Gemini Vision OCR integration test (skipped by default in offline runs).

Enable explicitly ONLY when testing against the live Gemini API with a configured key:
    $env:NYAYAMATH_RUN_LIVE_GEMINI_TESTS = "true"
    $env:GEMINI_API_KEY = "<your-key>"
    .\backend\.venv\Scripts\python.exe -m pytest backend\tests\integration\test_gemini_live_ocr.py -v
"""

import io
import os
import sys
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

# Ensure backend root is on sys.path regardless of execution working directory
backend_dir = Path(__file__).resolve().parent.parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.core.config import Settings
from app.document_processing import validate_document
from app.evaluation import (
    CriterionType,
    MarkingRubric,
    RubricCriterion,
    prepare_assignment_for_teacher_review,
)
from app.integrations.ocr import GeminiVisionOCRProvider, OCRProviderType, OCRStatus

_LIVE_ENABLED = os.getenv("NYAYAMATH_RUN_LIVE_GEMINI_TESTS", "").strip().lower() == "true"


def _make_synthetic_math_png() -> bytes:
    """Generate a small, crisp synthetic math sheet in memory without committing fixtures."""
    img = Image.new("RGB", (400, 220), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.text((30, 30), "2x + 4 = 10", fill=(0, 0, 0))
    draw.text((30, 80), "2x = 6", fill=(0, 0, 0))
    draw.text((30, 130), "x = 3", fill=(0, 0, 0))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.mark.skipif(
    not _LIVE_ENABLED,
    reason="Opt-in live Gemini test skipped by default (set NYAYAMATH_RUN_LIVE_GEMINI_TESTS=true to run).",
)
def test_live_gemini_vision_ocr_integration() -> None:
    """Verify live GeminiVisionOCRProvider returns a valid structured response preserving page identity."""
    live_settings = Settings()
    if live_settings.GEMINI_API_KEY is None:
        pytest.skip("GEMINI_API_KEY is not configured; skipping live Gemini Vision test.")

    img_bytes = _make_synthetic_math_png()
    val = validate_document(img_bytes, filename="live_test.png", content_type="image/png")
    assert val.is_valid

    rubric = MarkingRubric(
        question_id="q_live_1",
        max_marks=3.0,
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
                description="Final answer",
                marks=2.0,
                criterion_type=CriterionType.FINAL_ANSWER,
                expected_math="x = 3",
            ),
        ],
    )

    provider = GeminiVisionOCRProvider(
        api_key=live_settings.GEMINI_API_KEY.get_secret_value(),
        model=live_settings.GEMINI_OCR_MODEL,
        timeout_seconds=live_settings.GEMINI_TIMEOUT_SECONDS,
    )
    result = prepare_assignment_for_teacher_review(
        img_bytes,
        val,
        rubric,
        provider,
        submission_id="sub_live_check",
    )

    # Mandatory teacher-authority safeguards must hold on live output too
    assert result.is_provisional is True
    assert result.requires_teacher_review is True
    assert result.is_teacher_approved is False
    assert result.is_published is False
    assert result.review_package is not None

    ocr_res = result.review_package.ocr_result
    assert ocr_res.provider == OCRProviderType.GEMINI_VISION
    assert ocr_res.is_mock is False
    assert ocr_res.status in (
        OCRStatus.COMPLETED,
        OCRStatus.COMPLETED_WITH_WARNINGS,
        OCRStatus.EMPTY,
    )
    if ocr_res.pages:
        assert ocr_res.pages[0].page_index == 0
        assert ocr_res.pages[0].page_number == 1
