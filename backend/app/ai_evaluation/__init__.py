"""Isolated AI-Powered Assignment Evaluation & Personalized Feedback Engine for Classora.

Non-negotiable design principles:
- Feature-flagged (`ENABLE_AI_EVALUATION_ENGINE=False` by default).
- Persistent job queue surviving server restarts with atomic claim & crash recovery.
- Immutable original AI outputs stored separately from teacher-edited/approved results.
- Teacher approval is strictly mandatory before any student or guardian sees grades/feedback.
- Subject-extensible architecture with Mathematics as the first validated subject.
- Zero WhatsApp integration.
"""

from app.ai_evaluation.models import (
    AIEvaluationJobStatus,
    DocumentExtractionOutput,
    ExtractedAnswerItem,
    MistakeDiagnosis,
    PerformanceOverview,
    PersonalizedFeedbackOutput,
    PracticeQuestion,
    QuestionEvalStatus,
    QuestionEvaluationOutput,
    TeacherQuestionOverride,
    TeacherReviewStatus,
)
from app.ai_evaluation.repository import AIEvaluationRepository
from app.ai_evaluation.subject_interface import SubjectEvaluator, SubjectRegistry

__all__ = [
    "AIEvaluationJobStatus",
    "AIEvaluationRepository",
    "DocumentExtractionOutput",
    "ExtractedAnswerItem",
    "MistakeDiagnosis",
    "PerformanceOverview",
    "PersonalizedFeedbackOutput",
    "PracticeQuestion",
    "QuestionEvalStatus",
    "QuestionEvaluationOutput",
    "SubjectEvaluator",
    "SubjectRegistry",
    "TeacherQuestionOverride",
    "TeacherReviewStatus",
]
