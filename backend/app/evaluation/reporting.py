"""Deterministic heuristic confidence assessment and evidence aggregation.

IMPORTANT:
Numerical confidence values produced here are transparent rule-based heuristics
derived strictly from deterministic symbolic verification outcomes. They are NOT
probabilities of correctness, AI-calibrated scores, or statistically validated
measurements, and they NEVER override mathematical verification or finalize
provisional grades.
"""

from app.evaluation.models import (
    ConfidenceLevel,
    CriterionEvaluationResult,
    CriterionStatus,
    EvaluationEvidenceSummary,
)
from app.schemas.evaluation import ConfidenceInfo

_MAX_EVIDENCE_TEXT_LEN = 256


def truncate_evidence_text(text: str | None, max_len: int = _MAX_EVIDENCE_TEXT_LEN) -> str | None:
    """Safely bound evidence text length without exposing raw exceptions."""
    if text is None:
        return None
    cleaned = text.strip()
    if not cleaned:
        return None
    if len(cleaned) <= max_len:
        return cleaned
    suffix = " ...[truncated]"
    return cleaned[: max_len - len(suffix)] + suffix


def assess_criterion_confidence(
    status: CriterionStatus,
) -> tuple[ConfidenceLevel, ConfidenceInfo]:
    """Map a deterministic criterion evaluation status to a heuristic confidence assessment."""
    if status == CriterionStatus.SATISFIED:
        return (
            ConfidenceLevel.HIGH,
            ConfidenceInfo(
                overall=0.95,
                verification=0.95,
                notes=(
                    "Heuristic score: deterministic SymPy verification confirmed this criterion. "
                    "Not a statistical probability."
                ),
            ),
        )
    if status == CriterionStatus.NOT_SATISFIED:
        return (
            ConfidenceLevel.HIGH,
            ConfidenceInfo(
                overall=0.95,
                verification=0.95,
                notes=(
                    "Heuristic score: deterministic SymPy verification established this criterion "
                    "was not satisfied. Not a statistical probability."
                ),
            ),
        )
    if status == CriterionStatus.INCONCLUSIVE:
        return (
            ConfidenceLevel.LOW,
            ConfidenceInfo(
                overall=0.3,
                verification=0.3,
                notes=(
                    "Heuristic score: symbolic verification was inconclusive; "
                    "teacher review is required."
                ),
            ),
        )
    if status == CriterionStatus.UNSUPPORTED:
        return (
            ConfidenceLevel.LOW,
            ConfidenceInfo(
                overall=0.1,
                verification=0.0,
                notes=(
                    "Heuristic score: submitted notation is unsupported; "
                    "automated verification did not complete."
                ),
            ),
        )
    return (
        ConfidenceLevel.UNAVAILABLE,
        ConfidenceInfo(
            overall=None,
            verification=None,
            notes=(
                "Heuristic confidence unavailable: criterion was not evaluated automatically "
                "(missing evidence or manual review required)."
            ),
        ),
    )


def build_evidence_summary(
    criterion_results: list[CriterionEvaluationResult],
) -> EvaluationEvidenceSummary:
    """Aggregate evidence counts, completeness, and heuristic confidence from criterion results."""
    total = len(criterion_results)
    satisfied = sum(1 for r in criterion_results if r.status == CriterionStatus.SATISFIED)
    not_satisfied = sum(1 for r in criterion_results if r.status == CriterionStatus.NOT_SATISFIED)
    inconclusive = sum(1 for r in criterion_results if r.status == CriterionStatus.INCONCLUSIVE)
    unsupported = sum(1 for r in criterion_results if r.status == CriterionStatus.UNSUPPORTED)
    not_evaluated = sum(1 for r in criterion_results if r.status == CriterionStatus.NOT_EVALUATED)
    requiring_review = sum(1 for r in criterion_results if r.requires_human_review)

    resolved = satisfied + not_satisfied
    completeness = round(resolved / total, 4) if total > 0 else 0.0

    if total == 0 or not_evaluated == total:
        level = ConfidenceLevel.UNAVAILABLE
        confidence = ConfidenceInfo(
            overall=None,
            verification=None,
            notes=(
                "Heuristic confidence unavailable: no criteria were evaluated automatically. "
                "Teacher review is required."
            ),
        )
    elif resolved == total and requiring_review == 0:
        level = ConfidenceLevel.HIGH
        confidence = ConfidenceInfo(
            overall=0.95,
            verification=0.95,
            notes=(
                "Heuristic confidence: all criteria were deterministically verified via SymPy. "
                "Not a statistical probability; score remains provisional pending teacher approval."
            ),
        )
    elif resolved > 0:
        level = ConfidenceLevel.MEDIUM
        ratio = resolved / total
        confidence = ConfidenceInfo(
            overall=round(0.95 * ratio, 4),
            verification=round(ratio, 4),
            notes=(
                f"Heuristic confidence: {resolved}/{total} criteria were deterministically verified; "
                "remaining criteria require teacher review."
            ),
        )
    else:
        level = ConfidenceLevel.LOW
        confidence = ConfidenceInfo(
            overall=0.2 if inconclusive > 0 else 0.1,
            verification=0.0,
            notes=(
                "Heuristic confidence: no criteria could be deterministically verified due to "
                "uncertainty or unsupported notation; teacher review is required."
            ),
        )

    return EvaluationEvidenceSummary(
        total_criteria=total,
        satisfied_criteria=satisfied,
        not_satisfied_criteria=not_satisfied,
        inconclusive_criteria=inconclusive,
        unsupported_criteria=unsupported,
        not_evaluated_criteria=not_evaluated,
        criteria_requiring_review=requiring_review,
        evidence_completeness=completeness,
        overall_confidence_level=level,
        confidence=confidence,
        requires_human_review=requiring_review > 0,
    )
