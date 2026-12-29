"""Unit tests for marking rubric validation, partial-credit evaluation, and No Silent Zero."""

import json
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

# Ensure backend root is on sys.path regardless of execution working directory
backend_dir = Path(__file__).resolve().parent.parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.evaluation import (
    MAX_RUBRIC_CRITERIA,
    CriterionEvaluationResult,
    CriterionStatus,
    CriterionType,
    MarkingRubric,
    RubricCriterion,
    RubricEvaluationResult,
    RubricEvaluationStatus,
    evaluate_solution_against_rubric,
)
from app.math_engine import MAX_EXPRESSION_LENGTH


def _linear_equation_rubric() -> MarkingRubric:
    """Standard 5-mark rubric for solving 2x + 4 = 10."""
    return MarkingRubric(
        question_id="q_linear_1",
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
                description="Correct subtraction of 4 from both sides",
                marks=1.0,
                criterion_type=CriterionType.INTERMEDIATE_STEP,
                expected_math="2x = 6",
            ),
            RubricCriterion(
                criterion_id="c3_div",
                description="Correct division by 2",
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


# ------------------------------------------------------------------
# A. Rubric Validation
# ------------------------------------------------------------------
def test_valid_rubric_construction() -> None:
    """Verify a well-formed marking rubric validates cleanly."""
    rubric = _linear_equation_rubric()
    assert rubric.question_id == "q_linear_1"
    assert rubric.max_marks == 5.0
    assert len(rubric.criteria) == 4


def test_rubric_validation_rejects_invalid_definitions() -> None:
    """Verify duplicate IDs, bad marks, mismatched totals, empty/excessive, and bad math fail."""
    # Duplicate criterion_id
    with pytest.raises(ValidationError, match="Duplicate criterion_id"):
        MarkingRubric(
            question_id="q1",
            max_marks=2.0,
            criteria=[
                RubricCriterion(
                    criterion_id="c1",
                    description="Step 1",
                    marks=1.0,
                    criterion_type=CriterionType.INITIAL_EQUATION,
                    expected_math="x + 1 = 2",
                ),
                RubricCriterion(
                    criterion_id="c1",
                    description="Step 2",
                    marks=1.0,
                    criterion_type=CriterionType.FINAL_ANSWER,
                    expected_math="x = 1",
                ),
            ],
        )

    # Non-positive max_marks
    with pytest.raises(ValidationError):
        MarkingRubric(
            question_id="q1",
            max_marks=0.0,
            criteria=[
                RubricCriterion(
                    criterion_id="c1",
                    description="Final",
                    marks=1.0,
                    criterion_type=CriterionType.FINAL_ANSWER,
                    expected_math="x = 1",
                )
            ],
        )

    # Criterion marks exceeding max_marks
    with pytest.raises(ValidationError, match="exceed rubric max_marks"):
        MarkingRubric(
            question_id="q1",
            max_marks=2.0,
            criteria=[
                RubricCriterion(
                    criterion_id="c1",
                    description="Final",
                    marks=3.0,
                    criterion_type=CriterionType.FINAL_ANSWER,
                    expected_math="x = 1",
                )
            ],
        )

    # Total criterion marks != max_marks
    with pytest.raises(ValidationError, match="must equal rubric max_marks"):
        MarkingRubric(
            question_id="q1",
            max_marks=5.0,
            criteria=[
                RubricCriterion(
                    criterion_id="c1",
                    description="Final",
                    marks=2.0,
                    criterion_type=CriterionType.FINAL_ANSWER,
                    expected_math="x = 1",
                )
            ],
        )

    # Empty criteria
    with pytest.raises(ValidationError):
        MarkingRubric(question_id="q1", max_marks=2.0, criteria=[])

    # Excessive criteria (> MAX_RUBRIC_CRITERIA)
    too_many = [
        RubricCriterion(
            criterion_id=f"c_{i}",
            description=f"Step {i}",
            marks=1.0,
            criterion_type=CriterionType.MANUAL_REVIEW,
        )
        for i in range(MAX_RUBRIC_CRITERIA + 1)
    ]
    with pytest.raises(ValidationError):
        MarkingRubric(question_id="q1", max_marks=float(len(too_many)), criteria=too_many)

    # Invalid / unsupported expected_math rejected at rubric creation
    with pytest.raises(ValidationError, match="Invalid expected_math"):
        RubricCriterion(
            criterion_id="c_bad",
            description="Bad expected math",
            marks=1.0,
            criterion_type=CriterionType.FINAL_ANSWER,
            expected_math="sin(x) = 1",
        )

    with pytest.raises(ValidationError, match="Invalid expected_math"):
        RubricCriterion(
            criterion_id="c_inject",
            description="Injection in rubric",
            marks=1.0,
            criterion_type=CriterionType.FINAL_ANSWER,
            expected_math="__import__('os').system('dir')",
        )

    # Overlapping / duplicate automated criteria prevented (double-marking prevention)
    with pytest.raises(ValidationError, match="double-marking prevention"):
        MarkingRubric(
            question_id="q1",
            max_marks=2.0,
            criteria=[
                RubricCriterion(
                    criterion_id="c1",
                    description="Sub 1",
                    marks=1.0,
                    criterion_type=CriterionType.INTERMEDIATE_STEP,
                    expected_math="2x = 6",
                ),
                RubricCriterion(
                    criterion_id="c2",
                    description="Sub 2 duplicate",
                    marks=1.0,
                    criterion_type=CriterionType.INTERMEDIATE_STEP,
                    expected_math="2*x = 6",
                ),
            ],
        )


# ------------------------------------------------------------------
# B & C. Criterion Evaluation and Partial Credit Allocation
# ------------------------------------------------------------------
def test_fully_correct_solution_receives_full_marks() -> None:
    """Verify a completely valid solution earns all rubric marks."""
    rubric = _linear_equation_rubric()
    result = evaluate_solution_against_rubric(["2x + 4 = 10", "2x = 6", "x = 3"], rubric)

    assert result.status == RubricEvaluationStatus.EVALUATED
    assert result.awarded_marks == 5.0
    assert result.confirmed_earned_marks == 5.0
    assert result.is_provisional is True
    assert result.requires_human_review is False
    assert all(c.status == CriterionStatus.SATISFIED for c in result.criterion_results)


def test_partially_correct_solution_wrong_final_answer() -> None:
    """Verify Task 4 example: correct earlier steps earn partial credit despite wrong final answer."""
    rubric = _linear_equation_rubric()
    result = evaluate_solution_against_rubric(["2x + 4 = 10", "2x = 6", "x = 4"], rubric)

    assert result.status == RubricEvaluationStatus.EVALUATED
    assert result.awarded_marks == 2.0
    assert result.confirmed_earned_marks == 2.0
    assert result.requires_human_review is False

    by_id = {c.criterion_id: c for c in result.criterion_results}
    assert by_id["c1_init"].status == CriterionStatus.SATISFIED
    assert by_id["c2_sub"].status == CriterionStatus.SATISFIED
    assert by_id["c3_div"].status == CriterionStatus.NOT_SATISFIED
    assert by_id["c4_final"].status == CriterionStatus.NOT_SATISFIED


def test_completely_incorrect_solution_receives_confirmed_zero() -> None:
    """Verify a clearly parsed, completely incorrect solution receives a confirmed 0.0."""
    rubric = _linear_equation_rubric()
    result = evaluate_solution_against_rubric(["3x + 1 = 7", "3x = 8", "x = 9"], rubric)

    assert result.status == RubricEvaluationStatus.EVALUATED
    assert result.awarded_marks == 0.0
    assert result.confirmed_earned_marks == 0.0
    assert result.requires_human_review is False
    assert all(c.status == CriterionStatus.NOT_SATISFIED for c in result.criterion_results)


def test_incorrect_intermediate_step_not_hidden_by_correct_final_answer() -> None:
    """Verify wrong middle step followed by correct final answer flags review instead of hiding error."""
    rubric = _linear_equation_rubric()
    result = evaluate_solution_against_rubric(["2x + 4 = 10", "2x = 14", "x = 3"], rubric)

    assert result.status == RubricEvaluationStatus.NEEDS_REVIEW
    assert result.awarded_marks is None
    assert result.confirmed_earned_marks == 1.0  # Only initial equation confirmed
    assert result.requires_human_review is True
    assert "c4_final" in result.pending_review_criteria

    by_id = {c.criterion_id: c for c in result.criterion_results}
    assert by_id["c1_init"].status == CriterionStatus.SATISFIED
    assert by_id["c2_sub"].status == CriterionStatus.NOT_SATISFIED
    assert by_id["c3_div"].status == CriterionStatus.NOT_SATISFIED
    assert by_id["c4_final"].status == CriterionStatus.INCONCLUSIVE
    assert by_id["c4_final"].awarded_marks is None


def test_expression_simplification_rubric() -> None:
    """Verify algebraic simplification/factorization criteria award partial credit accurately."""
    rubric = MarkingRubric(
        question_id="q_quad_1",
        max_marks=3.0,
        criteria=[
            RubricCriterion(
                criterion_id="c_expand",
                description="Expanded quadratic",
                marks=1.0,
                criterion_type=CriterionType.EXPRESSION_MATCH,
                expected_math="x^2 + 5x + 6",
            ),
            RubricCriterion(
                criterion_id="c_factor",
                description="Factored form",
                marks=2.0,
                criterion_type=CriterionType.FINAL_ANSWER,
                expected_math="(x + 2)(x + 3)",
            ),
        ],
    )
    res = evaluate_solution_against_rubric(["x² + 5x + 6", "(x + 2)(x + 3)"], rubric)
    assert res.status == RubricEvaluationStatus.EVALUATED
    assert res.awarded_marks == 3.0


# ------------------------------------------------------------------
# D. No Silent Zero and Human Review
# ------------------------------------------------------------------
def test_no_silent_zero_missing_evidence_unsupported_and_inconclusive() -> None:
    """Verify empty working, unsupported notation, and domain-restricted steps never silently score 0."""
    rubric = _linear_equation_rubric()

    # Missing evidence (empty steps)
    empty_res = evaluate_solution_against_rubric([], rubric)
    assert empty_res.status == RubricEvaluationStatus.NEEDS_REVIEW
    assert empty_res.awarded_marks is None
    assert empty_res.requires_human_review is True
    assert all(c.status == CriterionStatus.NOT_EVALUATED for c in empty_res.criterion_results)

    # Unsupported mathematical notation across solution
    unsup_res = evaluate_solution_against_rubric(["sin(x) = 0", "cos(x) = 1"], rubric)
    assert unsup_res.status == RubricEvaluationStatus.UNSUPPORTED
    assert unsup_res.awarded_marks is None
    assert unsup_res.requires_human_review is True

    # Domain-sensitive expression comparison -> INCONCLUSIVE + human review
    domain_rubric = MarkingRubric(
        question_id="q_dom",
        max_marks=2.0,
        criteria=[
            RubricCriterion(
                criterion_id="c_final",
                description="Simplified expression",
                marks=2.0,
                criterion_type=CriterionType.FINAL_ANSWER,
                expected_math="x + 1",
            )
        ],
    )
    dom_res = evaluate_solution_against_rubric(["(x^2 - 1)/(x - 1)"], domain_rubric)
    assert dom_res.status == RubricEvaluationStatus.NEEDS_REVIEW
    assert dom_res.awarded_marks is None
    assert dom_res.requires_human_review is True
    assert dom_res.criterion_results[0].status == CriterionStatus.INCONCLUSIVE


# ------------------------------------------------------------------
# E. Scoring Integrity and Serialization
# ------------------------------------------------------------------
def test_scoring_integrity_invariants_and_json_serialization() -> None:
    """Verify contract invariants prevent finalized scores with pending review and serialize cleanly."""
    rubric = _linear_equation_rubric()
    res = evaluate_solution_against_rubric(["2x + 4 = 10", "2x = 6", "x = 4"], rubric)
    raw_json = res.model_dump_json()
    parsed = json.loads(raw_json)
    assert parsed["awarded_marks"] == 2.0
    assert parsed["max_marks"] == 5.0
    assert RubricEvaluationResult.model_validate_json(raw_json) == res

    # Cannot mark EVALUATED while requires_human_review=True
    with pytest.raises(ValidationError, match="cannot be 'evaluated'"):
        RubricEvaluationResult(
            question_id="q1",
            rubric_version_id="v1",
            max_marks=5.0,
            status=RubricEvaluationStatus.EVALUATED,
            awarded_marks=2.0,
            confirmed_earned_marks=2.0,
            pending_review_criteria=["c1"],
            requires_human_review=True,
            explanation="Invalid finalized state.",
        )

    # Cannot assign 0.0 to an INCONCLUSIVE criterion (No Silent Zero)
    with pytest.raises(ValidationError, match="No Silent Zero"):
        CriterionEvaluationResult(
            criterion_id="c1",
            description="Step",
            max_marks=1.0,
            awarded_marks=0.0,
            status=CriterionStatus.INCONCLUSIVE,
            requires_human_review=True,
            explanation="Bad silent zero.",
        )


# ------------------------------------------------------------------
# F. Security
# ------------------------------------------------------------------
@pytest.mark.parametrize(
    "hostile_steps",
    [
        ["__import__('os').system('echo hacked')", "x = 3"],
        ["eval('2 + 2') = 4"],
        ["1 + " * (MAX_EXPRESSION_LENGTH // 2) + "1"],
        ["2x + = 10"],
    ],
)
def test_security_hostile_and_malformed_student_inputs(hostile_steps: list[str]) -> None:
    """Verify injection attempts and malformed inputs never crash or expose raw exceptions."""
    rubric = _linear_equation_rubric()
    res = evaluate_solution_against_rubric(hostile_steps, rubric)
    assert res.status in (
        RubricEvaluationStatus.NEEDS_REVIEW,
        RubricEvaluationStatus.UNSUPPORTED,
    )
    assert res.awarded_marks is None
    assert res.requires_human_review is True
    assert "Traceback" not in res.explanation
