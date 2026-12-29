"""Unified mathematical evaluation pipeline coordinating parsing, step verification,
rubric partial-credit evaluation, evidence reporting, and confidence assessment.

This module is a pure orchestration layer. It reuses existing math_engine and
evaluation components without duplicating mathematical logic or re-running
step verification.
"""

from collections.abc import Sequence

from pydantic import ValidationError

from app.evaluation.models import (
    ConfidenceLevel,
    MarkingRubric,
    PipelineStatus,
    RubricEvaluationStatus,
    SubmissionEvaluationPipelineResult,
)
from app.evaluation.rubric_evaluator import evaluate_solution_against_rubric
from app.math_engine import (
    MathSolution,
    verify_solution,
    verify_steps,
)
from app.schemas.evaluation import ConfidenceInfo


def _invalid_pipeline_result(
    message: str,
    *,
    submission_id: str | None = None,
    rubric: MarkingRubric | None = None,
) -> SubmissionEvaluationPipelineResult:
    safe_sub_id = submission_id if isinstance(submission_id, str) and submission_id.strip() else None
    try:
        return SubmissionEvaluationPipelineResult(
            submission_id=safe_sub_id,
            question_id=rubric.question_id if rubric is not None else None,
            rubric_version_id=rubric.rubric_version_id if rubric is not None else None,
            status=PipelineStatus.INVALID_INPUT,
            awarded_marks=None,
            confirmed_earned_marks=0.0,
            max_marks=rubric.max_marks if rubric is not None else None,
            is_provisional=True,
            requires_human_review=True,
            confidence_level=ConfidenceLevel.UNAVAILABLE,
            confidence=ConfidenceInfo(
                overall=None,
                verification=None,
                notes="Heuristic confidence unavailable: input validation failed.",
            ),
            explanation=message,
        )
    except ValidationError:
        return SubmissionEvaluationPipelineResult(
            submission_id=None,
            question_id=rubric.question_id if rubric is not None else None,
            rubric_version_id=rubric.rubric_version_id if rubric is not None else None,
            status=PipelineStatus.INVALID_INPUT,
            awarded_marks=None,
            confirmed_earned_marks=0.0,
            max_marks=rubric.max_marks if rubric is not None else None,
            is_provisional=True,
            requires_human_review=True,
            confidence_level=ConfidenceLevel.UNAVAILABLE,
            confidence=ConfidenceInfo(
                overall=None,
                verification=None,
                notes="Heuristic confidence unavailable: input validation failed.",
            ),
            explanation=message,
        )


def _map_rubric_status(status: RubricEvaluationStatus) -> PipelineStatus:
    if status == RubricEvaluationStatus.EVALUATED:
        return PipelineStatus.EVALUATED
    if status == RubricEvaluationStatus.UNSUPPORTED:
        return PipelineStatus.UNSUPPORTED_NOTATION
    if status == RubricEvaluationStatus.INVALID_RUBRIC:
        return PipelineStatus.INVALID_INPUT
    return PipelineStatus.NEEDS_REVIEW


def evaluate_submission(
    submission: MathSolution | Sequence[str],
    rubric: MarkingRubric,
    *,
    submission_id: str | None = None,
) -> SubmissionEvaluationPipelineResult:
    """Run the unified mathematical evaluation pipeline for a student submission and rubric.

    Flow:
    1. Validate rubric and submission input structure safely (no raw exceptions leaked).
    2. Run step-by-step verification once via `verify_solution` or `verify_steps`.
    3. Pass the single `step_verification` result into `evaluate_solution_against_rubric`
       to compute rubric-based partial credit, criterion evidence, and heuristic confidence.
    4. Return a unified, JSON-serializable `SubmissionEvaluationPipelineResult`.
    """
    if not isinstance(rubric, MarkingRubric):
        return _invalid_pipeline_result(
            "A valid MarkingRubric instance is required for evaluation.",
            submission_id=submission_id,
        )

    if isinstance(submission, (str, bytes)) or not isinstance(
        submission, (MathSolution, Sequence)
    ):
        return _invalid_pipeline_result(
            "Submission must be a MathSolution or a sequence of mathematical step strings.",
            submission_id=submission_id,
            rubric=rubric,
        )

    if isinstance(submission, MathSolution):
        raw_steps = [step.text for step in submission.steps]
        step_verification = verify_solution(submission)
    else:
        if any(not isinstance(item, str) for item in submission):
            return _invalid_pipeline_result(
                "All submission steps must be strings.",
                submission_id=submission_id,
                rubric=rubric,
            )
        raw_steps = list(submission)
        step_verification = verify_steps(raw_steps)

    evaluation = evaluate_solution_against_rubric(
        raw_steps,
        rubric,
        step_verification=step_verification,
    )
    pipeline_status = _map_rubric_status(evaluation.status)

    try:
        return SubmissionEvaluationPipelineResult(
            submission_id=submission_id,
            question_id=rubric.question_id,
            rubric_version_id=rubric.rubric_version_id,
            status=pipeline_status,
            awarded_marks=evaluation.awarded_marks,
            confirmed_earned_marks=evaluation.confirmed_earned_marks,
            max_marks=rubric.max_marks,
            is_provisional=evaluation.is_provisional,
            requires_human_review=evaluation.requires_human_review,
            confidence_level=evaluation.confidence_level,
            confidence=evaluation.confidence,
            step_verification=step_verification,
            evaluation=evaluation,
            explanation=evaluation.explanation,
        )
    except ValidationError:
        return _invalid_pipeline_result(
            "Invalid submission identifier format provided to evaluation pipeline.",
            submission_id=None,
            rubric=rubric,
        )
