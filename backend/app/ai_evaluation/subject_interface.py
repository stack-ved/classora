"""Subject-extensible evaluation interface (Mathematics is the first validated subject)."""

from __future__ import annotations

from typing import Any, Protocol

from app.ai_evaluation.models import (
    DocumentExtractionOutput,
    PersonalizedFeedbackOutput,
    QuestionEvaluationOutput,
)
from app.domain import Assignment


class SubjectEvaluator(Protocol):
    """Pluggable subject-specific evaluator interface.

    Future subjects (Science, English, Computer Science, Social Studies) can implement
    this protocol and register in `SubjectRegistry` without altering the core job pipeline.
    """

    @property
    def subject_key(self) -> str: ...

    def evaluate_extracted_answers(
        self,
        *,
        assignment: Assignment,
        extraction: DocumentExtractionOutput,
    ) -> list[QuestionEvaluationOutput]: ...

    def generate_personalized_feedback(
        self,
        *,
        assignment: Assignment,
        question_evaluations: list[QuestionEvaluationOutput],
        historical_context: dict[str, Any] | None = None,
    ) -> PersonalizedFeedbackOutput: ...


class SubjectRegistry:
    """Registry mapping normalized subject names to subject-specific evaluators."""

    def __init__(self) -> None:
        self._evaluators: dict[str, SubjectEvaluator] = {}

    @staticmethod
    def normalize_subject(subject: str | None) -> str:
        raw = (subject or "mathematics").strip().lower()
        if raw in ("math", "maths", "mathematics"):
            return "mathematics"
        return raw

    def register(self, evaluator: SubjectEvaluator) -> None:
        key = self.normalize_subject(evaluator.subject_key)
        self._evaluators[key] = evaluator

    def get(self, subject: str | None) -> SubjectEvaluator | None:
        key = self.normalize_subject(subject)
        return self._evaluators.get(key) or self._evaluators.get("mathematics")

    def supported_subjects(self) -> list[str]:
        return sorted(self._evaluators.keys())
