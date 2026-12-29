"""Structured data contracts for mathematical expression parsing."""

from dataclasses import dataclass
from enum import Enum

import sympy as sp
from pydantic import Field, model_validator

from app.schemas.common import NyayaBaseSchema


class ParseStatus(str, Enum):
    """Explicit outcome states for mathematical expression parsing."""

    SUCCESS = "success"
    EMPTY_INPUT = "empty_input"
    INVALID_SYNTAX = "invalid_syntax"
    UNSUPPORTED_NOTATION = "unsupported_notation"
    LIMIT_EXCEEDED = "limit_exceeded"


class ExpressionParseResult(NyayaBaseSchema):
    """JSON-serializable parsing result contract (never exposes raw internal exceptions)."""

    status: ParseStatus
    raw_input: str
    normalized_expression: str | None = None
    canonical_expression: str | None = None
    variables: list[str] = Field(default_factory=list)
    error_message: str | None = None

    @model_validator(mode="after")
    def _validate_status_consistency(self) -> "ExpressionParseResult":
        if self.status == ParseStatus.SUCCESS:
            if not self.normalized_expression or not self.canonical_expression:
                raise ValueError(
                    "normalized_expression and canonical_expression are required on success."
                )
            if self.error_message is not None:
                raise ValueError("error_message must be None when status is 'success'.")
        else:
            if not self.error_message:
                raise ValueError("error_message is required when parsing does not succeed.")
        return self

    @property
    def is_valid(self) -> bool:
        return self.status == ParseStatus.SUCCESS


@dataclass(frozen=True)
class ParsedExpression:
    """Internal math-engine container pairing the serializable result with its SymPy Expr."""

    result: ExpressionParseResult
    sympy_expr: sp.Expr | None = None

    @property
    def is_valid(self) -> bool:
        return self.result.is_valid and self.sympy_expr is not None

    @property
    def status(self) -> ParseStatus:
        return self.result.status

    @property
    def normalized_expression(self) -> str | None:
        return self.result.normalized_expression

    @property
    def canonical_expression(self) -> str | None:
        return self.result.canonical_expression

    @property
    def error_message(self) -> str | None:
        return self.result.error_message


class ComparisonStatus(str, Enum):
    """Explicit outcome states for deterministic mathematical equivalence checking."""

    EQUIVALENT = "equivalent"
    NOT_EQUIVALENT = "not_equivalent"
    INCONCLUSIVE = "inconclusive"
    INVALID_INPUT = "invalid_input"
    UNSUPPORTED_NOTATION = "unsupported_notation"


class ComparisonType(str, Enum):
    """Category of mathematical objects being compared."""

    EXPRESSION = "expression"
    EQUATION = "equation"
    UNKNOWN = "unknown"


class ComparisonResult(NyayaBaseSchema):
    """JSON-serializable result of comparing a student answer against an expected answer.

    Preserves the No Silent Zero principle:
    - `is_equivalent` is True only for `equivalent`, False only for `not_equivalent`,
      and None for `inconclusive`, `invalid_input`, and `unsupported_notation`.
    - `inconclusive` and `unsupported_notation` always require human review.
    """

    status: ComparisonStatus
    comparison_type: ComparisonType
    is_equivalent: bool | None = None
    student_input: str
    expected_input: str
    student_normalized: str | None = None
    expected_normalized: str | None = None
    message: str = Field(min_length=1, max_length=1000)
    requires_human_review: bool = False

    @model_validator(mode="after")
    def _validate_comparison_consistency(self) -> "ComparisonResult":
        if self.status == ComparisonStatus.EQUIVALENT:
            if self.is_equivalent is not True:
                raise ValueError("is_equivalent must be True when status is 'equivalent'.")
        elif self.status == ComparisonStatus.NOT_EQUIVALENT:
            if self.is_equivalent is not False:
                raise ValueError(
                    "is_equivalent must be False when status is 'not_equivalent'."
                )
        else:
            if self.is_equivalent is not None:
                raise ValueError(
                    f"is_equivalent must be None when status is '{self.status.value}'."
                )

        if self.status in (
            ComparisonStatus.INCONCLUSIVE,
            ComparisonStatus.UNSUPPORTED_NOTATION,
        ) and not self.requires_human_review:
            raise ValueError(
                f"requires_human_review must be True when status is '{self.status.value}'."
            )

        return self


MAX_SOLUTION_STEPS = 30


class StepVerificationStatus(str, Enum):
    """Explicit verification status for a single transition between consecutive steps."""

    VALID = "valid"
    INVALID = "invalid"
    INCONCLUSIVE = "inconclusive"
    INVALID_INPUT = "invalid_input"
    UNSUPPORTED_NOTATION = "unsupported_notation"


class OverallVerificationStatus(str, Enum):
    """Overall verification status for a multi-step mathematical solution."""

    VERIFIED = "verified"
    INVALID = "invalid"
    INCONCLUSIVE = "inconclusive"
    INVALID_INPUT = "invalid_input"
    UNSUPPORTED_NOTATION = "unsupported_notation"


class MathStep(NyayaBaseSchema):
    """A single ordered mathematical step within a student's solution."""

    index: int = Field(ge=1, le=MAX_SOLUTION_STEPS)
    text: str = Field(min_length=1, max_length=256)
    normalized: str | None = None


class MathSolution(NyayaBaseSchema):
    """Ordered collection of mathematical steps representing a student's working."""

    steps: list[MathStep] = Field(min_length=1, max_length=MAX_SOLUTION_STEPS)

    @model_validator(mode="after")
    def _validate_sequential_indices(self) -> "MathSolution":
        expected_indices = list(range(1, len(self.steps) + 1))
        actual_indices = [step.index for step in self.steps]
        if actual_indices != expected_indices:
            raise ValueError(
                f"Step indices must be strictly sequential starting at 1 "
                f"(expected {expected_indices}, got {actual_indices})."
            )
        return self


class StepTransitionResult(NyayaBaseSchema):
    """Verification result for a single consecutive transition (previous_step -> current_step)."""

    step_index: int = Field(ge=2, le=MAX_SOLUTION_STEPS)
    from_step_index: int = Field(ge=1, le=MAX_SOLUTION_STEPS - 1)
    previous_step: str
    current_step: str
    previous_normalized: str | None = None
    current_normalized: str | None = None
    status: StepVerificationStatus
    explanation: str = Field(min_length=1, max_length=1000)
    requires_human_review: bool = False

    @model_validator(mode="after")
    def _validate_transition_consistency(self) -> "StepTransitionResult":
        if self.from_step_index != self.step_index - 1:
            raise ValueError("from_step_index must equal step_index - 1.")
        if self.status in (
            StepVerificationStatus.INCONCLUSIVE,
            StepVerificationStatus.UNSUPPORTED_NOTATION,
        ) and not self.requires_human_review:
            raise ValueError(
                f"requires_human_review must be True when status is '{self.status.value}'."
            )
        return self


class SolutionVerificationResult(NyayaBaseSchema):
    """Complete step-by-step verification result for a student's mathematical solution.

    Never assigns marks. A solution with any inconclusive or unsupported transition
    cannot be marked 'verified' and always requires human review.
    """

    overall_status: OverallVerificationStatus
    steps: list[MathStep] = Field(default_factory=list)
    transitions: list[StepTransitionResult] = Field(default_factory=list)
    valid_transitions: int = Field(default=0, ge=0)
    invalid_transitions: int = Field(default=0, ge=0)
    inconclusive_transitions: int = Field(default=0, ge=0)
    first_invalid_step_index: int | None = Field(default=None, ge=2)
    requires_human_review: bool = False
    explanation: str = Field(min_length=1, max_length=1000)

    @model_validator(mode="after")
    def _validate_solution_summary(self) -> "SolutionVerificationResult":
        if self.inconclusive_transitions > 0:
            if self.overall_status == OverallVerificationStatus.VERIFIED:
                raise ValueError(
                    "overall_status cannot be 'verified' when inconclusive transitions exist."
                )
            if not self.requires_human_review:
                raise ValueError(
                    "requires_human_review must be True when inconclusive transitions exist."
                )
        if self.invalid_transitions > 0:
            if self.overall_status == OverallVerificationStatus.VERIFIED:
                raise ValueError(
                    "overall_status cannot be 'verified' when invalid transitions exist."
                )
            if self.first_invalid_step_index is None:
                raise ValueError(
                    "first_invalid_step_index must be set when invalid transitions exist."
                )
        return self
