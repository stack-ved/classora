"""Persistent SQLite/PostgreSQL repository for Classora's AI Evaluation Engine.

Guarantees:
- Persistent job queue (`ai_evaluation_jobs`) surviving restarts.
- Atomic job claim (`claim_next_due_job`) + crash recovery (`recover_stale_processing_jobs`).
- Duplicate active job prevention per submission (`enqueue_job`).
- Strict separation between immutable AI evaluation snapshots and teacher-edited/approved reviews.
- Complete audit trail (`ai_evaluation_audit_logs`) of every AI and teacher action.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
from typing import Any
from uuid import uuid4

from app.ai_evaluation.models import (
    AIEvaluationJobStatus,
    DocumentExtractionOutput,
    PersonalizedFeedbackOutput,
    QuestionEvaluationOutput,
    RubricSource,
    TeacherOCRCorrectionItem,
    TeacherQuestionOverride,
    TeacherReviewStatus,
)
from app.domain.models import DomainRuleViolationError
from app.persistence.database import (
    DatabaseManager,
    RecordNotFoundError,
    parse_db_bool,
    parse_db_json,
)


class AIEvaluationRepository:
    """Manage persistent AI evaluation jobs, immutable AI outputs, teacher reviews, and audit logs."""

    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    def enqueue_job(
        self,
        *,
        submission_id: str,
        assignment_id: str,
        student_actor_id: str,
        student_profile_id: str | None,
        teacher_id: str,
        classroom_id: str | None,
        subject: str,
        model_name: str,
        actor_id: str,
        allow_reevaluation: bool = False,
        ocr_corrections: list[TeacherOCRCorrectionItem] | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Enqueue a persistent AI evaluation job while preventing duplicate active jobs."""
        ts_iso = (now or datetime.now(timezone.utc)).isoformat()
        with self._db.transaction() as conn:
            latest = conn.execute(
                """
                SELECT * FROM ai_evaluation_jobs
                WHERE submission_id = ?
                ORDER BY attempt_number DESC LIMIT 1
                """,
                (submission_id,),
            ).fetchone()

            if latest is not None:
                # Prevent duplicate active/queued/completed jobs unless teacher explicitly requested re-evaluation
                if not allow_reevaluation:
                    return dict(latest)
                if latest["status"] in (
                    AIEvaluationJobStatus.QUEUED.value,
                    AIEvaluationJobStatus.PROCESSING.value,
                ):
                    return dict(latest)
                next_attempt = int(latest["attempt_number"]) + 1
            else:
                next_attempt = 1

            initial_extraction_json: str | None = None
            if ocr_corrections:
                base_ext = (
                    parse_db_json(latest["extraction_json"])
                    if latest is not None and latest["extraction_json"]
                    else None
                )
                initial_extraction_json = json.dumps(
                    {
                        "pending_teacher_ocr_corrections": [
                            c.model_dump() for c in ocr_corrections
                        ],
                        "base_extraction": base_ext,
                    }
                )

            job_id = f"aijob_{uuid4().hex[:12]}"
            conn.execute(
                """
                INSERT INTO ai_evaluation_jobs (
                    job_id, submission_id, assignment_id, student_actor_id,
                    student_profile_id, teacher_id, classroom_id, subject,
                    attempt_number, status, model_name, extraction_json,
                    is_permanent_failure, retry_count, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
                """,
                (
                    job_id,
                    submission_id,
                    assignment_id,
                    student_actor_id,
                    student_profile_id,
                    teacher_id,
                    classroom_id,
                    subject or "Mathematics",
                    next_attempt,
                    AIEvaluationJobStatus.QUEUED.value,
                    model_name,
                    initial_extraction_json,
                    conn.bool_param(False),
                    ts_iso,
                    ts_iso,
                ),
            )
            self._audit_in_conn(
                conn,
                job_id=job_id,
                submission_id=submission_id,
                actor_id=actor_id,
                action="ai_job_reevaluation_queued" if next_attempt > 1 else "ai_job_queued",
                details={
                    "attempt_number": next_attempt,
                    "model_name": model_name,
                    "has_teacher_ocr_corrections": bool(ocr_corrections),
                    "corrected_question_ids": [c.question_id for c in (ocr_corrections or [])],
                },
                now_iso=ts_iso,
            )
            if ocr_corrections:
                self._audit_in_conn(
                    conn,
                    job_id=job_id,
                    submission_id=submission_id,
                    actor_id=actor_id,
                    action="teacher_ocr_corrections_submitted",
                    details={
                        "correction_count": len(ocr_corrections),
                        "question_ids": [c.question_id for c in ocr_corrections],
                    },
                    now_iso=ts_iso,
                )
            row = conn.execute(
                "SELECT * FROM ai_evaluation_jobs WHERE job_id = ?", (job_id,)
            ).fetchone()
            return dict(row)

    def recover_stale_processing_jobs(self, *, now: datetime | None = None) -> int:
        """Reset any jobs interrupted mid-processing before a server restart back to `queued`."""
        ts_iso = (now or datetime.now(timezone.utc)).isoformat()
        with self._db.transaction() as conn:
            cur = conn.execute(
                """
                UPDATE ai_evaluation_jobs
                SET status = ?, updated_at = ?
                WHERE status = ?
                """,
                (
                    AIEvaluationJobStatus.QUEUED.value,
                    ts_iso,
                    AIEvaluationJobStatus.PROCESSING.value,
                ),
            )
            return int(cur.rowcount or 0)

    def claim_next_due_job(
        self,
        *,
        max_retries: int = 3,
        now: datetime | None = None,
    ) -> dict[str, Any] | None:
        """Atomically claim the oldest queued or retryable failed job for processing."""
        ts_iso = (now or datetime.now(timezone.utc)).isoformat()
        with self._db.transaction() as conn:
            cand = conn.execute(
                """
                SELECT job_id FROM ai_evaluation_jobs
                WHERE status = ?
                   OR (status = ? AND is_permanent_failure = ? AND retry_count < ?)
                ORDER BY created_at ASC
                LIMIT 1
                """,
                (
                    AIEvaluationJobStatus.QUEUED.value,
                    AIEvaluationJobStatus.FAILED.value,
                    conn.bool_param(False),
                    max_retries,
                ),
            ).fetchone()
            if cand is None:
                return None

            cur = conn.execute(
                """
                UPDATE ai_evaluation_jobs
                SET status = ?, started_at = COALESCE(started_at, ?), updated_at = ?
                WHERE job_id = ?
                  AND (
                      status = ?
                      OR (status = ? AND is_permanent_failure = ? AND retry_count < ?)
                  )
                """,
                (
                    AIEvaluationJobStatus.PROCESSING.value,
                    ts_iso,
                    ts_iso,
                    cand["job_id"],
                    AIEvaluationJobStatus.QUEUED.value,
                    AIEvaluationJobStatus.FAILED.value,
                    conn.bool_param(False),
                    max_retries,
                ),
            )
            if not cur.rowcount:
                return None
            row = conn.execute(
                "SELECT * FROM ai_evaluation_jobs WHERE job_id = ?",
                (cand["job_id"],),
            ).fetchone()
            return dict(row)

    def mark_job_failed(
        self,
        job_id: str,
        *,
        error_message: str,
        is_permanent: bool = False,
        now: datetime | None = None,
    ) -> None:
        ts_iso = (now or datetime.now(timezone.utc)).isoformat()
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT submission_id FROM ai_evaluation_jobs WHERE job_id = ?",
                (job_id,),
            ).fetchone()
            if row is None:
                return
            conn.execute(
                """
                UPDATE ai_evaluation_jobs
                SET status = ?,
                    error_message = ?,
                    is_permanent_failure = ?,
                    retry_count = retry_count + 1,
                    updated_at = ?
                WHERE job_id = ?
                """,
                (
                    AIEvaluationJobStatus.FAILED.value,
                    error_message[:1000],
                    conn.bool_param(is_permanent),
                    ts_iso,
                    job_id,
                ),
            )
            self._audit_in_conn(
                conn,
                job_id=job_id,
                submission_id=row["submission_id"],
                actor_id="system:ai_worker",
                action="ai_job_failed",
                details={"is_permanent": is_permanent, "error_message": error_message[:300]},
                now_iso=ts_iso,
            )

    def save_ai_results(
        self,
        job_id: str,
        *,
        extraction: DocumentExtractionOutput,
        question_evaluations: list[QuestionEvaluationOutput],
        feedback: PersonalizedFeedbackOutput,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Persist immutable AI extraction, question evaluations, and feedback report."""
        ts_iso = (now or datetime.now(timezone.utc)).isoformat()
        any_uncertain = extraction.has_unreadable_sections or any(
            q.is_uncertain or q.status.value in ("unreadable", "needs_review")
            for q in question_evaluations
        )
        final_status = (
            AIEvaluationJobStatus.NEEDS_REVIEW.value
            if any_uncertain
            else AIEvaluationJobStatus.TEACHER_REVIEW.value
        )

        with self._db.transaction() as conn:
            job = conn.execute(
                "SELECT * FROM ai_evaluation_jobs WHERE job_id = ?", (job_id,)
            ).fetchone()
            if job is None:
                raise RecordNotFoundError(f"AI evaluation job '{job_id}' not found.")

            # Replace any prior partial rows for this exact job_id (e.g. after retry)
            conn.execute("DELETE FROM ai_question_evaluations WHERE job_id = ?", (job_id,))
            conn.execute("DELETE FROM ai_feedback_reports WHERE job_id = ?", (job_id,))

            for qe in question_evaluations:
                conn.execute(
                    """
                    INSERT INTO ai_question_evaluations (
                        eval_id, job_id, question_id, question_number, question_text,
                        student_answer_text, status, suggested_marks, max_marks,
                        math_verified, math_verification_notes, confidence,
                        mistake_diagnosis_json, marking_reasoning, recommended_next_step,
                        is_uncertain, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        f"aiq_{uuid4().hex[:12]}",
                        job_id,
                        qe.question_id,
                        qe.question_number,
                        qe.question_text,
                        qe.student_answer_text,
                        qe.status.value,
                        qe.suggested_marks,
                        qe.max_marks,
                        conn.bool_param(qe.math_verified),
                        qe.math_verification_notes,
                        qe.confidence,
                        (
                            json.dumps(qe.mistake_diagnosis.model_dump())
                            if qe.mistake_diagnosis is not None
                            else None
                        ),
                        qe.marking_reasoning,
                        qe.recommended_next_step,
                        conn.bool_param(qe.is_uncertain),
                        ts_iso,
                    ),
                )

            conn.execute(
                """
                INSERT INTO ai_feedback_reports (
                    report_id, job_id, submission_id, assignment_id, student_actor_id,
                    overview_json, weaknesses_json, strengths_json, improvement_plan_json,
                    created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    f"airep_{uuid4().hex[:12]}",
                    job_id,
                    job["submission_id"],
                    job["assignment_id"],
                    job["student_actor_id"],
                    json.dumps(feedback.overview.model_dump()),
                    json.dumps(feedback.conceptual_weaknesses),
                    json.dumps(feedback.strengths),
                    json.dumps(feedback.improvement_plan.model_dump()),
                    ts_iso,
                ),
            )

            extraction_payload = extraction.model_dump()
            extraction_payload["question_evaluation_meta"] = {
                qe.question_id: {
                    "rubric_source": qe.rubric_source.value,
                    "uncertainty_reason": qe.uncertainty_reason,
                }
                for qe in question_evaluations
            }

            conn.execute(
                """
                UPDATE ai_evaluation_jobs
                SET status = ?,
                    extraction_json = ?,
                    error_message = NULL,
                    completed_at = ?,
                    updated_at = ?
                WHERE job_id = ?
                """,
                (
                    final_status,
                    json.dumps(extraction_payload),
                    ts_iso,
                    ts_iso,
                    job_id,
                ),
            )
            self._audit_in_conn(
                conn,
                job_id=job_id,
                submission_id=job["submission_id"],
                actor_id="system:ai_worker",
                action="ai_evaluation_completed",
                details={
                    "status": final_status,
                    "question_count": len(question_evaluations),
                    "suggested_marks": feedback.overview.suggested_marks,
                    "total_possible_marks": feedback.overview.total_possible_marks,
                },
                now_iso=ts_iso,
            )

        return self.get_latest_bundle_for_submission(job["submission_id"])

    def save_teacher_review(
        self,
        *,
        submission_id: str,
        teacher_id: str,
        question_overrides: list[TeacherQuestionOverride],
        teacher_comments: str,
        review_action: str,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Store teacher edits, approval, rejection, or publication separately from immutable AI results."""
        ts_iso = (now or datetime.now(timezone.utc)).isoformat()
        with self._db.transaction() as conn:
            job = conn.execute(
                """
                SELECT * FROM ai_evaluation_jobs
                WHERE submission_id = ?
                ORDER BY attempt_number DESC LIMIT 1
                """,
                (submission_id,),
            ).fetchone()
            if job is None:
                raise RecordNotFoundError(
                    f"No AI evaluation job found for submission '{submission_id}'."
                )
            if job["teacher_id"] != teacher_id:
                raise DomainRuleViolationError(
                    "teacher_owner_mismatch",
                    "Only the owning teacher may review or approve this AI evaluation.",
                )

            ai_qs = conn.execute(
                "SELECT question_id, suggested_marks, max_marks FROM ai_question_evaluations WHERE job_id = ?",
                (job["job_id"],),
            ).fetchall()
            max_by_q = {r["question_id"]: float(r["max_marks"]) for r in ai_qs}
            ai_by_q = {r["question_id"]: float(r["suggested_marks"]) for r in ai_qs}

            overrides_map: dict[str, dict[str, Any]] = {}
            for ov in question_overrides:
                q_max = max_by_q.get(ov.question_id)
                if q_max is not None and ov.final_marks > q_max:
                    raise DomainRuleViolationError(
                        "marks_exceed_max",
                        f"Final marks ({ov.final_marks}) cannot exceed max marks ({q_max}) for {ov.question_id}.",
                    )
                overrides_map[ov.question_id] = ov.model_dump()

            # Compute teacher-confirmed total marks (using overrides where provided, else AI suggested)
            max_total = sum(max_by_q.values())
            final_total = 0.0
            for qid, ai_m in ai_by_q.items():
                if qid in overrides_map:
                    final_total += float(overrides_map[qid]["final_marks"])
                else:
                    final_total += ai_m

            existing_rev = conn.execute(
                "SELECT * FROM ai_teacher_reviews WHERE job_id = ?",
                (job["job_id"],),
            ).fetchone()

            if review_action == "approve":
                rev_status = TeacherReviewStatus.APPROVED.value
                job_status = AIEvaluationJobStatus.APPROVED.value
                approved_at = ts_iso
                published_at = existing_rev["published_at"] if existing_rev else None
            elif review_action == "publish":
                rev_status = TeacherReviewStatus.PUBLISHED.value
                job_status = AIEvaluationJobStatus.PUBLISHED.value
                approved_at = (
                    existing_rev["approved_at"]
                    if existing_rev and existing_rev["approved_at"]
                    else ts_iso
                )
                published_at = ts_iso
            elif review_action == "reject":
                rev_status = TeacherReviewStatus.REJECTED.value
                job_status = AIEvaluationJobStatus.NEEDS_REVIEW.value
                approved_at = None
                published_at = None
            else:
                rev_status = TeacherReviewStatus.IN_REVIEW.value
                job_status = AIEvaluationJobStatus.TEACHER_REVIEW.value
                approved_at = existing_rev["approved_at"] if existing_rev else None
                published_at = existing_rev["published_at"] if existing_rev else None

            if existing_rev is None:
                rev_id = f"airev_{uuid4().hex[:12]}"
                conn.execute(
                    """
                    INSERT INTO ai_teacher_reviews (
                        review_id, job_id, submission_id, teacher_id,
                        review_status, teacher_question_overrides_json,
                        final_total_marks, max_total_marks, teacher_comments,
                        approved_at, published_at, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        rev_id,
                        job["job_id"],
                        submission_id,
                        teacher_id,
                        rev_status,
                        json.dumps(overrides_map),
                        round(final_total, 2),
                        round(max_total, 2),
                        teacher_comments,
                        approved_at,
                        published_at,
                        ts_iso,
                        ts_iso,
                    ),
                )
            else:
                conn.execute(
                    """
                    UPDATE ai_teacher_reviews
                    SET review_status = ?,
                        teacher_question_overrides_json = ?,
                        final_total_marks = ?,
                        max_total_marks = ?,
                        teacher_comments = ?,
                        approved_at = ?,
                        published_at = ?,
                        updated_at = ?
                    WHERE review_id = ?
                    """,
                    (
                        rev_status,
                        json.dumps(overrides_map),
                        round(final_total, 2),
                        round(max_total, 2),
                        teacher_comments,
                        approved_at,
                        published_at,
                        ts_iso,
                        existing_rev["review_id"],
                    ),
                )

            conn.execute(
                "UPDATE ai_evaluation_jobs SET status = ?, updated_at = ? WHERE job_id = ?",
                (job_status, ts_iso, job["job_id"]),
            )
            self._audit_in_conn(
                conn,
                job_id=job["job_id"],
                submission_id=submission_id,
                actor_id=teacher_id,
                action=f"teacher_review_{review_action}",
                details={
                    "review_status": rev_status,
                    "final_total_marks": round(final_total, 2),
                    "override_count": len(overrides_map),
                },
                now_iso=ts_iso,
            )

        return self.get_latest_bundle_for_submission(submission_id)

    def mark_guardian_notified(
        self,
        job_id: str,
        *,
        actor_id: str,
        now: datetime | None = None,
    ) -> None:
        ts_iso = (now or datetime.now(timezone.utc)).isoformat()
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT submission_id FROM ai_evaluation_jobs WHERE job_id = ?",
                (job_id,),
            ).fetchone()
            conn.execute(
                "UPDATE ai_teacher_reviews SET guardian_notified_at = ?, updated_at = ? WHERE job_id = ?",
                (ts_iso, ts_iso, job_id),
            )
            if row is not None:
                self._audit_in_conn(
                    conn,
                    job_id=job_id,
                    submission_id=row["submission_id"],
                    actor_id=actor_id,
                    action="guardian_feedback_email_sent",
                    details={"notified_at": ts_iso},
                    now_iso=ts_iso,
                )

    def get_latest_bundle_for_submission(self, submission_id: str) -> dict[str, Any]:
        with self._db.read_connection() as conn:
            job = conn.execute(
                """
                SELECT * FROM ai_evaluation_jobs
                WHERE submission_id = ?
                ORDER BY attempt_number DESC LIMIT 1
                """,
                (submission_id,),
            ).fetchone()
            if job is None:
                raise RecordNotFoundError(
                    f"No AI evaluation job found for submission '{submission_id}'."
                )

            q_rows = conn.execute(
                "SELECT * FROM ai_question_evaluations WHERE job_id = ? ORDER BY question_number ASC, eval_id ASC",
                (job["job_id"],),
            ).fetchall()
            rep = conn.execute(
                "SELECT * FROM ai_feedback_reports WHERE job_id = ?",
                (job["job_id"],),
            ).fetchone()
            rev = conn.execute(
                "SELECT * FROM ai_teacher_reviews WHERE job_id = ?",
                (job["job_id"],),
            ).fetchone()
            audits = conn.execute(
                "SELECT * FROM ai_evaluation_audit_logs WHERE job_id = ? ORDER BY created_at DESC LIMIT 50",
                (job["job_id"],),
            ).fetchall()

        job_dict = dict(job)
        extraction = parse_db_json(job_dict.pop("extraction_json", None))
        job_dict["is_permanent_failure"] = parse_db_bool(job_dict["is_permanent_failure"])

        q_meta_map: dict[str, Any] = (
            extraction.get("question_evaluation_meta") or {}
            if isinstance(extraction, dict)
            else {}
        )
        matched_by_qid: dict[str, dict[str, Any]] = {}
        if isinstance(extraction, dict):
            for item in extraction.get("matched_answers") or []:
                if isinstance(item, dict) and item.get("question_id"):
                    matched_by_qid[str(item["question_id"])] = item

        ai_questions = []
        for q in q_rows:
            qd = dict(q)
            qd["math_verified"] = parse_db_bool(qd["math_verified"])
            qd["is_uncertain"] = parse_db_bool(qd["is_uncertain"])
            qd["mistake_diagnosis"] = parse_db_json(qd.pop("mistake_diagnosis_json", None))

            meta = q_meta_map.get(qd["question_id"]) or {}
            matched = matched_by_qid.get(qd["question_id"]) or {}

            qd["rubric_source"] = meta.get(
                "rubric_source", RubricSource.QUESTION_MARKS_AND_INSTRUCTIONS.value
            )
            qd["uncertainty_reason"] = meta.get("uncertainty_reason", "")
            if qd["is_uncertain"] or qd["status"] in ("unreadable", "needs_review"):
                qd["evaluation_state"] = "requires_review"
            elif qd["status"] == "partially_correct":
                qd["evaluation_state"] = "partially_evaluated"
            else:
                qd["evaluation_state"] = "evaluated"

            # Explicit separation between deterministic SymPy check and answer correctness
            qd["sympy_checked"] = qd["math_verified"]
            qd["answer_correct"] = (
                True
                if qd["status"] == "correct"
                else (False if qd["status"] == "incorrect" else None)
            )
            qd["working_steps"] = list(matched.get("working_steps") or [])
            qd["ocr_confidence"] = matched.get("confidence")
            qd["teacher_corrected_ocr"] = bool(matched.get("teacher_corrected", False))
            ai_questions.append(qd)

        feedback_dict = None
        if rep is not None:
            feedback_dict = {
                "report_id": rep["report_id"],
                "overview": parse_db_json(rep["overview_json"]),
                "conceptual_weaknesses": parse_db_json(rep["weaknesses_json"]) or [],
                "strengths": parse_db_json(rep["strengths_json"]) or [],
                "improvement_plan": parse_db_json(rep["improvement_plan_json"]) or {},
                "created_at": rep["created_at"],
            }

        review_dict = None
        if rev is not None:
            review_dict = dict(rev)
            review_dict["teacher_question_overrides"] = (
                parse_db_json(review_dict.pop("teacher_question_overrides_json", None)) or {}
            )

        audit_list = []
        for a in audits:
            ad = dict(a)
            ad["details"] = parse_db_json(ad.pop("details_json", None)) or {}
            audit_list.append(ad)

        return {
            "job": job_dict,
            "extraction": extraction,
            "ai_question_evaluations": ai_questions,
            "ai_feedback_report": feedback_dict,
            "teacher_review": review_dict,
            "audit_logs": audit_list,
        }

    def _audit_in_conn(
        self,
        conn: Any,
        *,
        job_id: str,
        submission_id: str,
        actor_id: str,
        action: str,
        details: dict[str, Any],
        now_iso: str,
    ) -> None:
        conn.execute(
            """
            INSERT INTO ai_evaluation_audit_logs (
                audit_id, job_id, submission_id, actor_id, action, details_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                f"aiaud_{uuid4().hex[:12]}",
                job_id,
                submission_id,
                actor_id,
                action,
                json.dumps(details),
                now_iso,
            ),
        )
