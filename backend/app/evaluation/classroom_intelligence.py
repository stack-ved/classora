"""Classora Phase 5 — Classroom Intelligence & Teacher Decision-Support Engine.

Translates evidence-based educational principles (OECD 2025, EEF 2021, AERO, UNESCO 2023,
OECD Digital Education Outlook 2026, How People Learn II) into deterministic backend
decision rules layered cleanly on top of the frozen Phase 2 SymPy verification engine.

Non-negotiable invariants:
- AI assists; the teacher decides. Never finalizes or publishes marks.
- Deterministic SymPy verification is the source of mathematical truth.
- OCR uncertainty is NEVER treated as a student mathematical error.
- Never invents marking rubrics or partial-credit schemes.
- Never asserts a confirmed persistent misconception from a single ambiguous answer.
- Never outputs generic platitudes ("Good job", "Try harder", "Study more").
"""

from __future__ import annotations

from enum import Enum
import re
from typing import Literal

from pydantic import Field

from app.evaluation.models import (
    CriterionStatus,
    CriterionType,
    MarkingRubric,
    PipelineStatus,
    SubmissionEvaluationPipelineResult,
)
from app.evaluation.prompts import PROMPT_REGISTRY_VERSION
from app.math_engine.comparator import compare_answers
from app.math_engine.models import ComparisonStatus, MathSolution, StepVerificationStatus
from app.schemas.common import MarksValue, MaxMarksValue, NyayaBaseSchema


class EvaluationDecisionState(str, Enum):
    """Explicit reliability & teacher-escalation states."""

    READY_FOR_REVIEW = "READY_FOR_REVIEW"
    NEEDS_OCR_REVIEW = "NEEDS_OCR_REVIEW"
    NEEDS_QUESTION_CLARIFICATION = "NEEDS_QUESTION_CLARIFICATION"
    NEEDS_RUBRIC_CLARIFICATION = "NEEDS_RUBRIC_CLARIFICATION"
    NEEDS_REASONING_REVIEW = "NEEDS_REASONING_REVIEW"
    NEEDS_MANUAL_EVALUATION = "NEEDS_MANUAL_EVALUATION"
    TEACHER_APPROVED = "TEACHER_APPROVED"
    TEACHER_REJECTED = "TEACHER_REJECTED"
    PUBLISHED = "PUBLISHED"


class FairMarkingClassification(str, Enum):
    """Nine pedagogical categories distinguishing reasoning, method, slips, and uncertainty."""

    CORRECT_ANSWER_AND_REASONING = "correct_answer_and_reasoning"
    CORRECT_ANSWER_INSUFFICIENT_REASONING = "correct_answer_insufficient_reasoning"
    INCORRECT_ANSWER_CORRECT_INTERMEDIATE_WORK = "incorrect_answer_correct_intermediate_work"
    INCORRECT_ANSWER_CONCEPTUAL_MISCONCEPTION = "incorrect_answer_conceptual_misunderstanding"
    INCORRECT_ANSWER_ARITHMETIC_ERROR = "incorrect_answer_arithmetic_error"
    ALTERNATIVE_VALID_METHOD = "alternative_valid_method"
    INCOMPLETE_ATTEMPT = "incomplete_attempt"
    UNREADABLE_RESPONSE = "unreadable_response"
    AMBIGUOUS_QUESTION_OR_RUBRIC = "ambiguous_question_or_rubric"


class SuspectedMisconception(NyayaBaseSchema):
    """Evidence-cited suspected learning gap with actionable teaching intervention."""

    misconception_code: str = Field(min_length=1, max_length=64)
    label: str = Field(min_length=1, max_length=160)
    evidence_status: Literal["suspected", "confirmed_step_error"] = "suspected"
    cited_evidence: list[str] = Field(default_factory=list)
    explanation: str = Field(min_length=1, max_length=600)
    teaching_intervention: str = Field(min_length=1, max_length=500)
    follow_up_activity: str = Field(min_length=1, max_length=500)


class PedagogicalFeedbackPlan(NyayaBaseSchema):
    """Constructive, evidence-based feedback designed to move student learning forward."""

    what_understood_correctly: list[str] = Field(default_factory=list)
    what_needs_improvement: list[str] = Field(default_factory=list)
    where_error_occurred: str | None = Field(default=None, max_length=400)
    why_error_occurred: str | None = Field(default=None, max_length=500)
    how_to_correct: str | None = Field(default=None, max_length=500)
    next_learning_activity: str = Field(min_length=1, max_length=500)


class ClassroomIntelligenceReport(NyayaBaseSchema):
    """Complete, inspectable teacher decision-support report for a student submission."""

    question_id: str | None = None
    max_marks: MaxMarksValue | None = None
    suggested_marks: MarksValue | None = None
    decision_state: EvaluationDecisionState
    marking_classification: FairMarkingClassification
    student_evidence: list[str] = Field(default_factory=list)
    correct_elements: list[str] = Field(default_factory=list)
    incorrect_elements: list[str] = Field(default_factory=list)
    missing_elements: list[str] = Field(default_factory=list)
    reasoning_assessment: str = Field(min_length=1, max_length=1000)
    follow_through_valid: bool = False
    alternative_method_detected: bool = False
    rubric_criteria_satisfied: list[str] = Field(default_factory=list)
    rubric_criteria_not_satisfied: list[str] = Field(default_factory=list)
    marks_explanation: str = Field(min_length=1, max_length=800)
    suspected_misconceptions: list[SuspectedMisconception] = Field(default_factory=list)
    pedagogical_feedback: PedagogicalFeedbackPlan
    uncertainty_reasons: list[str] = Field(default_factory=list)
    requires_teacher_review: bool = True
    is_provisional: Literal[True] = True
    prompt_version: str = PROMPT_REGISTRY_VERSION


_UNREADABLE_MARKER_RE = re.compile(
    r"(?:\?{2,}|\[illegible\]|\[unclear\]|\[unreadable\]|###)",
    re.IGNORECASE,
)

# Pattern: a(bx + c) = d  followed by  (a*b)x + c = d  (classic distributive-property omission)
_PAREN_DIST_RE = re.compile(
    r"^\s*(-?\d+)\s*\*?\s*\(\s*(-?\d*)([a-zA-Z])\s*([+\-])\s*(\d+)\s*\)\s*=\s*(-?\d+(?:\.\d+)?)\s*$"
)
_EXPANDED_LINEAR_RE = re.compile(
    r"^\s*(-?\d*)([a-zA-Z])\s*([+\-])\s*(\d+)\s*=\s*(-?\d+(?:\.\d+)?)\s*$"
)

# Pattern: ax + b = c -> ax = c + b (transposition sign error)
_SIMPLE_LIN_RE = re.compile(
    r"^\s*(-?\d*)([a-zA-Z])\s*([+\-])\s*(\d+)\s*=\s*(-?\d+)\s*$"
)
_ISOLATED_TERM_RE = re.compile(
    r"^\s*(-?\d*)([a-zA-Z])\s*=\s*(-?\d+)\s*$"
)

_AMBIGUOUS_QUESTION_RE = re.compile(
    r"\b(?:ambiguous|unclear\s+question|refer\s+to\s+missing\s+diagram|see\s+figure\s+above)\b",
    re.IGNORECASE,
)


def _parse_coeff(raw: str) -> int:
    if raw in ("", "+"):
        return 1
    if raw == "-":
        return -1
    return int(raw)


def _diagnose_invalid_transition(
    prev_step: str,
    curr_step: str,
    step_index: int,
) -> tuple[SuspectedMisconception, str]:
    """Classify an invalid algebraic transition into a specific evidence-backed misconception."""
    cite = [f"Step {step_index - 1}: {prev_step}", f"Step {step_index}: {curr_step}"]

    # 1. Distributive property omission: e.g. 2(x + 3) = 14 -> 2x + 3 = 14
    m_prev = _PAREN_DIST_RE.match(prev_step.replace(" ", ""))
    m_curr = _EXPANDED_LINEAR_RE.match(curr_step.replace(" ", ""))
    if m_prev and m_curr:
        outer = int(m_prev.group(1))
        var_p = m_prev.group(3)
        sign_p = m_prev.group(4)
        const_p = int(m_prev.group(5))
        rhs_p = m_prev.group(6)

        coeff_c = _parse_coeff(m_curr.group(1))
        var_c = m_curr.group(2)
        sign_c = m_curr.group(3)
        const_c = int(m_curr.group(4))
        rhs_c = m_curr.group(5)
        inner_coeff = _parse_coeff(m_prev.group(2))

        if (
            var_p == var_c
            and rhs_p == rhs_c
            and coeff_c == outer * inner_coeff
            and const_c == const_p
            and outer != 1
        ):
            expected_const = abs(outer * const_p)
            return (
                SuspectedMisconception(
                    misconception_code="distributive_property_omission",
                    label="Incomplete Application of the Distributive Property",
                    evidence_status="confirmed_step_error",
                    cited_evidence=cite,
                    explanation=(
                        f"The outside factor ({outer}) was multiplied by the variable term "
                        f"but not distributed to the constant term ({sign_p} {const_p}), "
                        f"producing '{curr_step}' instead of multiplying both terms inside parentheses."
                    ),
                    teaching_intervention=(
                        "Use an area-model or arrow-annotation exercise showing that a(b + c) = ab + ac "
                        "applies to every term inside the brackets, then have the student check by substitution."
                    ),
                    follow_up_activity=(
                        f"Practice expanding and solving 3 similar bracketed equations, starting with "
                        f"{outer}({var_p} {sign_p} {const_p}) = {rhs_p} (confirming {outer} × {const_p} = {expected_const})."
                    ),
                ),
                "conceptual",
            )

    # 2. Sign / transposition error: e.g. 2x + 4 = 10 -> 2x = 14
    m_lin = _SIMPLE_LIN_RE.match(prev_step.replace(" ", ""))
    m_iso = _ISOLATED_TERM_RE.match(curr_step.replace(" ", ""))
    if m_lin and m_iso:
        c_p = _parse_coeff(m_lin.group(1))
        v_p = m_lin.group(2)
        s_p = m_lin.group(3)
        b_p = int(m_lin.group(4))
        rhs_p_int = int(m_lin.group(5))

        c_c = _parse_coeff(m_iso.group(1))
        v_c = m_iso.group(2)
        rhs_c_int = int(m_iso.group(3))

        if c_p == c_c and v_p == v_c:
            wrong_rhs = rhs_p_int + b_p if s_p == "+" else rhs_p_int - b_p
            if rhs_c_int == wrong_rhs:
                inverse_op = "subtracting" if s_p == "+" else "adding"
                return (
                    SuspectedMisconception(
                        misconception_code="transposition_sign_error",
                        label="Sign / Inverse-Operation Error During Transposition",
                        evidence_status="confirmed_step_error",
                        cited_evidence=cite,
                        explanation=(
                            f"When isolating {c_p if c_p != 1 else ''}{v_p}, the constant {s_p} {b_p} "
                            f"was applied with the same sign instead of {inverse_op} {b_p} on both sides."
                        ),
                        teaching_intervention=(
                            "Reinforce the balance-scale principle: perform the exact inverse operation "
                            "explicitly on both sides of the equation before simplifying."
                        ),
                        follow_up_activity=(
                            "Complete 4 two-step linear equations writing the inverse operation on both sides explicitly."
                        ),
                    ),
                    "conceptual",
                )

    # 3. Division / arithmetic slip on final isolation: e.g. 2x = 8 -> x = 5
    m_iso_prev = _ISOLATED_TERM_RE.match(prev_step.replace(" ", ""))
    m_iso_curr = _ISOLATED_TERM_RE.match(curr_step.replace(" ", ""))
    if m_iso_prev and m_iso_curr and m_iso_prev.group(2) == m_iso_curr.group(2):
        if _parse_coeff(m_iso_curr.group(1)) == 1 and _parse_coeff(m_iso_prev.group(1)) != 1:
            return (
                SuspectedMisconception(
                    misconception_code="arithmetic_division_slip",
                    label="Arithmetic Slip When Dividing by the Coefficient",
                    evidence_status="suspected",
                    cited_evidence=cite,
                    explanation=(
                        f"The student correctly isolated the variable term in '{prev_step}', "
                        f"but made an arithmetic calculation slip when dividing to reach '{curr_step}'."
                    ),
                    teaching_intervention=(
                        "Encourage a quick mental substitution check (plug the final value back into the "
                        "original equation) to catch arithmetic slips independently."
                    ),
                    follow_up_activity=(
                        "Re-verify the final division step and check the answer by substituting back into the equation."
                    ),
                ),
                "arithmetic",
            )

    # 4. General algebraic manipulation error (conservative, suspected)
    return (
        SuspectedMisconception(
            misconception_code="algebraic_equivalence_error",
            label="Suspected Algebraic Manipulation Error",
            evidence_status="suspected",
            cited_evidence=cite,
            explanation=(
                f"Transition from '{prev_step}' to '{curr_step}' does not preserve mathematical "
                "equivalence under symbolic verification."
            ),
            teaching_intervention=(
                "Ask the student to verbalize the operation applied between these two lines so the "
                "teacher can determine whether this is a procedural slip or a deeper conceptual gap."
            ),
            follow_up_activity=(
                "Re-work the transition step-by-step and verify equivalence by testing a sample value for the variable."
            ),
        ),
        "conceptual",
    )


def analyze_classroom_intelligence(
    *,
    question_prompt: str | None = None,
    rubric: MarkingRubric | None = None,
    solution: MathSolution | None = None,
    pipeline_result: SubmissionEvaluationPipelineResult | None = None,
    ocr_status: str = "completed",
    ocr_warnings: list[str] | None = None,
    document_warnings: list[str] | None = None,
    extracted_text: str = "",
) -> ClassroomIntelligenceReport:
    """Build an evidence-grounded, teacher-reviewable ClassroomIntelligenceReport."""
    ocr_warn_list = list(ocr_warnings or [])
    doc_warn_list = list(document_warnings or [])
    student_steps = [s.text for s in solution.steps] if solution else []
    q_id = (
        pipeline_result.question_id
        if pipeline_result and pipeline_result.question_id
        else (rubric.question_id if rubric else None)
    )
    max_marks = (
        pipeline_result.max_marks
        if pipeline_result and pipeline_result.max_marks is not None
        else (rubric.max_marks if rubric else None)
    )

    # ------------------------------------------------------------------
    # Gate 1: OCR / Handwriting Uncertainty (NEVER treat as math error!)
    # ------------------------------------------------------------------
    has_unreadable_text = bool(_UNREADABLE_MARKER_RE.search(extracted_text)) or any(
        _UNREADABLE_MARKER_RE.search(s) for s in student_steps
    )
    ocr_unreliable = ocr_status in ("failed", "empty", "partial", "unavailable") or has_unreadable_text
    if ocr_unreliable and (not student_steps or has_unreadable_text or ocr_status in ("failed", "empty", "partial")):
        reasons = list(ocr_warn_list) + list(doc_warn_list)
        if has_unreadable_text:
            reasons.append("Unreadable or uncertain mathematical symbols detected in extracted text.")
        if ocr_status in ("failed", "empty", "partial", "unavailable"):
            reasons.append(f"OCR status is '{ocr_status}'; manual transcription review is required.")
        return ClassroomIntelligenceReport(
            question_id=q_id,
            max_marks=max_marks,
            suggested_marks=None,
            decision_state=EvaluationDecisionState.NEEDS_OCR_REVIEW,
            marking_classification=FairMarkingClassification.UNREADABLE_RESPONSE,
            student_evidence=student_steps or ([extracted_text[:300]] if extracted_text else []),
            correct_elements=[],
            incorrect_elements=[],
            missing_elements=["Verified transcription of handwritten mathematical steps."],
            reasoning_assessment=(
                "Automated mathematical evaluation was withheld because the uploaded image/OCR "
                "contains unreadable or uncertain content. OCR uncertainty is never treated as a student error."
            ),
            marks_explanation=(
                "No suggested marks assigned (No Silent Zero). Teacher must inspect the original "
                "document and confirm or correct transcription before awarding marks."
            ),
            suspected_misconceptions=[],
            pedagogical_feedback=PedagogicalFeedbackPlan(
                what_understood_correctly=[],
                what_needs_improvement=[
                    "Ensure mathematical steps and symbols are written clearly with strong contrast for review."
                ],
                where_error_occurred=None,
                why_error_occurred="Handwriting or scan quality prevented reliable automated transcription.",
                how_to_correct="Teacher will review your original uploaded sheet directly before finalizing feedback.",
                next_learning_activity="Await teacher review of the original submitted document.",
            ),
            uncertainty_reasons=reasons or ["OCR transcription requires teacher verification."],
            requires_teacher_review=True,
        )

    # ------------------------------------------------------------------
    # Gate 2: Ambiguous Question
    # ------------------------------------------------------------------
    if question_prompt is not None and (
        not question_prompt.strip() or _AMBIGUOUS_QUESTION_RE.search(question_prompt)
    ):
        return ClassroomIntelligenceReport(
            question_id=q_id,
            max_marks=max_marks,
            suggested_marks=None,
            decision_state=EvaluationDecisionState.NEEDS_QUESTION_CLARIFICATION,
            marking_classification=FairMarkingClassification.AMBIGUOUS_QUESTION_OR_RUBRIC,
            student_evidence=student_steps,
            missing_elements=["Unambiguous question specification or referenced diagram."],
            reasoning_assessment=(
                "The assessment question appears ambiguous or references unavailable visual context. "
                "Classora will not guess an intended interpretation."
            ),
            marks_explanation="No suggested marks assigned until the teacher clarifies the question prompt.",
            pedagogical_feedback=PedagogicalFeedbackPlan(
                what_understood_correctly=[],
                what_needs_improvement=["Question intent requires teacher clarification before scoring."],
                next_learning_activity="Teacher will clarify question expectations before publishing feedback.",
            ),
            uncertainty_reasons=["Question prompt is ambiguous or references missing diagram/context."],
            requires_teacher_review=True,
        )

    # ------------------------------------------------------------------
    # Gate 3: Missing or Invalid Rubric (NEVER invent marking schemes!)
    # ------------------------------------------------------------------
    if pipeline_result is None or pipeline_result.evaluation is None:
        return ClassroomIntelligenceReport(
            question_id=q_id,
            max_marks=max_marks,
            suggested_marks=None,
            decision_state=EvaluationDecisionState.NEEDS_RUBRIC_CLARIFICATION,
            marking_classification=FairMarkingClassification.AMBIGUOUS_QUESTION_OR_RUBRIC,
            student_evidence=student_steps,
            missing_elements=["Teacher-defined marking rubric for partial-credit allocation."],
            reasoning_assessment=(
                "No validated marking rubric is attached to this question. Classora preserves the "
                "student's extracted steps for inspection but will never invent a marking scheme."
            ),
            marks_explanation=(
                "No suggested marks generated because no rubric is configured. Teacher must establish "
                "marking criteria or grade directly in the Teacher Review panel."
            ),
            pedagogical_feedback=PedagogicalFeedbackPlan(
                what_understood_correctly=[],
                what_needs_improvement=["Awaiting teacher rubric confirmation and review."],
                next_learning_activity="Teacher will review your working against classroom criteria.",
            ),
            uncertainty_reasons=["No explicit marking rubric attached to this question."],
            requires_teacher_review=True,
        )

    # ------------------------------------------------------------------
    # Deep Symbolic Step & Rubric Analysis
    # ------------------------------------------------------------------
    sv = pipeline_result.step_verification
    reval = pipeline_result.evaluation

    valid_transitions = [t for t in (sv.transitions if sv else []) if t.status == StepVerificationStatus.VALID]
    invalid_transitions = [t for t in (sv.transitions if sv else []) if t.status == StepVerificationStatus.INVALID]
    uncertain_transitions = [
        t
        for t in (sv.transitions if sv else [])
        if t.status in (StepVerificationStatus.INCONCLUSIVE, StepVerificationStatus.UNSUPPORTED_NOTATION)
    ]

    # Check Follow-Through Consistency (Error Carried Forward)
    follow_through_valid = False
    if invalid_transitions and sv is not None:
        first_bad_idx = invalid_transitions[0].step_index
        downstream = [t for t in sv.transitions if t.step_index > first_bad_idx]
        if downstream and all(t.status == StepVerificationStatus.VALID for t in downstream):
            follow_through_valid = True

    satisfied_ids = [c.criterion_id for c in reval.criterion_results if c.status == CriterionStatus.SATISFIED]
    not_satisfied_ids = [c.criterion_id for c in reval.criterion_results if c.status == CriterionStatus.NOT_SATISFIED]
    pending_ids = [
        c.criterion_id
        for c in reval.criterion_results
        if c.status not in (CriterionStatus.SATISFIED, CriterionStatus.NOT_SATISFIED)
    ]

    # Inspect final-answer vs intermediate-step criteria
    crit_type_by_id = (
        {c.criterion_id: c.criterion_type for c in rubric.criteria} if rubric is not None else {}
    )
    final_criteria = [
        c for c in reval.criterion_results if crit_type_by_id.get(c.criterion_id) == CriterionType.FINAL_ANSWER
    ]
    step_criteria = [
        c for c in reval.criterion_results if crit_type_by_id.get(c.criterion_id) == CriterionType.INTERMEDIATE_STEP
    ]
    # Fallback heuristic when called from workbench without the full MarkingRubric object
    if not final_criteria and reval.criterion_results:
        final_criteria = [reval.criterion_results[-1]]
        step_criteria = list(reval.criterion_results[:-1])

    final_correct = bool(final_criteria) and all(c.status == CriterionStatus.SATISFIED for c in final_criteria)
    final_wrong = bool(final_criteria) and any(c.status == CriterionStatus.NOT_SATISFIED for c in final_criteria)
    all_steps_valid = len(invalid_transitions) == 0 and len(uncertain_transitions) == 0
    intermediate_missed_only = (
        bool(step_criteria)
        and any(c.status == CriterionStatus.NOT_SATISFIED for c in step_criteria)
    )

    # Detect incomplete attempt where student stopped at an algebraically equivalent
    # unisolated equation (e.g., stopped at '2x = 6' when expected final answer is 'x = 3').
    def _isolated_var(expr: str | None) -> str | None:
        s = (expr or "").strip()
        if "=" not in s:
            return None
        lhs, rhs = [p.strip() for p in s.split("=", 1)]
        if re.fullmatch(r"[a-zA-Z]", lhs) and not re.search(rf"\b{lhs}\b", rhs):
            return lhs
        if re.fullmatch(r"[a-zA-Z]", rhs) and not re.search(rf"\b{rhs}\b", lhs):
            return rhs
        return None

    unisolated_final_detail: str | None = None
    unisolated_final_marks_deduction = 0.0
    if final_correct and student_steps:
        last_line = student_steps[-1]
        for fc in final_criteria:
            exp_math = fc.evidence.expected_math if fc.evidence else None
            exp_var = _isolated_var(exp_math)
            if exp_var is not None and _isolated_var(last_line) != exp_var:
                unisolated_final_detail = (
                    f"Stopped at '{last_line}' without isolating '{exp_var}' "
                    f"(expected simplified final form '{exp_math}')."
                )
                unisolated_final_marks_deduction += fc.max_marks
                break

    # Check if student satisfied an intermediate step via a genuinely different algebraic form
    # (e.g., dividing by 2 -> 'x + 3 = 7' instead of expanding -> '2x + 6 = 14')
    def _compact_math(s: str | None) -> str:
        return re.sub(r"[\s*]+", "", (s or "").lower())

    different_valid_intermediate_form = False
    for sc in step_criteria:
        if sc.status == CriterionStatus.SATISFIED and sc.evidence:
            stu_c = _compact_math(sc.evidence.student_text)
            exp_c = _compact_math(sc.evidence.expected_math)
            if stu_c and exp_c and stu_c != exp_c:
                # Only treat as distinct method when coefficients/structure differ (not mere whitespace)
                different_valid_intermediate_form = True
                break

    # Alternative Valid Method Detection:
    alternative_method_detected = (
        final_correct
        and unisolated_final_detail is None
        and all_steps_valid
        and len(valid_transitions) >= 1
        and (intermediate_missed_only or different_valid_intermediate_form)
    )

    correct_elements: list[str] = []
    incorrect_elements: list[str] = []
    missing_elements: list[str] = []
    uncertainty_reasons: list[str] = list(ocr_warn_list) + list(doc_warn_list)
    misconceptions: list[SuspectedMisconception] = []
    error_kind: str = "conceptual"

    for t in valid_transitions:
        correct_elements.append(f"Valid transition (Step {t.step_index}): {t.previous_step} → {t.current_step}")

    if follow_through_valid:
        correct_elements.append(
            "Valid follow-through reasoning: subsequent algebraic steps follow correctly from the earlier line."
        )

    for t in invalid_transitions:
        incorrect_elements.append(
            f"Invalid transition (Step {t.step_index}): {t.previous_step} → {t.current_step}"
        )
        # Only diagnose misconceptions when OCR is clear (no OCR uncertainty)
        if not ocr_warn_list:
            misc, kind = _diagnose_invalid_transition(t.previous_step, t.current_step, t.step_index)
            misconceptions.append(misc)
            error_kind = kind

    for t in uncertain_transitions:
        uncertainty_reasons.append(
            f"Step {t.step_index} ({t.previous_step} → {t.current_step}) is {t.status.value}: {t.explanation}"
        )

    for cr in reval.criterion_results:
        if cr.status == CriterionStatus.NOT_SATISFIED and not alternative_method_detected:
            missing_elements.append(f"Rubric criterion '{cr.criterion_id}' ({cr.description}) not satisfied.")
        elif cr.status not in (CriterionStatus.SATISFIED, CriterionStatus.NOT_SATISFIED):
            uncertainty_reasons.append(
                f"Criterion '{cr.criterion_id}' requires teacher review ({cr.status.value})."
            )

    # Detect when final answer matches expected math despite an invalid intermediate transition
    # (Phase 2 rubric_evaluator intentionally flags such criteria as REQUIRES_REVIEW).
    final_matches_despite_invalid_steps = False
    if invalid_transitions and not final_correct and final_criteria and student_steps:
        last_line = student_steps[-1]
        for fc in final_criteria:
            exp_math = fc.evidence.expected_math if fc.evidence else None
            if exp_math and compare_answers(last_line, exp_math).status == ComparisonStatus.EQUIVALENT:
                final_matches_despite_invalid_steps = True
                break

    # Determine FairMarkingClassification + DecisionState + Suggested Marks
    suggested_marks: MarksValue | None = pipeline_result.awarded_marks
    if suggested_marks is None and reval.confirmed_earned_marks > 0 and not pending_ids:
        suggested_marks = reval.confirmed_earned_marks

    if pipeline_result.status == PipelineStatus.UNSUPPORTED_NOTATION:
        marking_cls = FairMarkingClassification.UNREADABLE_RESPONSE
        decision_state = EvaluationDecisionState.NEEDS_MANUAL_EVALUATION
        suggested_marks = None
        reasoning_assessment = (
            "Student response contains mathematical notation outside the deterministic symbolic "
            "verifier's allowlist. Escalated for manual teacher evaluation."
        )
    elif final_matches_despite_invalid_steps:
        marking_cls = FairMarkingClassification.CORRECT_ANSWER_INSUFFICIENT_REASONING
        decision_state = EvaluationDecisionState.NEEDS_REASONING_REVIEW
        reasoning_assessment = (
            "The final answer matches the expected value, but an intermediate algebraic transition "
            "is invalid. Marks are held pending teacher review rather than awarded automatically."
        )
        uncertainty_reasons.append(
            "Final answer matches expected value despite an invalid intermediate transition; "
            "teacher must decide whether answer-only partial credit applies."
        )
    elif uncertain_transitions or pending_ids:
        decision_state = EvaluationDecisionState.NEEDS_REASONING_REVIEW
        marking_cls = (
            FairMarkingClassification.INCORRECT_ANSWER_CORRECT_INTERMEDIATE_WORK
            if satisfied_ids
            else FairMarkingClassification.AMBIGUOUS_QUESTION_OR_RUBRIC
        )
        reasoning_assessment = (
            "One or more mathematical transitions or rubric criteria could not be resolved "
            "deterministically (e.g., domain-sensitive transformation or manual-review criterion). "
            "Teacher judgment is required."
        )
    elif alternative_method_detected:
        marking_cls = FairMarkingClassification.ALTERNATIVE_VALID_METHOD
        decision_state = EvaluationDecisionState.NEEDS_REASONING_REVIEW
        # Recommend full rubric marks provisionally for teacher confirmation rather than penalizing!
        suggested_marks = max_marks
        correct_elements.append(
            "Valid alternative mathematical method verified end-to-end by symbolic equivalence."
        )
        reasoning_assessment = (
            "Student used a mathematically valid alternative approach whose intermediate form differs "
            "from the rubric's literal textbook step, yet every transition is symbolically equivalent "
            "and reaches the correct final answer. Flagged for teacher confirmation without penalty."
        )
        uncertainty_reasons.append(
            "Alternative valid method detected (differs from literal textbook intermediate step); "
            "teacher should confirm full credit."
        )
    elif unisolated_final_detail is not None and all_steps_valid:
        marking_cls = FairMarkingClassification.INCOMPLETE_ATTEMPT
        decision_state = EvaluationDecisionState.READY_FOR_REVIEW
        missing_elements.append(unisolated_final_detail)
        if suggested_marks is not None:
            suggested_marks = round(max(0.0, suggested_marks - unisolated_final_marks_deduction), 4)
        reasoning_assessment = (
            "Student completed valid intermediate steps but stopped before isolating the final "
            f"variable ({unisolated_final_detail}). Partial credit is suggested for the valid "
            "intermediate work completed."
        )
    elif final_correct and all_steps_valid and not missing_elements:
        marking_cls = FairMarkingClassification.CORRECT_ANSWER_AND_REASONING
        decision_state = (
            EvaluationDecisionState.NEEDS_OCR_REVIEW
            if ocr_warn_list
            else EvaluationDecisionState.READY_FOR_REVIEW
        )
        reasoning_assessment = (
            "Every algebraic transition is deterministically verified and the final answer is "
            "mathematically equivalent to the expected solution."
        )
    elif final_correct and (invalid_transitions or len(student_steps) <= 1 or missing_elements):
        marking_cls = FairMarkingClassification.CORRECT_ANSWER_INSUFFICIENT_REASONING
        decision_state = EvaluationDecisionState.NEEDS_REASONING_REVIEW
        reasoning_assessment = (
            "The final answer matches the expected value, but intermediate reasoning is either "
            "missing or contains an invalid algebraic transition. Full reasoning marks are not "
            "automatically awarded; teacher review is required."
        )
        uncertainty_reasons.append(
            "Final answer is correct while intermediate reasoning is invalid or incomplete."
        )
    elif final_wrong and all_steps_valid and len(student_steps) >= 1 and not invalid_transitions:
        marking_cls = FairMarkingClassification.INCOMPLETE_ATTEMPT
        decision_state = EvaluationDecisionState.READY_FOR_REVIEW
        missing_elements.append("Final solution step isolating the target answer is missing.")
        reasoning_assessment = (
            "The student's recorded intermediate steps are mathematically valid, but the solution "
            "stops before reaching the final answer. Partial credit applies only to satisfied rubric criteria."
        )
    elif invalid_transitions:
        if follow_through_valid and satisfied_ids:
            marking_cls = FairMarkingClassification.INCORRECT_ANSWER_CORRECT_INTERMEDIATE_WORK
        elif error_kind == "arithmetic":
            marking_cls = FairMarkingClassification.INCORRECT_ANSWER_ARITHMETIC_ERROR
        else:
            marking_cls = FairMarkingClassification.INCORRECT_ANSWER_CONCEPTUAL_MISCONCEPTION
        decision_state = (
            EvaluationDecisionState.NEEDS_OCR_REVIEW
            if ocr_warn_list
            else EvaluationDecisionState.READY_FOR_REVIEW
        )
        ft_note = (
            " Notably, all subsequent steps after the error follow validly (error carried forward), "
            "demonstrating solid downstream equation-solving skill."
            if follow_through_valid
            else ""
        )
        reasoning_assessment = (
            f"Symbolic verification identified an invalid transition at Step {invalid_transitions[0].step_index} "
            f"('{invalid_transitions[0].previous_step}' → '{invalid_transitions[0].current_step}').{ft_note}"
        )
    else:
        marking_cls = FairMarkingClassification.INCOMPLETE_ATTEMPT
        decision_state = EvaluationDecisionState.NEEDS_REASONING_REVIEW
        reasoning_assessment = (
            "Submission could not be conclusively categorized as complete; teacher inspection recommended."
        )

    # Build Specific, Actionable Pedagogical Feedback (ZERO generic platitudes!)
    first_misc = misconceptions[0] if misconceptions else None
    what_understood = correct_elements[:4] if correct_elements else [
        "Attempted the problem and recorded initial mathematical expressions."
    ]
    if alternative_method_detected:
        what_needs = [
            "No mathematical errors found; your alternative method is valid and clearly structured."
        ]
        next_act = "Try solving a multi-step equation with fractions using the same efficient balancing strategy."
    elif marking_cls == FairMarkingClassification.CORRECT_ANSWER_AND_REASONING:
        what_needs = [
            "Continue showing each algebraic transformation explicitly as problems increase in complexity."
        ]
        next_act = "Advance to equations with variables on both sides or rational coefficients."
    elif marking_cls == FairMarkingClassification.CORRECT_ANSWER_INSUFFICIENT_REASONING:
        what_needs = [
            "Show valid step-by-step algebraic justifications connecting the original equation to your final answer."
        ]
        next_act = "Rewrite the intermediate transformation steps clearly and verify each line maintains equality."
    elif marking_cls == FairMarkingClassification.INCOMPLETE_ATTEMPT:
        what_needs = [
            "Complete the remaining algebraic step(s) to isolate the variable and state the final value."
        ]
        next_act = "Continue from your last valid line and isolate the unknown variable, then check by substitution."
    elif first_misc is not None:
        what_needs = [first_misc.label]
        next_act = first_misc.follow_up_activity
    else:
        what_needs = missing_elements[:3] or ["Verify each algebraic step against the original equation."]
        next_act = "Review the step transitions with your teacher and practice checking solutions by substitution."

    pedagogical_feedback = PedagogicalFeedbackPlan(
        what_understood_correctly=what_understood,
        what_needs_improvement=what_needs,
        where_error_occurred=(
            f"Step {invalid_transitions[0].step_index}: '{invalid_transitions[0].previous_step}' → '{invalid_transitions[0].current_step}'"
            if invalid_transitions
            else None
        ),
        why_error_occurred=first_misc.explanation if first_misc else None,
        how_to_correct=first_misc.teaching_intervention if first_misc else (
            "Write each inverse operation explicitly on both sides and verify by substituting back."
            if invalid_transitions
            else None
        ),
        next_learning_activity=next_act,
    )

    # Marks Explanation
    if suggested_marks is not None and max_marks is not None:
        marks_expl = (
            f"Provisional suggestion: {suggested_marks}/{max_marks} marks based strictly on the "
            f"teacher's rubric ({len(satisfied_ids)}/{len(reval.criterion_results)} criteria satisfied). "
            + (
                "Full marks suggested provisionally for verified alternative valid method pending teacher confirmation. "
                if alternative_method_detected
                else ""
            )
            + (
                "Teacher may consider follow-through partial credit for valid downstream steps. "
                if follow_through_valid and suggested_marks < max_marks
                else ""
            )
            + "Teacher approval is mandatory before finalizing."
        )
    else:
        marks_expl = (
            f"Provisional total held as None (confirmed partial credit so far: "
            f"{reval.confirmed_earned_marks}/{max_marks}) due to unresolved uncertainty requiring teacher judgment."
        )

    return ClassroomIntelligenceReport(
        question_id=q_id,
        max_marks=max_marks,
        suggested_marks=suggested_marks,
        decision_state=decision_state,
        marking_classification=marking_cls,
        student_evidence=student_steps,
        correct_elements=correct_elements,
        incorrect_elements=incorrect_elements,
        missing_elements=missing_elements,
        reasoning_assessment=reasoning_assessment,
        follow_through_valid=follow_through_valid,
        alternative_method_detected=alternative_method_detected,
        rubric_criteria_satisfied=satisfied_ids,
        rubric_criteria_not_satisfied=not_satisfied_ids,
        marks_explanation=marks_expl,
        suspected_misconceptions=misconceptions,
        pedagogical_feedback=pedagogical_feedback,
        uncertainty_reasons=uncertainty_reasons,
        requires_teacher_review=True,
    )
