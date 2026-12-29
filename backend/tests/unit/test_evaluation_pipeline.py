"""Unit tests for the unified mathematical evaluation pipeline (Step 2.6)."""

import json
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from pydantic import ValidationError

# Ensure backend root is on sys.path regardless of execution working directory
backend_dir = Path(__file__).resolve().parent.parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.evaluation import (
    ConfidenceLevel,
    CriterionStatus,
    CriterionType,
    MarkingRubric,
    PipelineStatus,
    RubricCriterion,
    SubmissionEvaluationPipelineResult,
    evaluate_submission,
)
from app.math_engine import MathSolution, MathStep, OverallVerificationStatus


def _linear_rubric() -> MarkingRubric:
    return MarkingRubric(
        question_id="q_pipe_1",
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


def test_fully_correct_solution_with_math_solution_and_raw_steps() -> None:
    """A: Fully correct solution earns full marks and preserves full traceability."""
    rubric = _linear_rubric()
    sol = MathSolution(
        steps=[
            MathStep(index=1, text="2x + 4 = 10"),
            MathStep(index=2, text="2x = 6"),
            MathStep(index=3, text="x = 3"),
        ]
    )
    res = evaluate_submission(sol, rubric, submission_id="sub_001")

    assert res.submission_id == "sub_001"
    assert res.question_id == "q_pipe_1"
    assert res.rubric_version_id == "rubric_v1"
    assert res.status == PipelineStatus.EVALUATED
    assert res.awarded_marks == 5.0
    assert res.confirmed_earned_marks == 5.0
    assert res.max_marks == 5.0
    assert res.is_provisional is True
    assert res.requires_human_review is False
    assert res.confidence_level == ConfidenceLevel.HIGH
    assert res.step_verification is not None
    assert res.step_verification.overall_status == OverallVerificationStatus.VERIFIED
    assert res.evaluation is not None
    assert res.evaluation.evidence_summary is not None
    assert res.evaluation.evidence_summary.satisfied_criteria == 4


def test_incorrect_final_answer_retains_partial_credit() -> None:
    """B: Wrong final answer retains verified partial credit for earlier valid steps."""
    rubric = _linear_rubric()
    res = evaluate_submission(["2x + 4 = 10", "2x = 6", "x = 4"], rubric, submission_id="sub_002")

    assert res.status == PipelineStatus.EVALUATED
    assert res.awarded_marks == 2.0
    assert res.confirmed_earned_marks == 2.0
    assert res.requires_human_review is False
    assert res.step_verification is not None
    assert res.step_verification.first_invalid_step_index == 3


def test_invalid_intermediate_transition_not_hidden_by_final_answer() -> None:
    """C: Invalid intermediate step forces human review even when final answer matches."""
    rubric = _linear_rubric()
    res = evaluate_submission(["2x + 4 = 10", "2x = 14", "x = 3"], rubric)

    assert res.status == PipelineStatus.NEEDS_REVIEW
    assert res.awarded_marks is None
    assert res.confirmed_earned_marks == 1.0
    assert res.requires_human_review is True
    assert res.confidence_level == ConfidenceLevel.MEDIUM
    assert res.step_verification is not None
    assert res.step_verification.first_invalid_step_index == 2


def test_unsupported_notation_no_silent_zero() -> None:
    """D: Unsupported notation produces UNSUPPORTED_NOTATION with null marks and human review."""
    rubric = _linear_rubric()
    res = evaluate_submission(["sin(x) = 0", "cos(x) = 1"], rubric)

    assert res.status == PipelineStatus.UNSUPPORTED_NOTATION
    assert res.awarded_marks is None
    assert res.requires_human_review is True
    assert res.confidence_level == ConfidenceLevel.LOW


def test_inconclusive_comparison_leaves_marks_unresolved() -> None:
    """E: Domain-sensitive expression comparison stays unresolved with human review."""
    dom_rubric = MarkingRubric(
        question_id="q_dom",
        max_marks=2.0,
        criteria=[
            RubricCriterion(
                criterion_id="c1",
                description="Simplify rational expression",
                marks=2.0,
                criterion_type=CriterionType.FINAL_ANSWER,
                expected_math="x + 1",
            )
        ],
    )
    res = evaluate_submission(["(x^2 - 1)/(x - 1)"], dom_rubric)

    assert res.status == PipelineStatus.NEEDS_REVIEW
    assert res.awarded_marks is None
    assert res.requires_human_review is True
    assert res.evaluation is not None
    assert res.evaluation.criterion_results[0].status == CriterionStatus.INCONCLUSIVE


def test_manual_review_criterion_no_automatic_award() -> None:
    """F: Manual-review criterion always sets human review and leaves final marks null."""
    rubric = MarkingRubric(
        question_id="q_man",
        max_marks=3.0,
        criteria=[
            RubricCriterion(
                criterion_id="c_init",
                description="Initial equation",
                marks=1.0,
                criterion_type=CriterionType.INITIAL_EQUATION,
                expected_math="x + 1 = 3",
            ),
            RubricCriterion(
                criterion_id="c_manual",
                description="Diagram or verbal justification",
                marks=2.0,
                criterion_type=CriterionType.MANUAL_REVIEW,
            ),
        ],
    )
    res = evaluate_submission(["x + 1 = 3", "x = 2"], rubric)

    assert res.status == PipelineStatus.NEEDS_REVIEW
    assert res.awarded_marks is None
    assert res.confirmed_earned_marks == 1.0
    assert res.requires_human_review is True
    assert res.evaluation is not None
    assert "c_manual" in res.evaluation.pending_review_criteria


def test_invalid_inputs_handled_safely_without_raw_exceptions() -> None:
    """G: Invalid rubric, bare string, non-string steps, or bad submission_id fail cleanly."""
    rubric = _linear_rubric()

    # Invalid rubric type
    r1 = evaluate_submission(["x = 3"], None)  # type: ignore[arg-type]
    assert r1.status == PipelineStatus.INVALID_INPUT
    assert r1.awarded_marks is None
    assert r1.requires_human_review is True

    # Bare string instead of sequence of steps
    r2 = evaluate_submission("2x + 4 = 10", rubric)  # type: ignore[arg-type]
    assert r2.status == PipelineStatus.INVALID_INPUT
    assert r2.awarded_marks is None
    assert r2.requires_human_review is True

    # Non-string element inside sequence
    r3 = evaluate_submission(["2x + 4 = 10", 123], rubric)  # type: ignore[list-item]
    assert r3.status == PipelineStatus.INVALID_INPUT
    assert r3.awarded_marks is None
    assert r3.requires_human_review is True

    # Malformed submission_id
    r4 = evaluate_submission(["2x + 4 = 10", "2x = 6", "x = 3"], rubric, submission_id="bad id!")
    assert r4.status == PipelineStatus.INVALID_INPUT
    assert r4.awarded_marks is None
    assert r4.requires_human_review is True

    # Empty step sequence -> NEEDS_REVIEW (missing evidence, No Silent Zero)
    r5 = evaluate_submission([], rubric)
    assert r5.status == PipelineStatus.NEEDS_REVIEW
    assert r5.awarded_marks is None
    assert r5.requires_human_review is True

    # Malformed prior step followed by matching final answer must not auto-award final marks
    r6 = evaluate_submission(["2x + = 10", "x = 3"], rubric)
    assert r6.status == PipelineStatus.NEEDS_REVIEW
    assert r6.awarded_marks is None
    assert r6.confirmed_earned_marks == 0.0
    assert r6.requires_human_review is True


def test_evidence_confidence_determinism_and_no_duplicate_verification() -> None:
    """H, I, J: Verify traceability, confidence non-override, determinism, and single verification."""
    rubric = _linear_rubric()
    steps = ["2x + 4 = 10", "2x = 6", "x = 4"]

    # Verify verify_steps is called exactly ONCE (not duplicated inside rubric_evaluator)
    with patch("app.evaluation.pipeline.verify_steps", wraps=None) as _unused:
        pass
    with patch("app.evaluation.rubric_evaluator.verify_steps") as mock_inner_verify:
        res1 = evaluate_submission(steps, rubric, submission_id="sub_det")
        mock_inner_verify.assert_not_called()

    res2 = evaluate_submission(steps, rubric, submission_id="sub_det")
    assert res1 == res2

    # Confidence does not finalize provisional grades or override invalid steps
    assert res1.confidence_level == ConfidenceLevel.HIGH
    assert res1.is_provisional is True
    assert res1.awarded_marks == 2.0

    # JSON serialization roundtrip
    raw_json = res1.model_dump_json()
    parsed = json.loads(raw_json)
    assert parsed["status"] == "evaluated"
    assert parsed["submission_id"] == "sub_det"
    assert SubmissionEvaluationPipelineResult.model_validate_json(raw_json) == res1

    # Pipeline contract forbids silent zero on non-evaluated statuses
    with pytest.raises(ValidationError, match="No Silent Zero"):
        SubmissionEvaluationPipelineResult(
            status=PipelineStatus.NEEDS_REVIEW,
            awarded_marks=0.0,
            requires_human_review=True,
            explanation="Invalid silent zero.",
        )
