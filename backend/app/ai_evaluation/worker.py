"""Phase 4: Persistent AI Evaluation Worker coordinating Stages A–F.

Processes queued/retryable jobs from `ai_evaluation_jobs`, survives server restarts,
recovers interrupted processing safely, and never blocks student submissions.
"""

from __future__ import annotations

import logging
from typing import Any

from app.ai_evaluation.document_reader import (
    AIEvaluationProviderError,
    GeminiDocumentReader,
)
from app.ai_evaluation.math_evaluator import MathematicsAIEvaluator
from app.ai_evaluation.models import (
    DocumentExtractionOutput,
    ExtractedAnswerItem,
    TeacherOCRCorrectionItem,
)
from app.ai_evaluation.repository import AIEvaluationRepository
from app.ai_evaluation.subject_interface import SubjectRegistry
from app.core.config import Settings
from app.persistence import (
    AssignmentRepository,
    DatabaseManager,
    LocalDocumentStorage,
    SubmissionRepository,
)
from app.persistence.database import parse_db_json

logger = logging.getLogger("classora.ai_evaluation.worker")


def build_default_subject_registry(settings: Settings) -> SubjectRegistry:
    registry = SubjectRegistry()
    registry.register(MathematicsAIEvaluator(settings))
    return registry


class AIEvaluationWorker:
    """Executes persistent AI evaluation jobs safely in the background."""

    def __init__(
        self,
        db: DatabaseManager,
        storage: LocalDocumentStorage,
        settings: Settings,
        *,
        reader: GeminiDocumentReader | None = None,
        registry: SubjectRegistry | None = None,
    ) -> None:
        self._db = db
        self._storage = storage
        self._settings = settings
        self._repo = AIEvaluationRepository(db)
        self._reader = reader or GeminiDocumentReader(settings)
        self._registry = registry or build_default_subject_registry(settings)

    def recover_interrupted_jobs(self) -> int:
        return self._repo.recover_stale_processing_jobs()

    def process_one_job(self) -> dict[str, Any] | None:
        """Atomically claim and execute a single queued or retryable AI evaluation job."""
        job = self._repo.claim_next_due_job(
            max_retries=self._settings.AI_EVALUATION_MAX_RETRIES
        )
        if job is None:
            return None

        job_id = job["job_id"]
        sub_id = job["submission_id"]
        try:
            sub_repo = SubmissionRepository(self._db)
            assign_repo = AssignmentRepository(self._db)
            submission = sub_repo.get_by_id(sub_id)
            if submission is None:
                self._repo.mark_job_failed(
                    job_id, error_message="Submission record not found.", is_permanent=True
                )
                return self._repo.get_latest_bundle_for_submission(sub_id)

            assignment = assign_repo.get_by_id(submission.assignment_id)
            if assignment is None:
                self._repo.mark_job_failed(
                    job_id, error_message="Assignment record not found.", is_permanent=True
                )
                return self._repo.get_latest_bundle_for_submission(sub_id)

            storage_key = sub_repo.get_document_ref(sub_id)
            if not storage_key or not self._storage.exists(storage_key):
                self._repo.mark_job_failed(
                    job_id,
                    error_message="Original submitted document is unavailable in storage.",
                    is_permanent=True,
                )
                return self._repo.get_latest_bundle_for_submission(sub_id)

            raw_bytes = self._storage.retrieve(storage_key)

            pending_payload = parse_db_json(job.get("extraction_json"))
            pending_corrections_raw = (
                pending_payload.get("pending_teacher_ocr_corrections")
                if isinstance(pending_payload, dict)
                else None
            )
            base_extraction_raw = (
                pending_payload.get("base_extraction")
                if isinstance(pending_payload, dict)
                else None
            )

            extraction: DocumentExtractionOutput | None = None
            if pending_corrections_raw and isinstance(base_extraction_raw, dict):
                try:
                    extraction = DocumentExtractionOutput.model_validate(base_extraction_raw)
                except Exception:
                    extraction = None

            if extraction is None:
                extraction = self._reader.read_and_match(
                    raw_bytes=raw_bytes,
                    filename=submission.document_metadata.filename,
                    content_type=submission.document_metadata.mime_type,
                    assignment=assignment,
                )

            if pending_corrections_raw:
                corrections = [
                    TeacherOCRCorrectionItem.model_validate(c)
                    for c in pending_corrections_raw
                ]
                corr_by_qid = {c.question_id: c for c in corrections}
                updated_answers: list[ExtractedAnswerItem] = []
                seen_qids: set[str] = set()
                for item in extraction.matched_answers:
                    seen_qids.add(item.question_id)
                    corr = corr_by_qid.get(item.question_id)
                    if corr is None:
                        updated_answers.append(item)
                    else:
                        updated_answers.append(
                            item.model_copy(
                                update={
                                    "extracted_answer": (
                                        "" if corr.mark_as_unanswered else corr.corrected_student_answer
                                    ),
                                    "working_steps": (
                                        [] if corr.mark_as_unanswered else corr.corrected_working_steps
                                    ),
                                    "is_unanswered": corr.mark_as_unanswered,
                                    "is_unreadable": False,
                                    "unreadable_notes": "",
                                    "confidence": 1.0,
                                    "teacher_corrected": True,
                                    "corrected_question_text": corr.corrected_question_text,
                                }
                            )
                        )
                for idx, q in enumerate(assignment.questions):
                    if q.question_id not in seen_qids and q.question_id in corr_by_qid:
                        corr = corr_by_qid[q.question_id]
                        updated_answers.append(
                            ExtractedAnswerItem(
                                question_id=q.question_id,
                                question_number=str(idx + 1),
                                page_numbers=[],
                                extracted_answer=(
                                    "" if corr.mark_as_unanswered else corr.corrected_student_answer
                                ),
                                working_steps=(
                                    [] if corr.mark_as_unanswered else corr.corrected_working_steps
                                ),
                                is_unanswered=corr.mark_as_unanswered,
                                is_unreadable=False,
                                unreadable_notes="",
                                confidence=1.0,
                                teacher_corrected=True,
                                corrected_question_text=corr.corrected_question_text,
                            )
                        )
                extraction = extraction.model_copy(
                    update={
                        "matched_answers": updated_answers,
                        "has_unreadable_sections": any(a.is_unreadable for a in updated_answers),
                        "teacher_ocr_corrections": [c.model_dump() for c in corrections],
                    }
                )

            evaluator = self._registry.get(assignment.subject)
            if evaluator is None:
                self._repo.mark_job_failed(
                    job_id,
                    error_message=f"No AI evaluator registered for subject '{assignment.subject}'.",
                    is_permanent=True,
                )
                return self._repo.get_latest_bundle_for_submission(sub_id)

            question_evals = evaluator.evaluate_extracted_answers(
                assignment=assignment,
                extraction=extraction,
            )
            feedback = evaluator.generate_personalized_feedback(
                assignment=assignment,
                question_evaluations=question_evals,
            )

            return self._repo.save_ai_results(
                job_id,
                extraction=extraction,
                question_evaluations=question_evals,
                feedback=feedback,
            )
        except AIEvaluationProviderError as exc:
            self._repo.mark_job_failed(
                job_id, error_message=exc.message, is_permanent=exc.is_permanent
            )
            return self._repo.get_latest_bundle_for_submission(sub_id)
        except Exception:
            logger.exception("Unexpected failure processing AI evaluation job %s.", job_id)
            self._repo.mark_job_failed(
                job_id,
                error_message="Unexpected internal error during AI evaluation.",
                is_permanent=False,
            )
            return self._repo.get_latest_bundle_for_submission(sub_id)
