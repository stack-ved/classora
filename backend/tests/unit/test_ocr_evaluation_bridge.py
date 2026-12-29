"""Unit tests for the conservative OCR-to-mathematical evaluation bridge (Step 4.3)."""

import json
import sys
from pathlib import Path
from unittest.mock import patch

# Ensure backend root is on sys.path regardless of execution working directory
backend_dir = Path(__file__).resolve().parent.parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.evaluation import (
    CriterionType,
    MarkingRubric,
    OCREvaluationResult,
    OCREvaluationStatus,
    PipelineStatus,
    RubricCriterion,
    evaluate_ocr_recognition,
    evaluate_submission,
    extract_solution_candidate_from_ocr,
)
from app.integrations.ocr import (
    OCRBlockType,
    OCRPageResult,
    OCRProviderType,
    OCRRecognitionResult,
    OCRStatus,
    OCRTextBlock,
)


def _linear_rubric() -> MarkingRubric:
    return MarkingRubric(
        question_id="q_ocr_1",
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


def _multi_page_clean_ocr() -> OCRRecognitionResult:
    return OCRRecognitionResult(
        submission_id="sub_bridge_1",
        status=OCRStatus.COMPLETED,
        provider=OCRProviderType.GEMINI_VISION,
        is_mock=False,
        page_count=2,
        pages=[
            OCRPageResult(
                page_index=0,
                page_number=1,
                extracted_text="Question 1: Solve\n2x + 4 = 10\n2x = 6",
                blocks=[
                    OCRTextBlock(
                        reading_order=0,
                        text="Question 1: Solve",
                        block_type=OCRBlockType.TEXT,
                    ),
                    OCRTextBlock(
                        reading_order=1,
                        text="2x + 4 = 10",
                        block_type=OCRBlockType.EQUATION,
                        confidence=0.96,
                    ),
                    OCRTextBlock(
                        reading_order=2,
                        text="2x = 6",
                        block_type=OCRBlockType.EQUATION,
                        confidence=None,  # Missing confidence stays None
                    ),
                ],
                confidence=0.95,
            ),
            OCRPageResult(
                page_index=1,
                page_number=2,
                extracted_text="x = 3",
                blocks=[
                    OCRTextBlock(
                        reading_order=0,
                        text="x = 3",
                        block_type=OCRBlockType.EQUATION,
                        confidence=0.94,
                    )
                ],
            ),
        ],
    )


def test_successful_multi_page_conversion_and_phase2_integration() -> None:
    """1–8, 10, 15–17, 19, 21–26: Multi-page OCR -> candidate -> Phase 2 pipeline."""
    ocr_res = _multi_page_clean_ocr()
    rubric = _linear_rubric()

    # Verify candidate extraction preserves ordering, source refs, confidence, and skips TEXT
    candidate = extract_solution_candidate_from_ocr(ocr_res)
    assert candidate.is_suitable_for_evaluation is True
    assert [s.step_index for s in candidate.steps] == [1, 2, 3]
    assert [s.text for s in candidate.steps] == ["2x + 4 = 10", "2x = 6", "x = 3"]
    assert candidate.steps[0].source.page_number == 1
    assert candidate.steps[0].source.block_reading_order == 1
    assert candidate.steps[0].ocr_confidence == 0.96
    assert candidate.steps[1].ocr_confidence is None  # Missing confidence remains None
    assert candidate.steps[2].source.page_number == 2
    assert candidate.steps[2].source.block_reading_order == 0
    assert len(candidate.excluded_explanatory_blocks) == 1
    assert candidate.excluded_explanatory_blocks[0].block_type == OCRBlockType.TEXT

    # Verify Phase 2 evaluate_submission is actually invoked (not duplicated)
    with patch(
        "app.evaluation.ocr_bridge.evaluate_submission", wraps=evaluate_submission
    ) as spy_eval:
        bridge_res = evaluate_ocr_recognition(ocr_res, rubric)
        spy_eval.assert_called_once()

    assert bridge_res.status == OCREvaluationStatus.READY_FOR_TEACHER_REVIEW
    assert bridge_res.submission_id == "sub_bridge_1"
    assert bridge_res.provisional_awarded_marks == 5.0
    assert bridge_res.provisional_confirmed_marks == 5.0
    assert bridge_res.pipeline_result is not None
    assert bridge_res.pipeline_result.status == PipelineStatus.EVALUATED
    # Mandatory teacher-review & provisional safeguards
    assert bridge_res.based_on_ocr is True
    assert bridge_res.is_provisional is True
    assert bridge_res.is_teacher_approved is False
    assert bridge_res.is_published is False
    assert bridge_res.requires_teacher_review is True
    assert bridge_res.ocr_result == ocr_res

    # JSON serialization roundtrip
    raw_json = bridge_res.model_dump_json()
    assert json.loads(raw_json)["status"] == "ready_for_teacher_review"
    assert OCREvaluationResult.model_validate_json(raw_json) == bridge_res


def test_ambiguous_blocks_and_uncertain_ocr_never_become_math_error() -> None:
    """9, 14, 20, 24: Ambiguous blocks and uncertain OCR hold for manual teacher review."""
    rubric = _linear_rubric()

    # Uncertain OCR (COMPLETED_WITH_WARNINGS) -> NEEDS_MANUAL_TRANSCRIPTION, no math error
    uncertain_ocr = OCRRecognitionResult(
        submission_id="sub_unc_1",
        status=OCRStatus.COMPLETED_WITH_WARNINGS,
        provider=OCRProviderType.GEMINI_VISION,
        page_count=1,
        pages=[
            OCRPageResult(
                page_index=0,
                page_number=1,
                extracted_text="2x + ? = 10",
                blocks=[
                    OCRTextBlock(
                        reading_order=0,
                        text="2x + ? = 10",
                        block_type=OCRBlockType.EQUATION,
                    )
                ],
                warnings=["Digit after '+' is illegible."],
                requires_human_review=True,
            )
        ],
        warnings=["Digit after '+' is illegible."],
        requires_human_review=True,
    )
    res_unc = evaluate_ocr_recognition(uncertain_ocr, rubric)
    assert res_unc.status == OCREvaluationStatus.NEEDS_MANUAL_TRANSCRIPTION
    assert res_unc.pipeline_result is None
    assert res_unc.provisional_awarded_marks is None
    assert res_unc.requires_teacher_review is True

    # Ambiguous MIXED block preserved and flagged for manual transcription
    mixed_ocr = OCRRecognitionResult(
        submission_id="sub_mix_1",
        status=OCRStatus.COMPLETED,
        provider=OCRProviderType.GEMINI_VISION,
        page_count=1,
        pages=[
            OCRPageResult(
                page_index=0,
                page_number=1,
                extracted_text="so 2x = 6 therefore",
                blocks=[
                    OCRTextBlock(
                        reading_order=0,
                        text="so 2x = 6 therefore",
                        block_type=OCRBlockType.MIXED,
                    )
                ],
            )
        ],
    )
    res_mix = evaluate_ocr_recognition(mixed_ocr, rubric)
    assert res_mix.status == OCREvaluationStatus.NEEDS_MANUAL_TRANSCRIPTION
    assert res_mix.pipeline_result is None
    assert res_mix.provisional_awarded_marks is None
    assert res_mix.solution_candidate is not None
    assert res_mix.solution_candidate.ambiguous_step_indices == [1]


def test_non_math_empty_failed_ocr_and_invalid_rubric() -> None:
    """11, 12, 13, 18: Non-math text, empty OCR, failed OCR, and invalid rubric fail safely."""
    rubric = _linear_rubric()

    # Non-mathematical prose only -> EVALUATION_UNAVAILABLE (no zero marks!)
    prose_ocr = OCRRecognitionResult(
        submission_id="sub_prose",
        status=OCRStatus.COMPLETED,
        provider=OCRProviderType.GEMINI_VISION,
        page_count=1,
        pages=[
            OCRPageResult(
                page_index=0,
                page_number=1,
                extracted_text="I forgot my formula sheet today.",
                blocks=[
                    OCRTextBlock(
                        reading_order=0,
                        text="I forgot my formula sheet today.",
                        block_type=OCRBlockType.TEXT,
                    )
                ],
            )
        ],
    )
    res_prose = evaluate_ocr_recognition(prose_ocr, rubric)
    assert res_prose.status == OCREvaluationStatus.EVALUATION_UNAVAILABLE
    assert res_prose.provisional_awarded_marks is None
    assert res_prose.pipeline_result is None

    # Empty OCR -> NEEDS_MANUAL_TRANSCRIPTION
    empty_ocr = OCRRecognitionResult(
        submission_id="sub_empty",
        status=OCRStatus.EMPTY,
        provider=OCRProviderType.GEMINI_VISION,
        requires_human_review=True,
    )
    res_empty = evaluate_ocr_recognition(empty_ocr, rubric)
    assert res_empty.status == OCREvaluationStatus.NEEDS_MANUAL_TRANSCRIPTION
    assert res_empty.provisional_awarded_marks is None

    # Failed OCR -> FAILED
    failed_ocr = OCRRecognitionResult(
        submission_id="sub_fail",
        status=OCRStatus.FAILED,
        provider=OCRProviderType.GEMINI_VISION,
        error_code="provider_timeout",
        error_message="Timed out.",
        requires_human_review=True,
    )
    res_failed = evaluate_ocr_recognition(failed_ocr, rubric)
    assert res_failed.status == OCREvaluationStatus.FAILED
    assert res_failed.error_code == "provider_timeout"
    assert res_failed.provisional_awarded_marks is None

    # Invalid rubric -> FAILED cleanly
    res_bad_rubric = evaluate_ocr_recognition(_multi_page_clean_ocr(), None)  # type: ignore[arg-type]
    assert res_bad_rubric.status == OCREvaluationStatus.FAILED
    assert res_bad_rubric.error_code == "invalid_rubric"
    assert res_bad_rubric.provisional_awarded_marks is None
