"""Deterministic step-by-step verification for multi-step mathematical solutions.

Reuses Step 2.1's safe parser and Step 2.2's equivalence comparator without
duplicating parsing logic or weakening security/domain restrictions.
Does not assign marks or compute partial credit.
"""

from collections.abc import Sequence

from app.math_engine.comparator import compare_answers
from app.math_engine.models import (
    MAX_SOLUTION_STEPS,
    ComparisonStatus,
    MathSolution,
    MathStep,
    OverallVerificationStatus,
    ParseStatus,
    SolutionVerificationResult,
    StepTransitionResult,
    StepVerificationStatus,
)
from app.math_engine.parser import MAX_EXPRESSION_LENGTH, parse_expression


def _normalize_step_if_valid(raw_text: str) -> tuple[str | None, ParseStatus | None]:
    """Return normalized text for a step if it parses cleanly as an expression or equation."""
    if "=" in raw_text:
        if raw_text.count("=") != 1:
            return None, ParseStatus.INVALID_SYNTAX
        lhs_raw, rhs_raw = raw_text.split("=", maxsplit=1)
        if not lhs_raw.strip() or not rhs_raw.strip():
            return None, ParseStatus.INVALID_SYNTAX
        lhs = parse_expression(lhs_raw)
        if not lhs.is_valid:
            return None, lhs.status
        rhs = parse_expression(rhs_raw)
        if not rhs.is_valid:
            return None, rhs.status
        return f"{lhs.normalized_expression} = {rhs.normalized_expression}", ParseStatus.SUCCESS

    parsed = parse_expression(raw_text)
    if parsed.is_valid:
        return parsed.normalized_expression, ParseStatus.SUCCESS
    return None, parsed.status


def verify_step_transition(
    previous_step: str,
    current_step: str,
    *,
    from_step_index: int = 1,
    step_index: int = 2,
) -> StepTransitionResult:
    """Verify a single transition from previous_step to current_step."""
    cmp_res = compare_answers(current_step, previous_step)

    if cmp_res.status == ComparisonStatus.EQUIVALENT:
        return StepTransitionResult(
            step_index=step_index,
            from_step_index=from_step_index,
            previous_step=previous_step,
            current_step=current_step,
            previous_normalized=cmp_res.expected_normalized,
            current_normalized=cmp_res.student_normalized,
            status=StepVerificationStatus.VALID,
            explanation=f"Step {from_step_index} to Step {step_index} is a valid mathematical transformation.",
            requires_human_review=False,
        )

    if cmp_res.status == ComparisonStatus.NOT_EQUIVALENT:
        return StepTransitionResult(
            step_index=step_index,
            from_step_index=from_step_index,
            previous_step=previous_step,
            current_step=current_step,
            previous_normalized=cmp_res.expected_normalized,
            current_normalized=cmp_res.student_normalized,
            status=StepVerificationStatus.INVALID,
            explanation=(
                f"Invalid transformation from Step {from_step_index} to Step {step_index}: "
                f"{cmp_res.message}"
            ),
            requires_human_review=False,
        )

    if cmp_res.status == ComparisonStatus.INCONCLUSIVE:
        return StepTransitionResult(
            step_index=step_index,
            from_step_index=from_step_index,
            previous_step=previous_step,
            current_step=current_step,
            previous_normalized=cmp_res.expected_normalized,
            current_normalized=cmp_res.student_normalized,
            status=StepVerificationStatus.INCONCLUSIVE,
            explanation=(
                f"Step {from_step_index} to Step {step_index} could not be verified conclusively: "
                f"{cmp_res.message}"
            ),
            requires_human_review=True,
        )

    if cmp_res.status == ComparisonStatus.UNSUPPORTED_NOTATION:
        return StepTransitionResult(
            step_index=step_index,
            from_step_index=from_step_index,
            previous_step=previous_step,
            current_step=current_step,
            previous_normalized=cmp_res.expected_normalized,
            current_normalized=cmp_res.student_normalized,
            status=StepVerificationStatus.UNSUPPORTED_NOTATION,
            explanation=(
                f"Step {from_step_index} to Step {step_index} uses unsupported notation: "
                f"{cmp_res.message}"
            ),
            requires_human_review=True,
        )

    return StepTransitionResult(
        step_index=step_index,
        from_step_index=from_step_index,
        previous_step=previous_step,
        current_step=current_step,
        previous_normalized=cmp_res.expected_normalized,
        current_normalized=cmp_res.student_normalized,
        status=StepVerificationStatus.INVALID_INPUT,
        explanation=(
            f"Step {from_step_index} to Step {step_index} contains invalid input: "
            f"{cmp_res.message}"
        ),
        requires_human_review=False,
    )


def verify_solution(solution: MathSolution) -> SolutionVerificationResult:
    """Verify all consecutive step transitions in a structured MathSolution."""
    enriched_steps: list[MathStep] = []
    first_step_parse_status: ParseStatus | None = None

    for step in solution.steps:
        normalized, parse_status = _normalize_step_if_valid(step.text)
        if step.index == 1:
            first_step_parse_status = parse_status
        enriched_steps.append(
            MathStep(index=step.index, text=step.text, normalized=normalized)
        )

    # Single-step solution: no transitions exist to verify
    if len(enriched_steps) == 1:
        if first_step_parse_status == ParseStatus.UNSUPPORTED_NOTATION:
            return SolutionVerificationResult(
                overall_status=OverallVerificationStatus.UNSUPPORTED_NOTATION,
                steps=enriched_steps,
                requires_human_review=True,
                explanation="Single-step solution contains unsupported mathematical notation; requires teacher review.",
            )
        if first_step_parse_status != ParseStatus.SUCCESS:
            return SolutionVerificationResult(
                overall_status=OverallVerificationStatus.INVALID_INPUT,
                steps=enriched_steps,
                requires_human_review=False,
                explanation="Single-step solution could not be parsed as valid mathematics.",
            )
        return SolutionVerificationResult(
            overall_status=OverallVerificationStatus.INCONCLUSIVE,
            steps=enriched_steps,
            requires_human_review=True,
            explanation=(
                "Single-step solution has no consecutive transitions to verify; "
                "requires teacher review or direct final-answer comparison."
            ),
        )

    transitions: list[StepTransitionResult] = []
    valid_count = 0
    invalid_count = 0
    inconclusive_count = 0
    invalid_input_count = 0
    unsupported_count = 0
    first_invalid_idx: int | None = None

    for i in range(1, len(enriched_steps)):
        prev_step = enriched_steps[i - 1]
        curr_step = enriched_steps[i]
        tr = verify_step_transition(
            prev_step.text,
            curr_step.text,
            from_step_index=prev_step.index,
            step_index=curr_step.index,
        )
        transitions.append(tr)

        if tr.status == StepVerificationStatus.VALID:
            valid_count += 1
        elif tr.status == StepVerificationStatus.INVALID:
            invalid_count += 1
            if first_invalid_idx is None:
                first_invalid_idx = tr.step_index
        elif tr.status == StepVerificationStatus.INCONCLUSIVE:
            inconclusive_count += 1
        elif tr.status == StepVerificationStatus.UNSUPPORTED_NOTATION:
            unsupported_count += 1
        else:
            invalid_input_count += 1

    needs_review = inconclusive_count > 0 or unsupported_count > 0

    if invalid_count > 0:
        overall_status = OverallVerificationStatus.INVALID
        explanation = (
            f"Detected {invalid_count} invalid transition(s); first invalid transition occurs at "
            f"Step {first_invalid_idx}."
        )
    elif invalid_input_count > 0:
        overall_status = OverallVerificationStatus.INVALID_INPUT
        explanation = (
            f"{invalid_input_count} transition(s) could not be parsed due to invalid mathematical syntax."
        )
    elif unsupported_count > 0:
        overall_status = OverallVerificationStatus.UNSUPPORTED_NOTATION
        explanation = (
            f"{unsupported_count} transition(s) contain unsupported notation; requires teacher review."
        )
    elif inconclusive_count > 0:
        overall_status = OverallVerificationStatus.INCONCLUSIVE
        explanation = (
            f"{inconclusive_count} transition(s) could not be conclusively verified; requires teacher review."
        )
    else:
        overall_status = OverallVerificationStatus.VERIFIED
        explanation = f"All {valid_count} step transition(s) are mathematically valid."

    return SolutionVerificationResult(
        overall_status=overall_status,
        steps=enriched_steps,
        transitions=transitions,
        valid_transitions=valid_count,
        invalid_transitions=invalid_count,
        inconclusive_transitions=inconclusive_count,
        first_invalid_step_index=first_invalid_idx,
        requires_human_review=needs_review,
        explanation=explanation,
    )


def verify_steps(raw_steps: Sequence[str]) -> SolutionVerificationResult:
    """Validate and verify a raw sequence of step strings safely without raising raw exceptions."""
    if not raw_steps:
        return SolutionVerificationResult(
            overall_status=OverallVerificationStatus.INVALID_INPUT,
            requires_human_review=False,
            explanation="Solution must contain at least one mathematical step.",
        )

    if len(raw_steps) > MAX_SOLUTION_STEPS:
        return SolutionVerificationResult(
            overall_status=OverallVerificationStatus.INVALID_INPUT,
            requires_human_review=False,
            explanation=f"Solution exceeds maximum limit of {MAX_SOLUTION_STEPS} steps.",
        )

    steps: list[MathStep] = []
    for idx, raw in enumerate(raw_steps, start=1):
        if not isinstance(raw, str) or not raw.strip():
            return SolutionVerificationResult(
                overall_status=OverallVerificationStatus.INVALID_INPUT,
                requires_human_review=False,
                explanation=f"Step {idx} is empty or not a valid string.",
            )
        if len(raw) > MAX_EXPRESSION_LENGTH:
            return SolutionVerificationResult(
                overall_status=OverallVerificationStatus.INVALID_INPUT,
                requires_human_review=False,
                explanation=(
                    f"Step {idx} exceeds maximum length of {MAX_EXPRESSION_LENGTH} characters."
                ),
            )
        steps.append(MathStep(index=idx, text=raw))

    return verify_solution(MathSolution(steps=steps))
