"""Phase 3: AI-Powered Answer Evaluation + Deterministic Mathematical Verification.

Implements `MathematicsAIEvaluator` conforming to `SubjectEvaluator`.
- Evaluates each question independently via structured Gemini JSON output.
- Generates 8-part student-friendly MistakeDiagnosis for incorrect/partially correct work.
- Independently cross-verifies mathematical equivalence and solution steps using Classora's
  deterministic SymPy engine (`app.math_engine`).
- Strictly bounds `0 <= suggested_marks <= max_marks` and flags uncertain/unreadable cases.
"""

from __future__ import annotations

import logging
from typing import Any

from app.ai_evaluation.document_reader import (
    AIEvaluationProviderError,
    call_gemini_structured_json,
)
from app.ai_evaluation.feedback_generator import generate_personalized_feedback
from app.ai_evaluation.models import (
    DocumentExtractionOutput,
    MistakeDiagnosis,
    PersonalizedFeedbackOutput,
    QuestionEvalStatus,
    QuestionEvaluationOutput,
    RubricSource,
)
from app.core.config import Settings
from app.domain import Assignment, AssignmentQuestion
from app.math_engine import (
    ComparisonStatus,
    OverallVerificationStatus,
    compare_answers,
    verify_steps,
)

logger = logging.getLogger("classora.ai_evaluation.math_evaluator")

_EVAL_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "status": {
            "type": "STRING",
            "enum": [
                "correct",
                "partially_correct",
                "incorrect",
                "unanswered",
                "unreadable",
                "needs_review",
            ],
        },
        "suggested_marks": {"type": "NUMBER"},
        "confidence": {"type": "NUMBER"},
        "is_uncertain": {"type": "BOOLEAN"},
        "marking_reasoning": {"type": "STRING"},
        "recommended_next_step": {"type": "STRING"},
        "mistake_diagnosis": {
            "type": "OBJECT",
            "properties": {
                "student_wrote": {"type": "STRING"},
                "exact_incorrect_step": {"type": "STRING"},
                "what_is_wrong": {"type": "STRING"},
                "why_it_is_wrong": {"type": "STRING"},
                "underlying_concept": {"type": "STRING"},
                "correct_answer": {"type": "STRING"},
                "step_by_step_solution": {"type": "ARRAY", "items": {"type": "STRING"}},
                "how_to_avoid_next_time": {"type": "STRING"},
                "correct_portions": {"type": "STRING"},
            },
            "required": [
                "student_wrote",
                "exact_incorrect_step",
                "what_is_wrong",
                "why_it_is_wrong",
                "underlying_concept",
                "correct_answer",
                "step_by_step_solution",
                "how_to_avoid_next_time",
            ],
        },
    },
    "required": [
        "status",
        "suggested_marks",
        "is_uncertain",
        "marking_reasoning",
        "recommended_next_step",
        "mistake_diagnosis",
    ],
}


_MISSING_CRITERIA_MARKERS = (
    "see teacher rubric",
    "teacher rubric required",
    "custom rubric",
    "rubric pending",
    "criteria pending",
    "see oral instructions",
    "grade at teacher discretion",
    "tbd",
)


def _resolve_rubric_source(
    question: AssignmentQuestion,
    assignment: Assignment,
    effective_prompt: str,
) -> tuple[RubricSource, str]:
    """Determine marking criteria source without ever inventing an unsupported rubric."""
    if question.rubric is not None and question.rubric.criteria:
        crit_lines = [
            f"- {c.description} ({c.marks} marks"
            + (f", expected: {c.expected_math})" if c.expected_math else ")")
            for c in question.rubric.criteria
        ]
        return (
            RubricSource.TEACHER_RUBRIC,
            "\nTeacher Rubric Criteria (authoritative):\n" + "\n".join(crit_lines),
        )

    prompt_clean = (effective_prompt or "").strip()
    instructions_clean = (assignment.assessment_instructions or "").strip()
    lower_combined = f"{prompt_clean} {instructions_clean}".lower()

    has_missing_marker = any(m in lower_combined for m in _MISSING_CRITERIA_MARKERS)
    has_math_or_substance = (
        len(prompt_clean) >= 6
        and any(ch.isalnum() for ch in prompt_clean)
        and not has_missing_marker
    )

    if question.max_marks > 0 and has_math_or_substance:
        instr_block = (
            f"\nAssignment Instructions:\n{instructions_clean}\n"
            if instructions_clean
            else ""
        )
        return (
            RubricSource.QUESTION_MARKS_AND_INSTRUCTIONS,
            f"{instr_block}\nRubric Notice: No formal criterion rubric was attached. "
            f"Evaluate fairly using the question's max_marks ({question.max_marks}) and available instructions. "
            "Do NOT invent an arbitrary marking scheme or award unsupported marks; if marking criteria are "
            "genuinely ambiguous for this question, set status='needs_review', is_uncertain=true, and explain what teacher input is needed.",
        )

    return RubricSource.MISSING_CRITERIA_NEEDS_TEACHER_INPUT, ""


def _cross_verify_math_deterministically(
    *,
    student_answer: str,
    working_steps: list[str],
    ai_correct_answer: str,
    ai_status: QuestionEvalStatus,
) -> tuple[bool, str, bool]:
    """Independently check student's math using Classora's SymPy engine.

    Returns `(math_verified, notes, flag_uncertain)`.
    - `math_verified=True` means SymPy completed a deterministic check; it is NOT
      synonymous with "answer is correct".
    - SymPy uncertainty (`INCONCLUSIVE` / `UNSUPPORTED_NOTATION`) is NEVER treated
      as proof that the student's answer is incorrect.
    """
    notes: list[str] = []
    math_verified = False
    flag_uncertain = False

    if student_answer.strip() and ai_correct_answer.strip():
        try:
            comp = compare_answers(student_answer.strip(), ai_correct_answer.strip())
            if comp.status == ComparisonStatus.EQUIVALENT:
                math_verified = True
                notes.append("Deterministic SymPy check confirmed final answer equivalence.")
                if ai_status == QuestionEvalStatus.INCORRECT:
                    flag_uncertain = True
                    notes.append(
                        "Discrepancy: SymPy found student's answer mathematically equivalent to the expected answer; flagged for teacher review."
                    )
            elif comp.status == ComparisonStatus.NOT_EQUIVALENT:
                math_verified = True
                notes.append(
                    "Deterministic SymPy check confirmed final answer is NOT mathematically equivalent to the expected answer."
                )
                if ai_status == QuestionEvalStatus.CORRECT:
                    flag_uncertain = True
                    notes.append(
                        "Discrepancy: SymPy found student's answer not equivalent to AI's expected answer; flagged for teacher review."
                    )
            elif comp.status in (
                ComparisonStatus.INCONCLUSIVE,
                ComparisonStatus.UNSUPPORTED_NOTATION,
            ):
                flag_uncertain = True
                notes.append(
                    "Deterministic SymPy check was inconclusive (mathematical uncertainty is not proof of an incorrect answer); flagged for teacher verification."
                )
        except Exception:
            pass

    if len(working_steps) >= 2:
        try:
            sv = verify_steps(working_steps)
            if sv.status == OverallVerificationStatus.VERIFIED:
                math_verified = True
                notes.append("Deterministic step verifier confirmed valid step transitions.")
            elif sv.status == OverallVerificationStatus.INVALID:
                math_verified = True
                notes.append("Deterministic step verifier detected an invalid algebraic transition.")
            elif sv.status in (
                OverallVerificationStatus.INCONCLUSIVE,
                OverallVerificationStatus.UNSUPPORTED_NOTATION,
            ):
                flag_uncertain = True
                notes.append(
                    "Deterministic step verifier was inconclusive on intermediate steps (not proof of an error); teacher verification recommended."
                )
        except Exception:
            pass

    return math_verified, " ".join(notes), flag_uncertain


class MathematicsAIEvaluator:
    """Subject-aware AI evaluator for Mathematics with deterministic SymPy cross-verification."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    @property
    def subject_key(self) -> str:
        return "mathematics"

    def evaluate_extracted_answers(
        self,
        *,
        assignment: Assignment,
        extraction: DocumentExtractionOutput,
    ) -> list[QuestionEvaluationOutput]:
        by_qid = {item.question_id: item for item in extraction.matched_answers}
        results: list[QuestionEvaluationOutput] = []

        for idx, q in enumerate(assignment.questions):
            q_num = str(idx + 1)
            extracted = by_qid.get(q.question_id)
            effective_prompt = (
                extracted.corrected_question_text.strip()
                if extracted is not None
                and extracted.corrected_question_text
                and extracted.corrected_question_text.strip()
                else q.prompt
            )
            rubric_source, rubric_hint = _resolve_rubric_source(q, assignment, effective_prompt)

            if extracted is not None and extracted.is_unreadable:
                reason = (
                    extracted.unreadable_notes
                    or "Handwriting or scan was unreadable; requires teacher review."
                )
                results.append(
                    QuestionEvaluationOutput(
                        question_id=q.question_id,
                        question_number=q_num,
                        question_text=effective_prompt,
                        student_answer_text=extracted.extracted_answer,
                        status=QuestionEvalStatus.UNREADABLE,
                        suggested_marks=0.0,
                        max_marks=q.max_marks,
                        math_verified=False,
                        math_verification_notes=reason,
                        confidence=extracted.confidence if extracted.confidence is not None else 0.2,
                        mistake_diagnosis=None,
                        marking_reasoning="Flagged for teacher review because the submitted answer could not be read confidently. Other questions were evaluated independently.",
                        recommended_next_step="Inspect original document, edit extracted OCR text if needed, and re-evaluate or enter marks directly.",
                        is_uncertain=True,
                        rubric_source=rubric_source,
                        uncertainty_reason=reason,
                    )
                )
                continue

            if extracted is None or extracted.is_unanswered or (
                not extracted.extracted_answer.strip() and not extracted.working_steps
            ):
                results.append(
                    QuestionEvaluationOutput(
                        question_id=q.question_id,
                        question_number=q_num,
                        question_text=effective_prompt,
                        student_answer_text="",
                        status=QuestionEvalStatus.UNANSWERED,
                        suggested_marks=0.0,
                        max_marks=q.max_marks,
                        math_verified=True,
                        math_verification_notes="No student response detected for this question.",
                        confidence=1.0,
                        mistake_diagnosis=None,
                        marking_reasoning="Question was left unanswered. Teacher may review before finalizing.",
                        recommended_next_step="Attempt the question step-by-step and review the core concept.",
                        is_uncertain=False,
                        rubric_source=rubric_source,
                        uncertainty_reason="",
                    )
                )
                continue

            if rubric_source == RubricSource.MISSING_CRITERIA_NEEDS_TEACHER_INPUT:
                missing_reason = (
                    "No rubric attached and question instructions are insufficient to determine fair marking criteria. "
                    "Classora will not invent a marking scheme or award unsupported marks."
                )
                results.append(
                    QuestionEvaluationOutput(
                        question_id=q.question_id,
                        question_number=q_num,
                        question_text=effective_prompt,
                        student_answer_text=extracted.extracted_answer,
                        status=QuestionEvalStatus.NEEDS_REVIEW,
                        suggested_marks=0.0,
                        max_marks=q.max_marks,
                        math_verified=False,
                        math_verification_notes="Skipped automated scoring because marking criteria are missing.",
                        confidence=extracted.confidence,
                        mistake_diagnosis=None,
                        marking_reasoning=missing_reason,
                        recommended_next_step="Provide marking criteria or enter teacher-confirmed marks for this question.",
                        is_uncertain=True,
                        rubric_source=rubric_source,
                        uncertainty_reason=missing_reason,
                    )
                )
                continue

            try:
                results.append(
                    self._evaluate_single_question(
                        q,
                        q_num,
                        extracted,
                        assignment.subject,
                        effective_prompt=effective_prompt,
                        rubric_source=rubric_source,
                        rubric_hint=rubric_hint,
                    )
                )
            except AIEvaluationProviderError as exc:
                logger.warning(
                    "Question %s evaluation deferred to teacher review due to provider error: %s",
                    q.question_id,
                    exc.message,
                )
                # If ALL questions fail or provider is down, bubble up only if no other questions succeeded?
                # Wait: preserve existing behavior when Gemini is completely unreachable vs single-question uncertainty:
                # Re-raise if this is the first question and provider error is a timeout/network/config error,
                # otherwise isolate the failure to this single question so readable questions aren't lost!
                if idx == 0 and len(assignment.questions) == 1:
                    raise
                results.append(
                    QuestionEvaluationOutput(
                        question_id=q.question_id,
                        question_number=q_num,
                        question_text=effective_prompt,
                        student_answer_text=extracted.extracted_answer,
                        status=QuestionEvalStatus.NEEDS_REVIEW,
                        suggested_marks=0.0,
                        max_marks=q.max_marks,
                        math_verified=False,
                        math_verification_notes="Automated evaluation was unavailable for this question; flagged for teacher review.",
                        confidence=extracted.confidence,
                        mistake_diagnosis=None,
                        marking_reasoning="Only this question could not be evaluated automatically; please review or re-evaluate.",
                        recommended_next_step="Review this question manually or retry AI evaluation.",
                        is_uncertain=True,
                        rubric_source=rubric_source,
                        uncertainty_reason=f"Per-question AI evaluation unavailable ({exc.message}).",
                    )
                )

        return results

    def _evaluate_single_question(
        self,
        question: AssignmentQuestion,
        question_number: str,
        extracted: Any,
        subject: str,
        *,
        effective_prompt: str,
        rubric_source: RubricSource,
        rubric_hint: str,
    ) -> QuestionEvaluationOutput:
        steps_text = (
            "\n".join(f"  Step {i + 1}: {s}" for i, s in enumerate(extracted.working_steps))
            if extracted.working_steps
            else "  (No intermediate steps shown)"
        )
        user_prompt = (
            f"Subject: {subject}\n"
            f"Question {question_number} (Max Marks: {question.max_marks}):\n{effective_prompt}\n"
            f"{rubric_hint}\n\n"
            f"Student's Extracted Answer:\n{extracted.extracted_answer}\n\n"
            f"Student's Working Steps:\n{steps_text}\n\n"
            "Evaluate the student's work carefully:\n"
            "- Accept any mathematically valid alternative method.\n"
            "- Award fair partial credit for correct steps/reasoning, never exceeding max_marks.\n"
            "- Identify exact arithmetic, algebraic, sign, formula, substitution, or conceptual errors.\n"
            "- Explain mistakes in simple, encouraging, student-friendly language.\n"
            "- If partially correct, explicitly acknowledge correct portions in correct_portions.\n"
            "- Never treat mathematical uncertainty as proof of an incorrect answer; set status='needs_review' and is_uncertain=true whenever grading is ambiguous."
        )

        raw = call_gemini_structured_json(
            self._settings,
            system_instruction=(
                "You are an experienced, supportive school mathematics teacher evaluating a student's "
                "written solution. Produce a fair provisional evaluation, exact mistake diagnosis, "
                "and complete step-by-step solution. Never penalize valid alternative methods."
            ),
            parts=[{"text": user_prompt}],
            response_schema=_EVAL_RESPONSE_SCHEMA,
            temperature=0.1,
        )

        try:
            ai_status = QuestionEvalStatus(str(raw.get("status", "needs_review")).lower())
        except ValueError:
            ai_status = QuestionEvalStatus.NEEDS_REVIEW

        raw_marks = float(raw.get("suggested_marks", 0.0))
        clamped_marks = round(max(0.0, min(question.max_marks, raw_marks)), 2)

        diag_raw = raw.get("mistake_diagnosis") or {}
        diagnosis: MistakeDiagnosis | None = None
        if isinstance(diag_raw, dict) and diag_raw.get("correct_answer"):
            diagnosis = MistakeDiagnosis(
                student_wrote=str(diag_raw.get("student_wrote") or extracted.extracted_answer)[:4000],
                exact_incorrect_step=str(diag_raw.get("exact_incorrect_step") or "")[:1000],
                what_is_wrong=str(diag_raw.get("what_is_wrong") or "")[:1500],
                why_it_is_wrong=str(diag_raw.get("why_it_is_wrong") or "")[:1500],
                underlying_concept=str(diag_raw.get("underlying_concept") or "")[:256],
                correct_answer=str(diag_raw.get("correct_answer") or "")[:2000],
                step_by_step_solution=[
                    str(s) for s in (diag_raw.get("step_by_step_solution") or [])
                ][:15],
                how_to_avoid_next_time=str(diag_raw.get("how_to_avoid_next_time") or "")[:1000],
                correct_portions=str(diag_raw.get("correct_portions") or "")[:1000],
            )

        math_verified, math_notes, sym_uncertain = _cross_verify_math_deterministically(
            student_answer=extracted.extracted_answer,
            working_steps=extracted.working_steps,
            ai_correct_answer=diagnosis.correct_answer if diagnosis else "",
            ai_status=ai_status,
        )

        is_uncertain = bool(raw.get("is_uncertain")) or sym_uncertain
        uncertainty_reasons: list[str] = []
        if sym_uncertain:
            uncertainty_reasons.append(math_notes)
            # Never treat mathematical uncertainty as proof of an incorrect answer
            if ai_status != QuestionEvalStatus.NEEDS_REVIEW:
                ai_status = QuestionEvalStatus.NEEDS_REVIEW
        if bool(raw.get("is_uncertain")) and not sym_uncertain:
            uncertainty_reasons.append(
                str(raw.get("marking_reasoning") or "AI flagged this question as ambiguous for teacher review.")[:400]
            )

        conf_val = raw.get("confidence")
        confidence = (
            max(0.0, min(1.0, float(conf_val)))
            if isinstance(conf_val, (int, float))
            else extracted.confidence
        )

        return QuestionEvaluationOutput(
            question_id=question.question_id,
            question_number=question_number,
            question_text=effective_prompt,
            student_answer_text=extracted.extracted_answer,
            status=ai_status,
            suggested_marks=clamped_marks,
            max_marks=question.max_marks,
            math_verified=math_verified,
            math_verification_notes=math_notes,
            confidence=confidence,
            mistake_diagnosis=diagnosis,
            marking_reasoning=str(raw.get("marking_reasoning") or "")[:2000],
            recommended_next_step=str(raw.get("recommended_next_step") or "")[:1000],
            is_uncertain=is_uncertain,
            rubric_source=rubric_source,
            uncertainty_reason=" ".join(r for r in uncertainty_reasons if r)[:1000],
        )

    def generate_personalized_feedback(
        self,
        *,
        assignment: Assignment,
        question_evaluations: list[QuestionEvaluationOutput],
        historical_context: dict[str, Any] | None = None,
    ) -> PersonalizedFeedbackOutput:
        return generate_personalized_feedback(
            settings=self._settings,
            assignment=assignment,
            question_evaluations=question_evaluations,
            historical_context=historical_context,
        )
