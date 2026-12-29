"""Unit tests for deterministic mathematical expression and equation equivalence checking."""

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
    ComparisonResult,
    ComparisonStatus,
    ComparisonType,
    compare_answers,
    compare_equations,
    compare_expressions,
)


@pytest.mark.parametrize(
    ("student", "expected"),
    [
        ("5", "2 + 3"),
        ("2x", "x + x"),
        ("(x - 1)(x + 1)", "x^2 - 1"),
        ("0.5", "1/2"),
        ("x^2 + 2x + 1", "(x + 1)^2"),
        ("2 × 3", "6"),
        ("8 ÷ 2", "4"),
        ("−5 + 3", "-2"),
        ("2*sqrt(2)", "sqrt(8)"),
        ("sqrt(x^2)", "abs(x)"),
        ("3/6", "1/2"),
        ("2/x", "1/x + 1/x"),
    ],
)
def test_equivalent_expressions(student: str, expected: str) -> None:
    """Verify mathematically equivalent expressions are recognized across representations."""
    res = compare_answers(student, expected)
    assert res.status == ComparisonStatus.EQUIVALENT
    assert res.comparison_type == ComparisonType.EXPRESSION
    assert res.is_equivalent is True
    assert res.requires_human_review is False


@pytest.mark.parametrize(
    ("student", "expected"),
    [
        ("x + 3", "x + 2"),
        ("x^3", "x^2"),
        ("2x + 1", "2x + 2"),
        ("1/3", "0.33"),
        ("sqrt(x^2)", "x"),
    ],
)
def test_non_equivalent_expressions(student: str, expected: str) -> None:
    """Verify genuinely different expressions return NOT_EQUIVALENT."""
    res = compare_answers(student, expected)
    assert res.status == ComparisonStatus.NOT_EQUIVALENT
    assert res.comparison_type == ComparisonType.EXPRESSION
    assert res.is_equivalent is False
    assert res.requires_human_review is False


@pytest.mark.parametrize(
    ("student", "expected"),
    [
        ("2x = 4", "x = 2"),
        ("x = 2", "2x = 4"),
        ("(x - 1)(x + 1) = 0", "x^2 - 1 = 0"),
        ("x + 1 = 3", "x = 2"),
        ("2x + 3 = 11", "x - 4 = 0"),
        ("4x + 6y - 12 = 0", "2x + 3y = 6"),
        ("0 = 0", "x - x = 0"),
    ],
)
def test_equivalent_equations(student: str, expected: str) -> None:
    """Verify algebraically equivalent polynomial equations (including constant scaling)."""
    res = compare_answers(student, expected)
    assert res.status == ComparisonStatus.EQUIVALENT
    assert res.comparison_type == ComparisonType.EQUATION
    assert res.is_equivalent is True
    assert res.requires_human_review is False


@pytest.mark.parametrize(
    ("student", "expected"),
    [
        ("x = 1", "x^2 = 1"),
        ("x^2 = 1", "x = 1"),
        ("x = 2", "x = 3"),
        ("2x + 1 = 5", "x = 3"),
        ("x = 2", "x - x = 0"),
    ],
)
def test_non_equivalent_equations(student: str, expected: str) -> None:
    """Verify non-equivalent equations (including extraneous-root traps) are NOT equivalent."""
    res = compare_answers(student, expected)
    assert res.status == ComparisonStatus.NOT_EQUIVALENT
    assert res.comparison_type == ComparisonType.EQUATION
    assert res.is_equivalent is False
    assert res.requires_human_review is False


@pytest.mark.parametrize(
    ("student", "expected", "expected_status"),
    [
        ("", "x + 1", ComparisonStatus.INVALID_INPUT),
        ("x + 1", "   ", ComparisonStatus.INVALID_INPUT),
        ("2 +", "2", ComparisonStatus.INVALID_INPUT),
        ("x =", "x = 2", ComparisonStatus.INVALID_INPUT),
        ("= 2", "x = 2", ComparisonStatus.INVALID_INPUT),
        ("x = 2 = 3", "x = 2", ComparisonStatus.INVALID_INPUT),
        ("x == 2", "x = 2", ComparisonStatus.INVALID_INPUT),
        ("sin(x)", "x", ComparisonStatus.UNSUPPORTED_NOTATION),
        ("foo + 1", "x + 1", ComparisonStatus.UNSUPPORTED_NOTATION),
        ("x < 2", "x < 2", ComparisonStatus.UNSUPPORTED_NOTATION),
        ("x >= 2", "x = 2", ComparisonStatus.UNSUPPORTED_NOTATION),
    ],
)
def test_invalid_and_unsupported_inputs(
    student: str, expected: str, expected_status: ComparisonStatus
) -> None:
    """Verify empty, malformed, multi-'=', inequality, and unsupported inputs are rejected safely."""
    res = compare_answers(student, expected)
    assert res.status == expected_status
    assert res.is_equivalent is None
    if expected_status == ComparisonStatus.UNSUPPORTED_NOTATION:
        assert res.requires_human_review is True


@pytest.mark.parametrize(
    ("student", "expected"),
    [
        ("__import__('os').system('echo pwned')", "1"),
        ("eval('2 + 2')", "4"),
        ("1 / 0", "1"),
        ("1 + " * (MAX_EXPRESSION_LENGTH // 2) + "1", "1"),
        ("2^1000", "2^1000"),
    ],
)
def test_safety_rejections(student: str, expected: str) -> None:
    """Verify code injection, division by zero, and overly complex inputs are safely blocked."""
    res = compare_answers(student, expected)
    assert res.status in (ComparisonStatus.INVALID_INPUT, ComparisonStatus.UNSUPPORTED_NOTATION)
    assert res.is_equivalent is None


def test_inconclusive_handling_preserves_domain_and_no_silent_zero() -> None:
    """Verify domain-restricted or ambiguous comparisons return INCONCLUSIVE + human review."""
    # Removable singularity: (x^2 - 1)/(x - 1) has x != 1 restriction vs x + 1
    res_domain = compare_expressions("(x^2 - 1)/(x - 1)", "x + 1")
    assert res_domain.status == ComparisonStatus.INCONCLUSIVE
    assert res_domain.is_equivalent is None
    assert res_domain.requires_human_review is True

    # Radical domain restriction: sqrt(x)^2 requires x >= 0 over reals vs x
    res_rad = compare_expressions("sqrt(x)^2", "x")
    assert res_rad.status == ComparisonStatus.INCONCLUSIVE
    assert res_rad.is_equivalent is None
    assert res_rad.requires_human_review is True

    # Rational equation with variable denominator
    res_rat_eq = compare_equations("1/x = 2", "2x = 1")
    assert res_rat_eq.status == ComparisonStatus.INCONCLUSIVE
    assert res_rat_eq.is_equivalent is None
    assert res_rat_eq.requires_human_review is True

    # Repeated-root multiplicity difference: (x - 1)^2 = 0 vs x - 1 = 0
    res_mult = compare_equations("(x - 1)^2 = 0", "x - 1 = 0")
    assert res_mult.status == ComparisonStatus.INCONCLUSIVE
    assert res_mult.is_equivalent is None
    assert res_mult.requires_human_review is True

    # Equation vs standalone expression mismatch
    res_mismatch = compare_answers("2", "x = 2")
    assert res_mismatch.status == ComparisonStatus.INCONCLUSIVE
    assert res_mismatch.is_equivalent is None
    assert res_mismatch.requires_human_review is True


def test_comparison_result_serialization_and_invariants() -> None:
    """Verify JSON round-trip and strict ComparisonResult contract invariants."""
    res = compare_answers("2x = 4", "x = 2")
    raw_json = res.model_dump_json()
    parsed = json.loads(raw_json)
    assert parsed["status"] == "equivalent"
    assert parsed["comparison_type"] == "equation"
    assert parsed["is_equivalent"] is True
    assert parsed["requires_human_review"] is False
    assert ComparisonResult.model_validate_json(raw_json) == res

    # Inconclusive cannot claim is_equivalent=False or skip human review
    with pytest.raises(ValidationError):
        ComparisonResult(
            status=ComparisonStatus.INCONCLUSIVE,
            comparison_type=ComparisonType.EXPRESSION,
            is_equivalent=False,
            student_input="a",
            expected_input="b",
            message="Bad inconclusive state.",
            requires_human_review=True,
        )

    with pytest.raises(ValidationError):
        ComparisonResult(
            status=ComparisonStatus.INCONCLUSIVE,
            comparison_type=ComparisonType.EXPRESSION,
            is_equivalent=None,
            student_input="a",
            expected_input="b",
            message="Missing review flag.",
            requires_human_review=False,
        )
