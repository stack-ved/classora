"""Unit tests for evaluation confidence assessment and evidence reporting (Step 2.5)."""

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
    ConfidenceLevel,
    CriterionStatus,
    CriterionType,
    EvaluationEvidenceSummary,
    MarkingRubric,
    RubricCriterion,
    RubricEvaluationResult,
    RubricEvaluationStatus,
    VerificationMethod,
    evaluate_solution_against_rubric,
)
from app.schemas import ConfidenceInfo


def _linear_rubric() -> MarkingRubric:
    return MarkingRubric(
        question_id="q_rep_1",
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


# ------------------------------------------------------------------
# A. Evidence Generation
# ------------------------------------------------------------------
def test_evidence_for_initial_intermediate_and_final_satisfied() -> None:
    """Verify traceable criterion evidence for valid initial, intermediate, and final steps."""
    rubric = _linear_rubric()
    res = evaluate_solution_against_rubric(["2x + 4 = 10", "2x = 6", "x = 3"], rubric)
    by_id = {c.criterion_id: c for c in res.criterion_results}

    ev_init = by_id["c1_init"].evidence
    assert ev_init is not None
    assert ev_init.criterion_id == "c1_init"
    assert ev_init.step_index == 1
    assert ev_init.student_text == "2x + 4 = 10"
    assert ev_init.normalized_student == "2*x + 4 = 10"
    assert ev_init.expected_math == "2x + 4 = 10"
    assert ev_init.verification_method == VerificationMethod.EQUATION_COMPARISON
    assert ev_init.verification_outcome == "equivalent"

    ev_sub = by_id["c2_sub"].evidence
    assert ev_sub is not None
    assert ev_sub.step_index == 2
    assert ev_sub.previous_step_text == "2x + 4 = 10"
    assert ev_sub.student_text == "2x = 6"
    assert ev_sub.verification_method == VerificationMethod.STEP_TRANSITION_VERIFICATION
    assert ev_sub.verification_outcome == "valid_transition"

    ev_final = by_id["c4_final"].evidence
    assert ev_final is not None
    assert ev_final.step_index == 3
    assert ev_final.student_text == "x = 3"
    assert ev_final.verification_method == VerificationMethod.EQUATION_COMPARISON
    assert ev_final.verification_outcome == "equivalent"


def test_evidence_for_incorrect_inconclusive_unsupported_and_missing() -> None:
    """Verify accurate evidence for incorrect, inconclusive, unsupported, and missing working."""
    rubric = _linear_rubric()

    # Incorrect final answer
    res_wrong = evaluate_solution_against_rubric(["2x + 4 = 10", "2x = 6", "x = 4"], rubric)
    by_id = {c.criterion_id: c for c in res_wrong.criterion_results}
    ev_final = by_id["c4_final"].evidence
    assert ev_final is not None
    assert ev_final.step_index == 3
    assert ev_final.student_text == "x = 4"
    assert ev_final.expected_math == "x = 3"
    assert ev_final.verification_outcome == "not_equivalent"

    # Inconclusive (domain restriction)
    dom_rubric = MarkingRubric(
        question_id="q_dom",
        max_marks=2.0,
        criteria=[
            RubricCriterion(
                criterion_id="c1",
                description="Simplify expression",
                marks=2.0,
                criterion_type=CriterionType.FINAL_ANSWER,
                expected_math="x + 1",
            )
        ],
    )
    res_inc = evaluate_solution_against_rubric(["(x^2 - 1)/(x - 1)"], dom_rubric)
    ev_inc = res_inc.criterion_results[0].evidence
    assert ev_inc is not None
    assert ev_inc.verification_outcome == "inconclusive"
    assert "Teacher review is required" in ev_inc.explanation

    # Unsupported notation
    res_unsup = evaluate_solution_against_rubric(["sin(x)"], dom_rubric)
    ev_unsup = res_unsup.criterion_results[0].evidence
    assert ev_unsup is not None
    assert ev_unsup.verification_method == VerificationMethod.NOT_EXECUTED
    assert ev_unsup.verification_outcome == "unsupported_notation"

    # Missing evidence
    res_missing = evaluate_solution_against_rubric([], rubric)
    for c in res_missing.criterion_results:
        assert c.evidence is not None
        assert c.evidence.step_index is None
        assert c.evidence.student_text is None
        assert c.evidence.verification_method == VerificationMethod.NOT_EXECUTED
        assert c.evidence.verification_outcome == "not_evaluated"


# ------------------------------------------------------------------
# B. Confidence Assessment
# ------------------------------------------------------------------
def test_confidence_levels_and_non_override_guarantees() -> None:
    """Verify HIGH, MEDIUM, LOW, UNAVAILABLE confidence and that confidence never overrides math."""
    rubric = _linear_rubric()

    # All deterministically verified -> HIGH confidence, still provisional!
    res_high = evaluate_solution_against_rubric(["2x + 4 = 10", "2x = 6", "x = 3"], rubric)
    assert res_high.confidence_level == ConfidenceLevel.HIGH
    assert isinstance(res_high.confidence, ConfidenceInfo)
    assert res_high.confidence.notes is not None and "Heuristic" in res_high.confidence.notes
    assert res_high.is_provisional is True  # High confidence never finalizes grade

    # Confirmed incorrect solution -> HIGH confidence in invalidity, status stays NOT_SATISFIED / 0.0
    res_invalid = evaluate_solution_against_rubric(["3x + 1 = 7", "3x = 8", "x = 9"], rubric)
    assert res_invalid.confidence_level == ConfidenceLevel.HIGH
    assert res_invalid.awarded_marks == 0.0
    assert all(c.status == CriterionStatus.NOT_SATISFIED for c in res_invalid.criterion_results)

    # Partial deterministic + 1 inconclusive -> MEDIUM confidence, awarded_marks stays None
    res_med = evaluate_solution_against_rubric(["2x + 4 = 10", "2x = 14", "x = 3"], rubric)
    assert res_med.confidence_level == ConfidenceLevel.MEDIUM
    assert res_med.status == RubricEvaluationStatus.NEEDS_REVIEW
    assert res_med.awarded_marks is None
    assert res_med.requires_human_review is True

    # All unsupported -> LOW confidence
    res_low = evaluate_solution_against_rubric(["sin(x) = 0", "cos(x) = 1"], rubric)
    assert res_low.confidence_level == ConfidenceLevel.LOW
    assert res_low.status == RubricEvaluationStatus.UNSUPPORTED
    assert res_low.awarded_marks is None

    # Missing evidence -> UNAVAILABLE confidence
    res_unavail = evaluate_solution_against_rubric([], rubric)
    assert res_unavail.confidence_level == ConfidenceLevel.UNAVAILABLE
    assert res_unavail.confidence is not None
    assert res_unavail.confidence.overall is None
    assert res_unavail.awarded_marks is None


# ------------------------------------------------------------------
# C & D. Aggregation, Consistency, and Serialization
# ------------------------------------------------------------------
def test_overall_evidence_summary_aggregation_and_serialization() -> None:
    """Verify aggregate counts match criterion results exactly and serialize to JSON cleanly."""
    rubric = _linear_rubric()

    # Mixed satisfied + not_satisfied
    res = evaluate_solution_against_rubric(["2x + 4 = 10", "2x = 6", "x = 4"], rubric)
    summary = res.evidence_summary
    assert summary is not None
    assert summary.total_criteria == 4
    assert summary.satisfied_criteria == 2
    assert summary.not_satisfied_criteria == 2
    assert summary.inconclusive_criteria == 0
    assert summary.unsupported_criteria == 0
    assert summary.not_evaluated_criteria == 0
    assert summary.criteria_requiring_review == 0
    assert summary.evidence_completeness == 1.0
    assert summary.overall_confidence_level == ConfidenceLevel.HIGH
    assert summary.requires_human_review is False

    # JSON roundtrip
    raw_json = res.model_dump_json()
    parsed = json.loads(raw_json)
    assert parsed["evidence_summary"]["satisfied_criteria"] == 2
    assert parsed["confidence_level"] == "high"
    assert RubricEvaluationResult.model_validate_json(raw_json) == res

    # Summary validator rejects inconsistent counts
    with pytest.raises(ValidationError, match="must equal total_criteria"):
        EvaluationEvidenceSummary(
            total_criteria=4,
            satisfied_criteria=1,
            not_satisfied_criteria=1,
            inconclusive_criteria=0,
            unsupported_criteria=0,
            not_evaluated_criteria=0,
            criteria_requiring_review=0,
            evidence_completeness=0.5,
            overall_confidence_level=ConfidenceLevel.MEDIUM,
            confidence=ConfidenceInfo(overall=0.5),
            requires_human_review=False,
        )


# ------------------------------------------------------------------
# E. Security & Truncation
# ------------------------------------------------------------------
def test_evidence_truncation_and_security_against_injection() -> None:
    """Verify excessively long or hostile inputs are safely truncated with no traceback leakage."""
    rubric = _linear_rubric()
    huge_step = "x + " * 150 + "1 = 0"
    res_long = evaluate_solution_against_rubric([huge_step], rubric)
    assert res_long.awarded_marks is None
    assert res_long.requires_human_review is True
    assert res_long.criterion_results[0].evidence is not None
    ev_text = res_long.criterion_results[0].evidence.student_text
    assert ev_text is not None and len(ev_text) <= 256 and ev_text.endswith("...[truncated]")

    res_inject = evaluate_solution_against_rubric(
        ["__import__('os').system('echo pwned')", "eval('1+1')"], rubric
    )
    assert res_inject.awarded_marks is None
    assert res_inject.requires_human_review is True
    assert "Traceback" not in res_inject.model_dump_json()
