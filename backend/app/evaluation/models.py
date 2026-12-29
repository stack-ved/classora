"""Pydantic data contracts for marking rubrics and rubric-based partial-credit evaluation.

Enforces rubric consistency, prevents accidental double marking, and upholds
the No Silent Zero principle at the data-contract level.
"""

from enum import Enum

from pydantic import Field, model_validator

from app.math_engine import ParseStatus, SolutionVerificationResult, parse_expression
from app.schemas.common import IdentifierStr, MarksValue, MaxMarksValue, NyayaBaseSchema
from app.schemas.evaluation import ConfidenceInfo

MAX_RUBRIC_CRITERIA = 20
_MARKS_TOLERANCE = 1e-9


def _validate_and_normalize_expected_math(raw: str) -> str:
    """Validate an expected mathematical expression or equation using Step 2.1's safe parser."""
    if "=" in raw:
        if raw.count("=") != 1:
            raise ValueError(
                "expected_math equation must contain exactly one '=' separator."
            )
        lhs_raw, rhs_raw = raw.split("=", maxsplit=1)
        if not lhs_raw.strip() or not rhs_raw.strip():
            raise ValueError(
                "expected_math equation must have non-empty left and right sides."
            )
        lhs = parse_expression(lhs_raw)
        if not lhs.is_valid:
            raise ValueError(f"Invalid expected_math left-hand side: {lhs.error_message}")
        rhs = parse_expression(rhs_raw)
        if not rhs.is_valid:
            raise ValueError(f"Invalid expected_math right-hand side: {rhs.error_message}")
        return f"{lhs.normalized_expression} = {rhs.normalized_expression}"

    parsed = parse_expression(raw)
    if parsed.status != ParseStatus.SUCCESS or not parsed.normalized_expression:
        raise ValueError(f"Invalid expected_math: {parsed.error_message}")
    return parsed.normalized_expression


class CriterionType(str, Enum):
    """Supported deterministic and manual rubric criterion categories."""

    INITIAL_EQUATION = "initial_equation"
    INTERMEDIATE_STEP = "intermediate_step"
    FINAL_ANSWER = "final_answer"
    EXPRESSION_MATCH = "expression_match"
    MANUAL_REVIEW = "manual_review"


class CriterionStatus(str, Enum):
    """Explicit evaluation status for a single rubric criterion."""

    SATISFIED = "satisfied"
    NOT_SATISFIED = "not_satisfied"
    INCONCLUSIVE = "inconclusive"
    UNSUPPORTED = "unsupported"
    NOT_EVALUATED = "not_evaluated"


class RubricEvaluationStatus(str, Enum):
    """Overall status for a rubric-based evaluation result."""

    EVALUATED = "evaluated"
    NEEDS_REVIEW = "needs_review"
    INVALID_RUBRIC = "invalid_rubric"
    UNSUPPORTED = "unsupported"


class ConfidenceLevel(str, Enum):
    """Deterministic heuristic confidence categories (never a statistical probability)."""

    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    UNAVAILABLE = "unavailable"


class VerificationMethod(str, Enum):
    """Actual verification operation executed for a rubric criterion."""

    EQUATION_COMPARISON = "equation_comparison"
    EXPRESSION_COMPARISON = "expression_comparison"
    STEP_TRANSITION_VERIFICATION = "step_transition_verification"
    MANUAL_REVIEW = "manual_review"
    NOT_EXECUTED = "not_executed"


class CriterionEvidence(NyayaBaseSchema):
    """Traceable evidence explaining how a single rubric criterion was evaluated."""

    criterion_id: IdentifierStr
    step_index: int | None = Field(default=None, ge=1)
    previous_step_text: str | None = Field(default=None, max_length=300)
    student_text: str | None = Field(default=None, max_length=300)
    normalized_student: str | None = Field(default=None, max_length=300)
    expected_math: str | None = Field(default=None, max_length=300)
    verification_method: VerificationMethod
    verification_outcome: str = Field(min_length=1, max_length=100)
    explanation: str = Field(min_length=1, max_length=1000)


class EvaluationEvidenceSummary(NyayaBaseSchema):
    """Aggregated evidence and heuristic confidence summary derived from criterion results."""

    total_criteria: int = Field(ge=0)
    satisfied_criteria: int = Field(ge=0)
    not_satisfied_criteria: int = Field(ge=0)
    inconclusive_criteria: int = Field(ge=0)
    unsupported_criteria: int = Field(ge=0)
    not_evaluated_criteria: int = Field(ge=0)
    criteria_requiring_review: int = Field(ge=0)
    evidence_completeness: float = Field(ge=0.0, le=1.0, allow_inf_nan=False)
    overall_confidence_level: ConfidenceLevel
    confidence: ConfidenceInfo
    requires_human_review: bool

    @model_validator(mode="after")
    def _validate_summary_counts(self) -> "EvaluationEvidenceSummary":
        summed = (
            self.satisfied_criteria
            + self.not_satisfied_criteria
            + self.inconclusive_criteria
            + self.unsupported_criteria
            + self.not_evaluated_criteria
        )
        if summed != self.total_criteria:
            raise ValueError(
                f"Criterion status counts ({summed}) must equal total_criteria ({self.total_criteria})."
            )
        if self.criteria_requiring_review > 0 and not self.requires_human_review:
            raise ValueError(
                "requires_human_review must be True when criteria_requiring_review > 0."
            )
        return self


class RubricCriterion(NyayaBaseSchema):
    """A single atomic marking criterion within a question rubric."""

    criterion_id: IdentifierStr
    description: str = Field(min_length=1, max_length=500)
    marks: MaxMarksValue
    criterion_type: CriterionType = CriterionType.INTERMEDIATE_STEP
    expected_math: str | None = Field(default=None, min_length=1, max_length=256)
    requires_teacher_review: bool = False

    @model_validator(mode="after")
    def _validate_criterion(self) -> "RubricCriterion":
        if self.criterion_type == CriterionType.MANUAL_REVIEW:
            object.__setattr__(self, "requires_teacher_review", True)
        elif not self.requires_teacher_review and self.expected_math is None:
            raise ValueError(
                "expected_math is required for automated criteria unless requires_teacher_review=True."
            )

        if self.expected_math is not None:
            _validate_and_normalize_expected_math(self.expected_math)

        return self


class MarkingRubric(NyayaBaseSchema):
    """Validated marking rubric governing deterministic partial-credit evaluation."""

    question_id: IdentifierStr
    rubric_version_id: IdentifierStr = "rubric_v1"
    max_marks: MaxMarksValue
    criteria: list[RubricCriterion] = Field(min_length=1, max_length=MAX_RUBRIC_CRITERIA)

    @model_validator(mode="after")
    def _validate_rubric_integrity(self) -> "MarkingRubric":
        seen_ids: set[str] = set()
        seen_targets: set[tuple[CriterionType, str]] = set()
        total_marks = 0.0

        for criterion in self.criteria:
            if criterion.criterion_id in seen_ids:
                raise ValueError(
                    f"Duplicate criterion_id '{criterion.criterion_id}' in rubric."
                )
            seen_ids.add(criterion.criterion_id)

            if criterion.marks > self.max_marks + _MARKS_TOLERANCE:
                raise ValueError(
                    f"Criterion '{criterion.criterion_id}' marks ({criterion.marks}) "
                    f"exceed rubric max_marks ({self.max_marks})."
                )
            total_marks += criterion.marks

            # Prevent accidental duplicate/overlapping automated criteria
            if (
                criterion.criterion_type != CriterionType.MANUAL_REVIEW
                and criterion.expected_math is not None
            ):
                norm_target = _validate_and_normalize_expected_math(criterion.expected_math)
                target_key = (criterion.criterion_type, norm_target)
                if target_key in seen_targets:
                    raise ValueError(
                        f"Overlapping rubric criteria detected for {criterion.criterion_type.value} "
                        f"with expected_math '{norm_target}' (double-marking prevention)."
                    )
                seen_targets.add(target_key)

        if abs(total_marks - self.max_marks) > _MARKS_TOLERANCE:
            raise ValueError(
                f"Total criterion marks ({total_marks}) must equal rubric max_marks ({self.max_marks})."
            )

        return self


class CriterionEvaluationResult(NyayaBaseSchema):
    """Structured evaluation outcome for a single rubric criterion."""

    criterion_id: IdentifierStr
    description: str
    max_marks: MaxMarksValue
    awarded_marks: MarksValue | None = None
    status: CriterionStatus
    matched_step_index: int | None = Field(default=None, ge=1)
    requires_human_review: bool = False
    explanation: str = Field(min_length=1, max_length=1000)
    evidence: CriterionEvidence | None = None
    confidence_level: ConfidenceLevel = ConfidenceLevel.UNAVAILABLE
    confidence: ConfidenceInfo | None = None

    @model_validator(mode="after")
    def _validate_criterion_result_integrity(self) -> "CriterionEvaluationResult":
        if self.status == CriterionStatus.SATISFIED:
            if self.awarded_marks is None or abs(self.awarded_marks - self.max_marks) > _MARKS_TOLERANCE:
                raise ValueError(
                    "awarded_marks must equal max_marks when criterion status is 'satisfied'."
                )
        elif self.status == CriterionStatus.NOT_SATISFIED:
            if self.awarded_marks is None or abs(self.awarded_marks) > _MARKS_TOLERANCE:
                raise ValueError(
                    "awarded_marks must be 0.0 when criterion status is 'not_satisfied'."
                )
        else:
            # No Silent Zero: inconclusive, unsupported, and not_evaluated must leave marks null
            if self.awarded_marks is not None:
                raise ValueError(
                    f"awarded_marks must be None when criterion status is '{self.status.value}' "
                    "(No Silent Zero principle)."
                )
            if not self.requires_human_review:
                raise ValueError(
                    f"requires_human_review must be True when criterion status is '{self.status.value}'."
                )
        return self


class RubricEvaluationResult(NyayaBaseSchema):
    """Complete provisional rubric-based evaluation result for a student solution.

    Enforces No Silent Zero:
    - `awarded_marks` is populated ONLY when `status == 'evaluated'` (all criteria resolved).
    - Whenever any criterion is pending human review, `awarded_marks` remains `None`,
      `confirmed_earned_marks` reports verified partial credit so far, and
      `requires_human_review` is `True`.
    """

    question_id: IdentifierStr
    rubric_version_id: IdentifierStr
    max_marks: MaxMarksValue
    status: RubricEvaluationStatus
    awarded_marks: MarksValue | None = None
    confirmed_earned_marks: MarksValue = 0.0
    is_provisional: bool = True
    criterion_results: list[CriterionEvaluationResult] = Field(default_factory=list)
    pending_review_criteria: list[IdentifierStr] = Field(default_factory=list)
    requires_human_review: bool = False
    explanation: str = Field(min_length=1, max_length=1000)
    evidence_summary: EvaluationEvidenceSummary | None = None
    confidence_level: ConfidenceLevel = ConfidenceLevel.UNAVAILABLE
    confidence: ConfidenceInfo | None = None

    @model_validator(mode="after")
    def _validate_overall_integrity(self) -> "RubricEvaluationResult":
        if self.confirmed_earned_marks > self.max_marks + _MARKS_TOLERANCE:
            raise ValueError("confirmed_earned_marks cannot exceed max_marks.")
        if self.awarded_marks is not None and self.awarded_marks > self.max_marks + _MARKS_TOLERANCE:
            raise ValueError("awarded_marks cannot exceed max_marks.")

        if self.status == RubricEvaluationStatus.EVALUATED:
            if self.awarded_marks is None:
                raise ValueError("awarded_marks is required when status is 'evaluated'.")
            if self.pending_review_criteria or self.requires_human_review:
                raise ValueError(
                    "status cannot be 'evaluated' while criteria require human review."
                )
        else:
            if self.awarded_marks is not None:
                raise ValueError(
                    f"awarded_marks must be None when status is '{self.status.value}' "
                    "(No Silent Zero principle)."
                )
            if (
                self.status in (RubricEvaluationStatus.NEEDS_REVIEW, RubricEvaluationStatus.UNSUPPORTED)
                and not self.requires_human_review
            ):
                raise ValueError(
                    f"requires_human_review must be True when status is '{self.status.value}'."
                )

        return self


class PipelineStatus(str, Enum):
    """Unified high-level outcome states for the mathematical evaluation pipeline."""

    EVALUATED = "evaluated"
    NEEDS_REVIEW = "needs_review"
    UNSUPPORTED_NOTATION = "unsupported_notation"
    INVALID_INPUT = "invalid_input"


class SubmissionEvaluationPipelineResult(NyayaBaseSchema):
    """Unified, traceable result of running the end-to-end mathematical evaluation pipeline.

    Composes existing SolutionVerificationResult, RubricEvaluationResult,
    CriterionEvidence, EvaluationEvidenceSummary, and ConfidenceInfo without
    duplicating contracts. Enforces No Silent Zero and keeps all grades provisional.
    """

    submission_id: IdentifierStr | None = None
    question_id: IdentifierStr | None = None
    rubric_version_id: IdentifierStr | None = None
    status: PipelineStatus
    awarded_marks: MarksValue | None = None
    confirmed_earned_marks: MarksValue = 0.0
    max_marks: MaxMarksValue | None = None
    is_provisional: bool = True
    requires_human_review: bool = False
    confidence_level: ConfidenceLevel = ConfidenceLevel.UNAVAILABLE
    confidence: ConfidenceInfo | None = None
    step_verification: SolutionVerificationResult | None = None
    evaluation: RubricEvaluationResult | None = None
    explanation: str = Field(min_length=1, max_length=1000)

    @model_validator(mode="after")
    def _validate_pipeline_integrity(self) -> "SubmissionEvaluationPipelineResult":
        if self.status == PipelineStatus.EVALUATED:
            if self.awarded_marks is None:
                raise ValueError("awarded_marks is required when pipeline status is 'evaluated'.")
            if self.requires_human_review:
                raise ValueError(
                    "requires_human_review must be False when pipeline status is 'evaluated'."
                )
            if self.evaluation is None:
                raise ValueError("evaluation is required when pipeline status is 'evaluated'.")
        else:
            if self.awarded_marks is not None:
                raise ValueError(
                    f"awarded_marks must be None when pipeline status is '{self.status.value}' "
                    "(No Silent Zero principle)."
                )
            if not self.requires_human_review:
                raise ValueError(
                    f"requires_human_review must be True when pipeline status is '{self.status.value}'."
                )
        return self
