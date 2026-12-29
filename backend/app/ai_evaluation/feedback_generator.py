"""Phase 4: Personalized AI Feedback Engine (Overview, Weaknesses, Strengths & Practice Plan).

Guarantees:
- Computes deterministic `PerformanceOverview` directly from question evaluations.
- Never infers a permanent weakness from a single uncertain or unreadable answer.
- Generates 3-5 practice questions with step-by-step hints (via Gemini structured JSON with
  safe deterministic fallback so feedback generation never fails the evaluation job).
"""

from __future__ import annotations

from collections import Counter
import logging
from typing import Any

from app.ai_evaluation.document_reader import call_gemini_structured_json
from app.ai_evaluation.models import (
    ImprovementPlan,
    PerformanceOverview,
    PersonalizedFeedbackOutput,
    PracticeQuestion,
    QuestionEvalStatus,
    QuestionEvaluationOutput,
)
from app.core.config import Settings
from app.domain import Assignment

logger = logging.getLogger("classora.ai_evaluation.feedback")

_PLAN_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "strengths": {"type": "ARRAY", "items": {"type": "STRING"}},
        "concepts_to_revise": {"type": "ARRAY", "items": {"type": "STRING"}},
        "recommended_practice_topics": {"type": "ARRAY", "items": {"type": "STRING"}},
        "practice_questions": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "topic": {"type": "STRING"},
                    "question": {"type": "STRING"},
                    "hints": {"type": "ARRAY", "items": {"type": "STRING"}},
                },
                "required": ["topic", "question", "hints"],
            },
        },
        "suggested_resources": {"type": "ARRAY", "items": {"type": "STRING"}},
    },
    "required": [
        "strengths",
        "concepts_to_revise",
        "recommended_practice_topics",
        "practice_questions",
    ],
}


def compute_performance_overview(
    question_evaluations: list[QuestionEvaluationOutput],
) -> PerformanceOverview:
    suggested = round(sum(q.suggested_marks for q in question_evaluations), 2)
    possible = round(sum(q.max_marks for q in question_evaluations), 2)
    pct = round((suggested / possible) * 100.0, 2) if possible > 0 else 0.0
    return PerformanceOverview(
        suggested_marks=suggested,
        total_possible_marks=possible,
        percentage=min(100.0, max(0.0, pct)),
        correct_count=sum(1 for q in question_evaluations if q.status == QuestionEvalStatus.CORRECT),
        partially_correct_count=sum(
            1 for q in question_evaluations if q.status == QuestionEvalStatus.PARTIALLY_CORRECT
        ),
        incorrect_count=sum(
            1 for q in question_evaluations if q.status == QuestionEvalStatus.INCORRECT
        ),
        unanswered_count=sum(
            1 for q in question_evaluations if q.status == QuestionEvalStatus.UNANSWERED
        ),
        needs_review_count=sum(
            1
            for q in question_evaluations
            if q.is_uncertain or q.status in (QuestionEvalStatus.UNREADABLE, QuestionEvalStatus.NEEDS_REVIEW)
        ),
    )


def generate_personalized_feedback(
    *,
    settings: Settings,
    assignment: Assignment,
    question_evaluations: list[QuestionEvaluationOutput],
    historical_context: dict[str, Any] | None = None,
) -> PersonalizedFeedbackOutput:
    overview = compute_performance_overview(question_evaluations)

    # Guard against inferring permanent weakness from a single uncertain/unreadable answer
    concept_counter: Counter[str] = Counter()
    certain_weak_concepts: list[str] = []
    strengths: list[str] = []

    for q in question_evaluations:
        if q.status == QuestionEvalStatus.CORRECT:
            strengths.append(f"Question {q.question_number}: Demonstrated accurate understanding.")
        elif (
            q.status in (QuestionEvalStatus.INCORRECT, QuestionEvalStatus.PARTIALLY_CORRECT)
            and not q.is_uncertain
            and q.mistake_diagnosis is not None
            and q.mistake_diagnosis.underlying_concept.strip()
        ):
            concept = q.mistake_diagnosis.underlying_concept.strip()
            concept_counter[concept] += 1
            if concept not in certain_weak_concepts:
                certain_weak_concepts.append(concept)

    # Only flag concepts observed in confident incorrect/partially-correct answers
    weaknesses = [c for c, _ in concept_counter.most_common(6)]

    # Generate 3-5 practice questions via Gemini (with safe fallback)
    plan = ImprovementPlan(
        concepts_to_revise=weaknesses or ([assignment.topic] if assignment.topic else [assignment.subject]),
        recommended_practice_topics=weaknesses or [assignment.subject],
        practice_questions=[],
        suggested_resources=["Review class lesson notes and worked examples in Classora."],
    )

    if settings.GEMINI_API_KEY is not None and question_evaluations:
        summary_lines = [
            f"Q{q.question_number} ({q.status.value}, {q.suggested_marks}/{q.max_marks}): "
            f"concept={q.mistake_diagnosis.underlying_concept if q.mistake_diagnosis else 'N/A'}"
            for q in question_evaluations
        ]
        hist_str = f"\nPrevious performance summary: {historical_context}" if historical_context else ""
        prompt = (
            f"Assignment: {assignment.title} ({assignment.subject})\n"
            f"Score: {overview.suggested_marks}/{overview.total_possible_marks} ({overview.percentage}%)\n"
            f"Question Breakdown:\n" + "\n".join(summary_lines) + hist_str + "\n\n"
            "Generate a supportive, educational improvement plan with 3 to 5 targeted practice "
            "questions and 2-3 step-by-step hints per question. Keep tone encouraging."
        )
        try:
            raw = call_gemini_structured_json(
                settings,
                system_instruction=(
                    "You are a supportive academic tutor creating a personalized practice plan "
                    "for a school student. Provide 3 to 5 practice questions with clear hints."
                ),
                parts=[{"text": prompt}],
                response_schema=_PLAN_SCHEMA,
                temperature=0.3,
            )
            ai_strengths = [str(s) for s in (raw.get("strengths") or []) if str(s).strip()]
            if ai_strengths:
                strengths = ai_strengths[:6]
            pqs: list[PracticeQuestion] = []
            for pq in (raw.get("practice_questions") or [])[:5]:
                try:
                    pqs.append(PracticeQuestion.model_validate(pq))
                except Exception:
                    continue
            plan = ImprovementPlan(
                concepts_to_revise=[str(c) for c in (raw.get("concepts_to_revise") or weaknesses)][:6],
                recommended_practice_topics=[
                    str(t) for t in (raw.get("recommended_practice_topics") or weaknesses)
                ][:6],
                practice_questions=pqs,
                suggested_resources=[
                    str(r)
                    for r in (
                        raw.get("suggested_resources")
                        or ["Review worked examples in your Classora student portfolio."]
                    )
                ][:5],
            )
        except Exception:
            logger.warning("Gemini practice plan generation fell back to deterministic plan.")

    if len(plan.practice_questions) < 3:
        topic_name = (weaknesses[0] if weaknesses else assignment.topic) or assignment.subject
        fallback_pqs = [
            PracticeQuestion(
                topic=topic_name,
                question=f"Practice 1 ({topic_name}): Re-solve the problem slowly, writing every intermediate step.",
                hints=["Identify what is given and what is asked.", "Check arithmetic signs after each line."],
            ),
            PracticeQuestion(
                topic=topic_name,
                question=f"Practice 2 ({topic_name}): Substitute your final answer back into the original equation to verify.",
                hints=["Replace the variable with your answer.", "Confirm both sides of the equation match."],
            ),
            PracticeQuestion(
                topic=topic_name,
                question=f"Practice 3 ({topic_name}): Explain in one sentence why each transformation step is valid.",
                hints=["State the rule or property used at each step."],
            ),
        ]
        while len(plan.practice_questions) < 3:
            plan.practice_questions.append(fallback_pqs[len(plan.practice_questions)])

    return PersonalizedFeedbackOutput(
        overview=overview,
        conceptual_weaknesses=weaknesses,
        strengths=strengths or ["Completed and submitted assignment for teacher review."],
        improvement_plan=plan,
    )
