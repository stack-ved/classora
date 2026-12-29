"""Deterministic rubric-based partial-credit evaluator with evidence and confidence reporting.

Coordinates Step 2.1–2.3 math_engine capabilities against an explicitly supplied
MarkingRubric. Enforces double-marking prevention, traceable evidence reporting,
heuristic confidence assessment, and the No Silent Zero principle.
"""

from collections.abc import Sequence

from app.evaluation.models import (
    CriterionEvaluationResult,
    CriterionEvidence,
    CriterionStatus,
    CriterionType,
    MarkingRubric,
    RubricCriterion,
    RubricEvaluationResult,
    RubricEvaluationStatus,
    VerificationMethod,
)
from app.evaluation.reporting import (
    assess_criterion_confidence,
    build_evidence_summary,
    truncate_evidence_text,
)
from app.math_engine import (
    ComparisonStatus,
    ComparisonType,
    SolutionVerificationResult,
    StepVerificationStatus,
    compare_answers,
    verify_steps,
)


def _method_from_comparison_type(cmp_type: ComparisonType) -> VerificationMethod:
    if cmp_type == ComparisonType.EQUATION:
        return VerificationMethod.EQUATION_COMPARISON
    if cmp_type == ComparisonType.EXPRESSION:
        return VerificationMethod.EXPRESSION_COMPARISON
    return VerificationMethod.NOT_EXECUTED


def _build_criterion_result(
    criterion: RubricCriterion,
    status: CriterionStatus,
    awarded_marks: float | None,
    requires_human_review: bool,
    explanation: str,
    *,
    matched_step_index: int | None = None,
    evidence_step_index: int | None = None,
    previous_step_text: str | None = None,
    student_text: str | None = None,
    normalized_student: str | None = None,
    verification_method: VerificationMethod = VerificationMethod.NOT_EXECUTED,
    verification_outcome: str = "not_evaluated",
) -> CriterionEvaluationResult:
    conf_level, conf_info = assess_criterion_confidence(status)
    evidence = CriterionEvidence(
        criterion_id=criterion.criterion_id,
        step_index=evidence_step_index if evidence_step_index is not None else matched_step_index,
        previous_step_text=truncate_evidence_text(previous_step_text),
        student_text=truncate_evidence_text(student_text),
        normalized_student=truncate_evidence_text(normalized_student),
        expected_math=truncate_evidence_text(criterion.expected_math),
        verification_method=verification_method,
        verification_outcome=verification_outcome,
        explanation=explanation,
    )
    return CriterionEvaluationResult(
        criterion_id=criterion.criterion_id,
        description=criterion.description,
        max_marks=criterion.marks,
        awarded_marks=awarded_marks,
        status=status,
        matched_step_index=matched_step_index,
        requires_human_review=requires_human_review,
        explanation=explanation,
        evidence=evidence,
        confidence_level=conf_level,
        confidence=conf_info,
    )


def _evaluate_initial_equation(
    criterion: RubricCriterion,
    raw_steps: Sequence[str],
) -> CriterionEvaluationResult:
    assert criterion.expected_math is not None
    step_text = raw_steps[0]
    cmp_res = compare_answers(step_text, criterion.expected_math)
    method = _method_from_comparison_type(cmp_res.comparison_type)

    if cmp_res.status == ComparisonStatus.EQUIVALENT:
        return _build_criterion_result(
            criterion,
            CriterionStatus.SATISFIED,
            criterion.marks,
            False,
            "Initial equation (Step 1) matches the expected equation/expression.",
            matched_step_index=1,
            student_text=step_text,
            normalized_student=cmp_res.student_normalized,
            verification_method=method,
            verification_outcome="equivalent",
        )
    if cmp_res.status == ComparisonStatus.NOT_EQUIVALENT:
        return _build_criterion_result(
            criterion,
            CriterionStatus.NOT_SATISFIED,
            0.0,
            False,
            "Initial step (Step 1) is not equivalent to the expected equation/expression.",
            evidence_step_index=1,
            student_text=step_text,
            normalized_student=cmp_res.student_normalized,
            verification_method=method,
            verification_outcome="not_equivalent",
        )
    if cmp_res.status == ComparisonStatus.UNSUPPORTED_NOTATION:
        return _build_criterion_result(
            criterion,
            CriterionStatus.UNSUPPORTED,
            None,
            True,
            "The submitted notation in Step 1 is outside the currently supported mathematical syntax.",
            evidence_step_index=1,
            student_text=step_text,
            normalized_student=cmp_res.student_normalized,
            verification_method=VerificationMethod.NOT_EXECUTED,
            verification_outcome="unsupported_notation",
        )
    return _build_criterion_result(
        criterion,
        CriterionStatus.INCONCLUSIVE,
        None,
        True,
        "Initial step (Step 1) could not be safely verified. Teacher review is required.",
        evidence_step_index=1,
        student_text=step_text,
        normalized_student=cmp_res.student_normalized,
        verification_method=method,
        verification_outcome=cmp_res.status.value,
    )


def _evaluate_intermediate_or_match(
    criterion: RubricCriterion,
    raw_steps: Sequence[str],
    step_verification: SolutionVerificationResult,
    claimed_step_indices: set[int],
) -> CriterionEvaluationResult:
    assert criterion.expected_math is not None
    require_valid_transition = criterion.criterion_type == CriterionType.INTERMEDIATE_STEP

    if require_valid_transition and len(raw_steps) < 2:
        return _build_criterion_result(
            criterion,
            CriterionStatus.NOT_EVALUATED,
            None,
            True,
            "The submission does not contain sufficient mathematical steps to evaluate this criterion.",
            verification_method=VerificationMethod.NOT_EXECUTED,
            verification_outcome="not_evaluated",
        )

    transitions_by_step = {tr.step_index: tr for tr in step_verification.transitions}
    start_idx = 2 if require_valid_transition else 1

    saw_unsupported: tuple[int, str] | None = None
    saw_inconclusive: tuple[int, str, str | None] | None = None
    saw_invalid_transition_match: tuple[int, str, str, str | None] | None = None

    for step_idx in range(start_idx, len(raw_steps) + 1):
        if step_idx in claimed_step_indices:
            continue

        step_text = raw_steps[step_idx - 1]
        cmp_res = compare_answers(step_text, criterion.expected_math)
        if cmp_res.status == ComparisonStatus.EQUIVALENT:
            if not require_valid_transition:
                claimed_step_indices.add(step_idx)
                return _build_criterion_result(
                    criterion,
                    CriterionStatus.SATISFIED,
                    criterion.marks,
                    False,
                    f"The submitted mathematical step (Step {step_idx}) matches the expected result.",
                    matched_step_index=step_idx,
                    student_text=step_text,
                    normalized_student=cmp_res.student_normalized,
                    verification_method=_method_from_comparison_type(cmp_res.comparison_type),
                    verification_outcome="equivalent",
                )

            transition = transitions_by_step.get(step_idx)
            prev_text = raw_steps[step_idx - 2]
            if transition is not None and transition.status == StepVerificationStatus.VALID:
                claimed_step_indices.add(step_idx)
                return _build_criterion_result(
                    criterion,
                    CriterionStatus.SATISFIED,
                    criterion.marks,
                    False,
                    (
                        f"Transition from Step {step_idx - 1} to Step {step_idx} was verified "
                        "and matches the expected mathematical result."
                    ),
                    matched_step_index=step_idx,
                    previous_step_text=prev_text,
                    student_text=step_text,
                    normalized_student=cmp_res.student_normalized,
                    verification_method=VerificationMethod.STEP_TRANSITION_VERIFICATION,
                    verification_outcome="valid_transition",
                )
            if transition is not None and transition.status in (
                StepVerificationStatus.INCONCLUSIVE,
                StepVerificationStatus.UNSUPPORTED_NOTATION,
            ):
                saw_inconclusive = (step_idx, step_text, cmp_res.student_normalized)
            else:
                saw_invalid_transition_match = (
                    step_idx,
                    prev_text,
                    step_text,
                    cmp_res.student_normalized,
                )
        elif cmp_res.status == ComparisonStatus.UNSUPPORTED_NOTATION and saw_unsupported is None:
            saw_unsupported = (step_idx, step_text)
        elif (
            cmp_res.status in (ComparisonStatus.INCONCLUSIVE, ComparisonStatus.INVALID_INPUT)
            and saw_inconclusive is None
        ):
            saw_inconclusive = (step_idx, step_text, cmp_res.student_normalized)

    if saw_unsupported is not None:
        idx, text = saw_unsupported
        return _build_criterion_result(
            criterion,
            CriterionStatus.UNSUPPORTED,
            None,
            True,
            "The submitted notation is outside the currently supported mathematical syntax.",
            evidence_step_index=idx,
            student_text=text,
            verification_method=VerificationMethod.NOT_EXECUTED,
            verification_outcome="unsupported_notation",
        )

    if saw_inconclusive is not None:
        idx, text, norm = saw_inconclusive
        return _build_criterion_result(
            criterion,
            CriterionStatus.INCONCLUSIVE,
            None,
            True,
            "The mathematical transformation could not be safely verified. Teacher review is required.",
            evidence_step_index=idx,
            student_text=text,
            normalized_student=norm,
            verification_method=(
                VerificationMethod.STEP_TRANSITION_VERIFICATION
                if require_valid_transition
                else VerificationMethod.EXPRESSION_COMPARISON
            ),
            verification_outcome="inconclusive",
        )

    if saw_invalid_transition_match is not None:
        idx, prev_text, text, norm = saw_invalid_transition_match
        return _build_criterion_result(
            criterion,
            CriterionStatus.NOT_SATISFIED,
            0.0,
            False,
            (
                f"Step {idx} matched the target expression, but the mathematical transition from "
                f"Step {idx - 1} was invalid."
            ),
            evidence_step_index=idx,
            previous_step_text=prev_text,
            student_text=text,
            normalized_student=norm,
            verification_method=VerificationMethod.STEP_TRANSITION_VERIFICATION,
            verification_outcome="invalid_transition",
        )

    return _build_criterion_result(
        criterion,
        CriterionStatus.NOT_SATISFIED,
        0.0,
        False,
        "The submitted mathematical steps are not equivalent to the expected result for this criterion.",
        verification_method=(
            VerificationMethod.STEP_TRANSITION_VERIFICATION
            if require_valid_transition
            else VerificationMethod.EXPRESSION_COMPARISON
        ),
        verification_outcome="not_equivalent",
    )


def _evaluate_final_answer(
    criterion: RubricCriterion,
    raw_steps: Sequence[str],
    step_verification: SolutionVerificationResult,
) -> CriterionEvaluationResult:
    assert criterion.expected_math is not None
    final_idx = len(raw_steps)
    final_text = raw_steps[-1]
    cmp_res = compare_answers(final_text, criterion.expected_math)
    method = _method_from_comparison_type(cmp_res.comparison_type)

    if cmp_res.status == ComparisonStatus.EQUIVALENT:
        if step_verification.invalid_transitions > 0:
            return _build_criterion_result(
                criterion,
                CriterionStatus.INCONCLUSIVE,
                None,
                True,
                (
                    f"Final answer (Step {final_idx}) matches expected result, but an earlier "
                    f"invalid transformation was detected at Step "
                    f"{step_verification.first_invalid_step_index}. Teacher review is required."
                ),
                matched_step_index=final_idx,
                student_text=final_text,
                normalized_student=cmp_res.student_normalized,
                verification_method=method,
                verification_outcome="inconclusive_prior_invalid_step",
            )
        if any(tr.status != StepVerificationStatus.VALID for tr in step_verification.transitions):
            return _build_criterion_result(
                criterion,
                CriterionStatus.INCONCLUSIVE,
                None,
                True,
                (
                    f"Final answer (Step {final_idx}) matches expected result, but an earlier "
                    "transition could not be verified (inconclusive, malformed, or unsupported). "
                    "Teacher review is required."
                ),
                matched_step_index=final_idx,
                student_text=final_text,
                normalized_student=cmp_res.student_normalized,
                verification_method=method,
                verification_outcome="inconclusive_prior_transition",
            )
        return _build_criterion_result(
            criterion,
            CriterionStatus.SATISFIED,
            criterion.marks,
            False,
            f"The submitted final answer (Step {final_idx}) matches the expected result.",
            matched_step_index=final_idx,
            student_text=final_text,
            normalized_student=cmp_res.student_normalized,
            verification_method=method,
            verification_outcome="equivalent",
        )

    if cmp_res.status == ComparisonStatus.NOT_EQUIVALENT:
        return _build_criterion_result(
            criterion,
            CriterionStatus.NOT_SATISFIED,
            0.0,
            False,
            f"The submitted final answer (Step {final_idx}) is not equivalent to the expected result.",
            evidence_step_index=final_idx,
            student_text=final_text,
            normalized_student=cmp_res.student_normalized,
            verification_method=method,
            verification_outcome="not_equivalent",
        )

    if cmp_res.status == ComparisonStatus.UNSUPPORTED_NOTATION:
        return _build_criterion_result(
            criterion,
            CriterionStatus.UNSUPPORTED,
            None,
            True,
            "The submitted notation in the final answer is outside the currently supported mathematical syntax.",
            evidence_step_index=final_idx,
            student_text=final_text,
            normalized_student=cmp_res.student_normalized,
            verification_method=VerificationMethod.NOT_EXECUTED,
            verification_outcome="unsupported_notation",
        )

    return _build_criterion_result(
        criterion,
        CriterionStatus.INCONCLUSIVE,
        None,
        True,
        "The final answer could not be safely verified. Teacher review is required.",
        evidence_step_index=final_idx,
        student_text=final_text,
        normalized_student=cmp_res.student_normalized,
        verification_method=method,
        verification_outcome=cmp_res.status.value,
    )


def evaluate_solution_against_rubric(
    raw_steps: Sequence[str],
    rubric: MarkingRubric,
    *,
    step_verification: SolutionVerificationResult | None = None,
) -> RubricEvaluationResult:
    """Evaluate a student's step sequence deterministically against an approved MarkingRubric."""
    # Missing evidence: never fabricate evidence or silently award zero marks
    if not raw_steps or all(not isinstance(s, str) or not s.strip() for s in raw_steps):
        criterion_results = [
            _build_criterion_result(
                c,
                CriterionStatus.NOT_EVALUATED,
                None,
                True,
                "The submission does not contain sufficient mathematical steps to evaluate this criterion.",
                verification_method=VerificationMethod.NOT_EXECUTED,
                verification_outcome="not_evaluated",
            )
            for c in rubric.criteria
        ]
        summary = build_evidence_summary(criterion_results)
        return RubricEvaluationResult(
            question_id=rubric.question_id,
            rubric_version_id=rubric.rubric_version_id,
            max_marks=rubric.max_marks,
            status=RubricEvaluationStatus.NEEDS_REVIEW,
            awarded_marks=None,
            confirmed_earned_marks=0.0,
            criterion_results=criterion_results,
            pending_review_criteria=[c.criterion_id for c in rubric.criteria],
            requires_human_review=True,
            explanation=(
                "Submitted solution has insufficient visible working for automated evaluation; "
                "held for teacher review (No Silent Zero)."
            ),
            evidence_summary=summary,
            confidence_level=summary.overall_confidence_level,
            confidence=summary.confidence,
        )

    if step_verification is None:
        step_verification = verify_steps(raw_steps)
    claimed_step_indices: set[int] = set()
    criterion_results: list[CriterionEvaluationResult] = []

    for criterion in rubric.criteria:
        if criterion.requires_teacher_review or criterion.criterion_type == CriterionType.MANUAL_REVIEW:
            criterion_results.append(
                _build_criterion_result(
                    criterion,
                    CriterionStatus.NOT_EVALUATED,
                    None,
                    True,
                    "Criterion explicitly requires teacher review.",
                    verification_method=VerificationMethod.MANUAL_REVIEW,
                    verification_outcome="manual_review_required",
                )
            )
            continue

        if criterion.criterion_type == CriterionType.INITIAL_EQUATION:
            result = _evaluate_initial_equation(criterion, raw_steps)
        elif criterion.criterion_type == CriterionType.FINAL_ANSWER:
            result = _evaluate_final_answer(criterion, raw_steps, step_verification)
        else:
            result = _evaluate_intermediate_or_match(
                criterion, raw_steps, step_verification, claimed_step_indices
            )
        criterion_results.append(result)

    confirmed_earned = round(
        sum(
            res.awarded_marks
            for res in criterion_results
            if res.status == CriterionStatus.SATISFIED and res.awarded_marks is not None
        ),
        6,
    )
    pending_ids = [res.criterion_id for res in criterion_results if res.requires_human_review]
    all_unsupported = all(res.status == CriterionStatus.UNSUPPORTED for res in criterion_results)
    summary = build_evidence_summary(criterion_results)

    if all_unsupported:
        return RubricEvaluationResult(
            question_id=rubric.question_id,
            rubric_version_id=rubric.rubric_version_id,
            max_marks=rubric.max_marks,
            status=RubricEvaluationStatus.UNSUPPORTED,
            awarded_marks=None,
            confirmed_earned_marks=0.0,
            criterion_results=criterion_results,
            pending_review_criteria=pending_ids,
            requires_human_review=True,
            explanation=(
                "Submission uses mathematical notation outside supported scope; "
                "requires teacher review."
            ),
            evidence_summary=summary,
            confidence_level=summary.overall_confidence_level,
            confidence=summary.confidence,
        )

    if pending_ids:
        return RubricEvaluationResult(
            question_id=rubric.question_id,
            rubric_version_id=rubric.rubric_version_id,
            max_marks=rubric.max_marks,
            status=RubricEvaluationStatus.NEEDS_REVIEW,
            awarded_marks=None,
            confirmed_earned_marks=confirmed_earned,
            criterion_results=criterion_results,
            pending_review_criteria=pending_ids,
            requires_human_review=True,
            explanation=(
                f"Confirmed {confirmed_earned}/{rubric.max_marks} marks; "
                f"{len(pending_ids)} criterion/criteria require teacher review before final scoring."
            ),
            evidence_summary=summary,
            confidence_level=summary.overall_confidence_level,
            confidence=summary.confidence,
        )

    return RubricEvaluationResult(
        question_id=rubric.question_id,
        rubric_version_id=rubric.rubric_version_id,
        max_marks=rubric.max_marks,
        status=RubricEvaluationStatus.EVALUATED,
        awarded_marks=confirmed_earned,
        confirmed_earned_marks=confirmed_earned,
        criterion_results=criterion_results,
        pending_review_criteria=[],
        requires_human_review=False,
        explanation=(
            f"All {len(criterion_results)} rubric criteria evaluated deterministically: "
            f"{confirmed_earned}/{rubric.max_marks} provisional marks."
        ),
        evidence_summary=summary,
        confidence_level=summary.overall_confidence_level,
        confidence=summary.confidence,
    )
