"""Unit tests for deterministic mathematical step-by-step verification."""

import json
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

# Ensure backend root is on sys.path regardless of execution working directory
backend_dir = Path(__file__).resolve().parent.parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.math_engine import (
    MAX_EXPRESSION_LENGTH,
    MAX_SOLUTION_STEPS,
    MathSolution,
    MathStep,
    OverallVerificationStatus,
    SolutionVerificationResult,
    StepVerificationStatus,
    verify_solution,
    verify_step_transition,
    verify_steps,
)


@pytest.mark.parametrize(
    ("prev_step", "curr_step"),
    [
        ("2x + 4 = 10", "2x = 6"),                 # Subtraction
        ("x - 4 = 6", "x = 10"),                   # Addition
        ("x/2 = 5", "x = 10"),                     # Multiplication
        ("2x = 6", "x = 3"),                       # Division
        ("(x + 2)(x + 3) = 0", "x² + 5x + 6 = 0"), # Expansion (with Unicode superscript)
        ("x² + 5x + 6 = 0", "(x + 2)(x + 3) = 0"), # Factorization
        ("2 + 3 + x = 5 + x", "x + 5 = 5 + x"),    # Simplification
        ("2x + 3x", "5x"),                         # Expression simplification
    ],
)
def test_valid_step_transitions(prev_step: str, curr_step: str) -> None:
    """Verify valid algebraic step transitions are marked VALID."""
    tr = verify_step_transition(prev_step, curr_step)
    assert tr.status == StepVerificationStatus.VALID
    assert tr.requires_human_review is False
    assert tr.previous_normalized is not None
    assert tr.current_normalized is not None


@pytest.mark.parametrize(
    ("prev_step", "curr_step"),
    [
        ("2x + 4 = 10", "2x = 14"),                # Incorrect subtraction
        ("x - 4 = 6", "x = 2"),                    # Incorrect addition
        ("2x = 8", "x = 5"),                       # Incorrect division
        ("x/2 = 5", "x = 2.5"),                    # Incorrect multiplication
        ("(x + 2)(x + 3) = 0", "x² + 5x + 5 = 0"), # Incorrect expansion
        ("x² + 5x + 6 = 0", "(x + 1)(x + 6) = 0"), # Incorrect factorization
        ("x + 5 = 10", "x = 10"),                  # Dropped term
    ],
)
def test_invalid_step_transitions(prev_step: str, curr_step: str) -> None:
    """Verify mathematically invalid transitions are detected as INVALID."""
    tr = verify_step_transition(prev_step, curr_step)
    assert tr.status == StepVerificationStatus.INVALID
    assert tr.requires_human_review is False


@pytest.mark.parametrize(
    ("prev_step", "curr_step", "expected_status"),
    [
        ("(x^2 - 1)/(x - 1)", "x + 1", StepVerificationStatus.INCONCLUSIVE),
        ("1/x = 2", "2x = 1", StepVerificationStatus.INCONCLUSIVE),
        ("sqrt(x) = 3", "x = 9", StepVerificationStatus.INCONCLUSIVE),
        ("sqrt(x)^2", "x", StepVerificationStatus.INCONCLUSIVE),
        ("sin(x) = 0", "x = 0", StepVerificationStatus.UNSUPPORTED_NOTATION),
    ],
)
def test_uncertain_and_unsupported_transitions(
    prev_step: str, curr_step: str, expected_status: StepVerificationStatus
) -> None:
    """Verify domain-sensitive, radical, and unsupported transitions require human review."""
    tr = verify_step_transition(prev_step, curr_step)
    assert tr.status == expected_status
    assert tr.requires_human_review is True


def test_complete_solution_all_valid() -> None:
    """Verify a multi-step solution with all valid transitions returns VERIFIED."""
    result = verify_steps(["2x + 4 = 10", "2x = 6", "x = 3"])
    assert result.overall_status == OverallVerificationStatus.VERIFIED
    assert result.valid_transitions == 2
    assert result.invalid_transitions == 0
    assert result.inconclusive_transitions == 0
    assert result.first_invalid_step_index is None
    assert result.requires_human_review is False
    assert len(result.transitions) == 2
    assert result.steps[0].normalized == "2*x + 4 = 10"
    assert result.steps[2].normalized == "x = 3"


def test_complete_solution_with_one_and_multiple_invalid_transitions() -> None:
    """Verify first invalid transition is identified even if the final answer matches."""
    # Step 1 -> 2 is invalid (2x = 14), Step 2 -> 3 is also invalid even though x = 3 is right!
    res_multi = verify_steps(["2x + 4 = 10", "2x = 14", "x = 3"])
    assert res_multi.overall_status == OverallVerificationStatus.INVALID
    assert res_multi.invalid_transitions == 2
    assert res_multi.first_invalid_step_index == 2

    # Only Step 2 -> 3 is invalid
    res_one = verify_steps(["2x + 4 = 10", "2x = 6", "x = 4"])
    assert res_one.overall_status == OverallVerificationStatus.INVALID
    assert res_one.valid_transitions == 1
    assert res_one.invalid_transitions == 1
    assert res_one.first_invalid_step_index == 3


def test_complete_solution_with_inconclusive_transition() -> None:
    """Verify a solution containing an inconclusive transition is NEVER marked VERIFIED."""
    res = verify_steps(["(x^2 - 1)/(x - 1)", "x + 1", "1 + x"])
    assert res.overall_status == OverallVerificationStatus.INCONCLUSIVE
    assert res.valid_transitions == 1
    assert res.inconclusive_transitions == 1
    assert res.invalid_transitions == 0
    assert res.requires_human_review is True


def test_empty_single_step_ordering_and_excessive_steps() -> None:
    """Verify edge cases: empty, single-step, bad ordering, and excessive step counts."""
    empty_res = verify_steps([])
    assert empty_res.overall_status == OverallVerificationStatus.INVALID_INPUT

    single_res = verify_steps(["x = 3"])
    assert single_res.overall_status == OverallVerificationStatus.INCONCLUSIVE
    assert single_res.requires_human_review is True
    assert len(single_res.transitions) == 0

    too_many = verify_steps(["x = 1"] * (MAX_SOLUTION_STEPS + 1))
    assert too_many.overall_status == OverallVerificationStatus.INVALID_INPUT

    # Invalid step ordering rejected by MathSolution schema
    with pytest.raises(ValidationError, match="strictly sequential"):
        MathSolution(
            steps=[
                MathStep(index=2, text="2x = 6"),
                MathStep(index=1, text="2x + 4 = 10"),
            ]
        )

    # Empty step text rejected by MathStep schema
    with pytest.raises(ValidationError):
        MathStep(index=1, text="   ")


@pytest.mark.parametrize(
    "bad_steps",
    [
        ["__import__('os').system('echo hacked')", "x = 1"],
        ["eval('2 + 2') = 4", "4 = 4"],
        ["sin(x) = 1", "x = 1"],
        ["1 + " * (MAX_EXPRESSION_LENGTH // 2) + "1", "1"],
        ["x = 2 = 3", "x = 2"],
        ["1 / 0", "0"],
    ],
)
def test_security_and_malformed_step_inputs(bad_steps: list[str]) -> None:
    """Verify injection attempts, unsupported functions, long steps, and malformed syntax fail safely."""
    res = verify_steps(bad_steps)
    assert res.overall_status in (
        OverallVerificationStatus.INVALID_INPUT,
        OverallVerificationStatus.UNSUPPORTED_NOTATION,
    )
    assert "Traceback" not in res.explanation


def test_solution_verification_json_serialization_and_invariants() -> None:
    """Verify JSON round-trip and strict SolutionVerificationResult invariants."""
    sol = MathSolution(
        steps=[
            MathStep(index=1, text="2x + 4 = 10"),
            MathStep(index=2, text="2x = 6"),
            MathStep(index=3, text="x = 3"),
        ]
    )
    res = verify_solution(sol)
    raw_json = res.model_dump_json()
    parsed = json.loads(raw_json)
    assert parsed["overall_status"] == "verified"
    assert parsed["valid_transitions"] == 2
    assert SolutionVerificationResult.model_validate_json(raw_json) == res

    # Cannot mark VERIFIED when inconclusive transitions exist
    with pytest.raises(ValidationError, match="cannot be 'verified'"):
        SolutionVerificationResult(
            overall_status=OverallVerificationStatus.VERIFIED,
            inconclusive_transitions=1,
            requires_human_review=True,
            explanation="Invalid state.",
        )
