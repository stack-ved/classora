"""Rubric-governed evaluation, partial-credit, confidence, evidence, and unified pipeline.

Current capabilities (Phase 2, Steps 2.4–2.6):
- Validated marking rubric contracts (`MarkingRubric`, `RubricCriterion`, `CriterionType`)
- Deterministic criterion-level & partial-credit evaluation (`evaluate_solution_against_rubric`)
- Traceable criterion-level evidence, aggregated evidence summaries, and heuristic confidence
- Unified evaluation pipeline (`evaluate_submission`, `SubmissionEvaluationPipelineResult`)
- Double-marking prevention and strict No Silent Zero enforcement

Boundary: Orchestrates grading domain logic without owning HTTP routing,
raw file I/O, OCR, Gemini, or Supabase integrations.
"""

from app.evaluation.models import (
    MAX_RUBRIC_CRITERIA,
    ConfidenceLevel,
    CriterionEvaluationResult,
    CriterionEvidence,
    CriterionStatus,
    CriterionType,
    EvaluationEvidenceSummary,
    MarkingRubric,
    PipelineStatus,
    RubricCriterion,
    RubricEvaluationResult,
    RubricEvaluationStatus,
    SubmissionEvaluationPipelineResult,
    VerificationMethod,
)
from app.evaluation.assignment_workflow import (
    AssignmentWorkflowResult,
    AssignmentWorkflowStatus,
    TeacherReviewPackage,
    prepare_assignment_for_teacher_review,
)
from app.evaluation.ocr_bridge import (
    OCRCandidateStep,
    OCREvaluationResult,
    OCREvaluationStatus,
    OCRSolutionCandidate,
    OCRSourceReference,
    evaluate_ocr_recognition,
    extract_solution_candidate_from_ocr,
)
from app.evaluation.pipeline import evaluate_submission
from app.evaluation.reporting import (
    assess_criterion_confidence,
    build_evidence_summary,
)
from app.evaluation.rubric_evaluator import evaluate_solution_against_rubric

__all__ = [
    "AssignmentWorkflowResult",
    "AssignmentWorkflowStatus",
    "ConfidenceLevel",
    "CriterionEvaluationResult",
    "CriterionEvidence",
    "CriterionStatus",
    "CriterionType",
    "EvaluationEvidenceSummary",
    "MAX_RUBRIC_CRITERIA",
    "MarkingRubric",
    "OCRCandidateStep",
    "OCREvaluationResult",
    "OCREvaluationStatus",
    "OCRSolutionCandidate",
    "OCRSourceReference",
    "PipelineStatus",
    "RubricCriterion",
    "RubricEvaluationResult",
    "RubricEvaluationStatus",
    "SubmissionEvaluationPipelineResult",
    "TeacherReviewPackage",
    "VerificationMethod",
    "assess_criterion_confidence",
    "build_evidence_summary",
    "evaluate_ocr_recognition",
    "evaluate_solution_against_rubric",
    "evaluate_submission",
    "extract_solution_candidate_from_ocr",
    "prepare_assignment_for_teacher_review",
]
