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

from app.ai_evaluation.document_reader import call_gemini_structured_json
from app.ai_evaluation.feedback_generator import generate_personalized_feedback
from app.ai_evaluation.models import (
    DocumentExtractionOutput,
    MistakeDiagnosis,
    PersonalizedFeedbackOutput,
    QuestionEvalStatus,
    QuestionEvaluationOutput,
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


def _cross_verify_math_deterministically(
    *,
    student_answer: str,
    working_steps: list[str],
    ai_correct_answer: str,
    ai_status: QuestionEvalStatus,
) -> tuple[bool, str, bool]:
    """Independently check student's math using Classora's SymPy engine.

    Returns `(math_verified, notes, flag_uncertain)`.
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
                notes.append("Deterministic SymPy check confirmed final answer is not equivalent.")
                if ai_status == QuestionEvalStatus.CORRECT:
                    flag_uncertain = True
                    notes.append(
                        "Discrepancy: SymPy found student's answer not equivalent to AI's expected answer; flagged for teacher review."
                    )
        except Exception:
            pass

    if len(working_steps) >= 2:
        try:
            sv = verify_steps(working_steps)
            if sv.status == OverallVerificationStatus.ALL_VALID:
                math_verified = True
                notes.append("Deterministic step verifier confirmed valid step transitions.")
            elif sv.status == OverallVerificationStatus.HAS_INVALID:
                math_verified = True
                notes.append("Deterministic step verifier detected an invalid algebraic transition.")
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

            if extracted is not None and extracted.is_unreadable:
                results.append(
                    QuestionEvaluationOutput(
                        question_id=q.question_id,
                        question_number=q_num,
                        question_text=q.prompt,
                        student_answer_text=extracted.extracted_answer,
                        status=QuestionEvalStatus.UNREADABLE,
                        suggested_marks=0.0,
                        max_marks=q.max_marks,
                        math_verified=False,
                        math_verification_notes=extracted.unreadable_notes
                        or "Handwriting or scan was unreadable; requires teacher review.",
                        confidence=extracted.confidence or 0.2,
                        mistake_diagnosis=None,
                        marking_reasoning="Flagged for teacher review because the submitted answer could not be read confidently.",
                        recommended_next_step="Teacher review required to inspect original image.",
                        is_uncertain=True,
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
                        question_text=q.prompt,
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
                    )
                )
                continue

            results.append(self._evaluate_single_question(q, q_num, extracted, assignment.subject))

        return results

    def _evaluate_single_question(
        self,
        question: AssignmentQuestion,
        question_number: str,
        extracted: Any,
        subject: str,
    ) -> QuestionEvaluationOutput:
        rubric_hint = ""
        if question.rubric is not None:
            crit_lines = [
                f"- {c.description} ({c.max_marks} marks)"
                for c in question.rubric.criteria
            ]
            rubric_hint = "\nTeacher Rubric Criteria:\n" + "\n".join(crit_lines)

        steps_text = (
            "\n".join(f"  Step {i + 1}: {s}" for i, s in enumerate(extracted.working_steps))
            if extracted.working_steps
            else "  (No intermediate steps shown)"
        )
        user_prompt = (
            f"Subject: {subject}\n"
            f"Question {question_number} (Max Marks: {question.max_marks}):\n{question.prompt}\n"
            f"{rubric_hint}\n\n"
            f"Student's Extracted Answer:\n{extracted.extracted_answer}\n\n"
            f"Student's Working Steps:\n{steps_text}\n\n"
            "Evaluate the student's work carefully:\n"
            "- Accept any mathematically valid alternative method.\n"
            "- Award fair partial credit for correct steps/reasoning, never exceeding max_marks.\n"
            "- Identify exact arithmetic, algebraic, sign, formula, substitution, or conceptual errors.\n"
            "- Explain mistakes in simple, encouraging, student-friendly language.\n"
            "- If partially correct, explicitly acknowledge correct portions in correct_portions.\n"
            "- Set is_uncertain=true whenever grading is ambiguous."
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
        if sym_uncertain and ai_status != QuestionEvalStatus.NEEDS_REVIEW:
            ai_status = QuestionEvalStatus.NEEDS_REVIEW

        conf_val = raw.get("confidence")
        confidence = (
            max(0.0, min(1.0, float(conf_val)))
            if isinstance(conf_val, (int, float))
            else None
        )

        return QuestionEvaluationOutput(
            question_id=question.question_id,
            question_number=question_number,
            question_text=question.prompt,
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
