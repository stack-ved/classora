"""Isolated FastAPI endpoints for Classora's AI Evaluation & Personalized Feedback Engine.

Prefix: `/api/v1/ai-evaluation`
Feature-flagged via `ENABLE_AI_EVALUATION_ENGINE` (defaults to False).
Strict RBAC:
- Teachers: review/edit/approve/reject/reevaluate/publish only their own assignments' submissions.
- Students: view ONLY teacher-published approved feedback for their own submissions.
- Administrators: monitor AI evaluation engine health & trigger on-demand queue processing.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status

from app.ai_evaluation.class_analytics import ClassPerformanceAnalyticsService
from app.ai_evaluation.models import (
    AIReevaluationRequest,
    TeacherReviewStatus,
    TeacherReviewUpdateRequest,
)
from app.ai_evaluation.repository import AIEvaluationRepository
from app.ai_evaluation.worker import AIEvaluationWorker
from app.api.dependencies import (
    ActorContext,
    ActorRole,
    get_app_settings,
    get_current_actor,
    get_db_manager,
    get_document_storage,
    get_email_delivery_service,
    require_administrator,
    require_student,
    require_teacher,
)
from app.core.config import Settings
from app.integrations.email_delivery import EmailDeliveryProvider
from app.persistence import (
    AssignmentRepository,
    DatabaseManager,
    LocalDocumentStorage,
    SubmissionRepository,
)
from app.persistence.database import parse_db_bool

logger = logging.getLogger("classora.ai_evaluation.api")
router = APIRouter(prefix="/ai-evaluation", tags=["AI Evaluation Engine"])


def _ensure_enabled(settings: Settings) -> None:
    if not settings.ENABLE_AI_EVALUATION_ENGINE:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI Evaluation Engine is currently disabled (ENABLE_AI_EVALUATION_ENGINE=false).",
        )


def _notify_verified_guardian_after_publish(
    *,
    db: DatabaseManager,
    email_service: EmailDeliveryProvider,
    settings: Settings,
    submission_id: str,
    assignment_title: str,
    student_actor_id: str,
    final_marks: float,
    max_marks: float,
) -> dict[str, Any]:
    """Send guardian email notification ONLY after explicit teacher approval & publication (no WhatsApp)."""
    with db.read_connection() as conn:
        prof = conn.execute(
            "SELECT profile_id, COALESCE(full_name, display_name) AS student_name FROM student_profiles WHERE actor_id = ?",
            (student_actor_id,),
        ).fetchone()
        if prof is None:
            return {"sent": False, "reason": "Student profile not found."}
        g_row = conn.execute(
            """
            SELECT guardian_name, guardian_email, is_verified, notify_email
            FROM student_guardian_links
            WHERE student_profile_id = ?
            ORDER BY is_verified DESC, created_at DESC LIMIT 1
            """,
            (prof["profile_id"],),
        ).fetchone()

    if g_row is None or not (g_row["guardian_email"] or "").strip():
        return {"sent": False, "reason": "No guardian email on file."}
    if not parse_db_bool(g_row["is_verified"]):
        return {"sent": False, "reason": "Guardian email is not verified."}
    if not parse_db_bool(g_row["notify_email"]):
        return {"sent": False, "reason": "Guardian opted out of email notifications."}

    report_url = f"{settings.FRONTEND_BASE_URL.rstrip('/')}/student/feedback/{submission_id}"
    try:
        res = email_service.send_approved_feedback_ready_email(
            to_email=str(g_row["guardian_email"]),
            guardian_name=str(g_row["guardian_name"]),
            student_name=str(prof["student_name"]),
            assignment_title=assignment_title,
            final_marks=final_marks,
            max_marks=max_marks,
            report_url=report_url,
        )
        return {
            "sent": bool(res.delivered),
            "provider": res.provider,
            "message": res.message,
        }
    except Exception:
        logger.error("Failed sending guardian feedback-ready email after teacher publish.")
        return {"sent": False, "reason": "Email delivery error."}


@router.get(
    "/teacher/submissions/{submission_id}",
    summary="Get AI Evaluation Bundle & Teacher Review State (Teacher Only)",
)
def get_teacher_ai_evaluation(
    submission_id: str,
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
    settings: Settings = Depends(get_app_settings),
) -> dict[str, Any]:
    _ensure_enabled(settings)
    bundle = AIEvaluationRepository(db).get_latest_bundle_for_submission(submission_id)
    if bundle["job"]["teacher_id"] != teacher.actor_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the owning teacher may view this AI evaluation.",
        )
    return bundle


@router.put(
    "/teacher/submissions/{submission_id}/review",
    summary="Save Teacher Edits, Approve, Reject, or Publish AI Evaluation (Teacher Only)",
)
def submit_teacher_ai_review(
    submission_id: str,
    payload: TeacherReviewUpdateRequest,
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
    email_service: EmailDeliveryProvider = Depends(get_email_delivery_service),
    settings: Settings = Depends(get_app_settings),
) -> dict[str, Any]:
    _ensure_enabled(settings)
    repo = AIEvaluationRepository(db)
    bundle = repo.save_teacher_review(
        submission_id=submission_id,
        teacher_id=teacher.actor_id,
        question_overrides=payload.question_overrides,
        teacher_comments=payload.teacher_comments,
        review_action=payload.review_action,
    )

    guardian_notification: dict[str, Any] | None = None
    if payload.review_action == "publish":
        assignment = AssignmentRepository(db).get_by_id(bundle["job"]["assignment_id"])
        rev = bundle["teacher_review"] or {}
        guardian_notification = _notify_verified_guardian_after_publish(
            db=db,
            email_service=email_service,
            settings=settings,
            submission_id=submission_id,
            assignment_title=assignment.title if assignment else "Assignment",
            student_actor_id=bundle["job"]["student_actor_id"],
            final_marks=float(rev.get("final_total_marks") or 0.0),
            max_marks=float(rev.get("max_total_marks") or 0.0),
        )
        if guardian_notification.get("sent"):
            repo.mark_guardian_notified(bundle["job"]["job_id"], actor_id=teacher.actor_id)
            bundle = repo.get_latest_bundle_for_submission(submission_id)

    return {**bundle, "guardian_email_notification": guardian_notification}


@router.post(
    "/teacher/submissions/{submission_id}/reevaluate",
    summary="Request AI Re-Evaluation (Optionally with Teacher OCR Corrections) (Teacher Only)",
)
def request_ai_reevaluation(
    submission_id: str,
    payload: AIReevaluationRequest | None = None,
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
    storage: LocalDocumentStorage = Depends(get_document_storage),
    settings: Settings = Depends(get_app_settings),
) -> dict[str, Any]:
    _ensure_enabled(settings)
    sub = SubmissionRepository(db).get_by_id(submission_id)
    if sub is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Submission not found.")
    assignment = AssignmentRepository(db).get_by_id(sub.assignment_id)
    if assignment is None or assignment.teacher_id != teacher.actor_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the owning teacher may request AI re-evaluation.",
        )
    ocr_corrections = payload.ocr_corrections if payload is not None else None
    job = AIEvaluationRepository(db).enqueue_job(
        submission_id=submission_id,
        assignment_id=assignment.assignment_id,
        student_actor_id=sub.student_id,
        student_profile_id=None,
        teacher_id=teacher.actor_id,
        classroom_id=assignment.classroom_id,
        subject=assignment.subject,
        model_name=settings.AI_EVALUATION_MODEL,
        actor_id=teacher.actor_id,
        allow_reevaluation=True,
        ocr_corrections=ocr_corrections,
    )
    if payload is not None and payload.process_immediately:
        bundle = AIEvaluationWorker(db, storage, settings).process_one_job()
        return {
            "job": bundle["job"] if bundle else job,
            "processed": bundle is not None,
            "bundle": bundle,
        }
    return {"job": job}


@router.get(
    "/teacher/assignments/{assignment_id}/class-report",
    summary="Get Teacher-Confirmed Class Performance Analysis (Teacher Only)",
)
def get_teacher_class_performance_report(
    assignment_id: str,
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
    settings: Settings = Depends(get_app_settings),
) -> dict[str, Any]:
    _ensure_enabled(settings)
    return ClassPerformanceAnalyticsService(db).generate_assignment_class_report(
        assignment_id, teacher_id=teacher.actor_id
    )


@router.get(
    "/student/submissions/{submission_id}/feedback",
    summary="Get Teacher-Approved & Published Student Feedback Report (Student Only)",
)
def get_student_approved_feedback(
    submission_id: str,
    student: ActorContext = Depends(require_student),
    db: DatabaseManager = Depends(get_db_manager),
    settings: Settings = Depends(get_app_settings),
) -> dict[str, Any]:
    _ensure_enabled(settings)
    bundle = AIEvaluationRepository(db).get_latest_bundle_for_submission(submission_id)
    if bundle["job"]["student_actor_id"] != student.actor_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Students may only view feedback for their own submissions.",
        )
    rev = bundle.get("teacher_review")
    if rev is None or rev.get("review_status") != TeacherReviewStatus.PUBLISHED.value:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Teacher-approved feedback is not yet published for this submission.",
        )

    # Merge teacher overrides cleanly onto question breakdown (never exposing unapproved drafts)
    overrides = rev.get("teacher_question_overrides") or {}
    questions_out = []
    for q in bundle["ai_question_evaluations"]:
        ov = overrides.get(q["question_id"]) or {}
        if ov.get("rejected"):
            continue
        diag = q.get("mistake_diagnosis") or {}
        questions_out.append(
            {
                "question_id": q["question_id"],
                "question_number": q["question_number"],
                "question_text": q["question_text"],
                "student_answer": q["student_answer_text"],
                "status": q["status"],
                "final_marks": float(ov["final_marks"]) if "final_marks" in ov else float(q["suggested_marks"]),
                "max_marks": float(q["max_marks"]),
                "teacher_feedback": ov.get("teacher_feedback") or q["marking_reasoning"],
                "mistake_diagnosis": diag if diag else None,
                "correct_answer": ov.get("edited_correct_answer") or diag.get("correct_answer"),
                "recommended_next_step": q["recommended_next_step"],
            }
        )

    final_total = float(rev.get("final_total_marks") or 0.0)
    max_total = float(rev.get("max_total_marks") or 0.0)
    pct = round((final_total / max_total) * 100.0, 2) if max_total > 0 else 0.0
    rep = bundle.get("ai_feedback_report") or {}

    return {
        "submission_id": submission_id,
        "assignment_id": bundle["job"]["assignment_id"],
        "subject": bundle["job"]["subject"],
        "approved_at": rev.get("approved_at"),
        "published_at": rev.get("published_at"),
        "final_marks": final_total,
        "max_marks": max_total,
        "percentage": pct,
        "teacher_comments": rev.get("teacher_comments") or "",
        "questions": questions_out,
        "conceptual_weaknesses": rep.get("conceptual_weaknesses") or [],
        "strengths": rep.get("strengths") or [],
        "improvement_plan": rep.get("improvement_plan") or {},
    }


@router.get(
    "/admin/health",
    summary="Monitor AI Evaluation Engine Health (Administrator Only)",
)
def get_admin_ai_evaluation_health(
    _admin: ActorContext = Depends(require_administrator),
    db: DatabaseManager = Depends(get_db_manager),
    settings: Settings = Depends(get_app_settings),
) -> dict[str, Any]:
    with db.read_connection() as conn:
        rows = conn.execute(
            "SELECT status, COUNT(*) AS cnt FROM ai_evaluation_jobs GROUP BY status"
        ).fetchall()
    counts = {r["status"]: int(r["cnt"]) for r in rows}
    return {
        "enabled": settings.ENABLE_AI_EVALUATION_ENGINE,
        "model": settings.AI_EVALUATION_MODEL,
        "gemini_configured": settings.has_gemini_config,
        "job_counts_by_status": counts,
    }


@router.post(
    "/admin/process-next",
    summary="Process Next Queued AI Evaluation Job (Teacher / Administrator)",
)
def process_next_ai_job(
    actor: ActorContext = Depends(get_current_actor),
    db: DatabaseManager = Depends(get_db_manager),
    storage: LocalDocumentStorage = Depends(get_document_storage),
    settings: Settings = Depends(get_app_settings),
) -> dict[str, Any]:
    _ensure_enabled(settings)
    if actor.role not in (ActorRole.TEACHER, ActorRole.ADMINISTRATOR):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Teacher or administrator role required.",
        )
    worker = AIEvaluationWorker(db, storage, settings)
    result = worker.process_one_job()
    return {"processed": result is not None, "bundle": result}
