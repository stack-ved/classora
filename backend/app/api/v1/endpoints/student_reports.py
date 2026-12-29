"""Authorized Individual Student Academic Performance Report endpoints (JSON preview + A4 PDF).

Strict Access Control:
- Teachers: ONLY for students enrolled in at least one of the teacher's classrooms.
- Students: ONLY for their own student profile (403 for any other student).
- Administrators: Permitted across school records.
- Official calculations strictly use teacher-approved/released results; unpublished AI drafts
  are NEVER included in official marks or averages; missing/excused assignments are NEVER zero.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from app.api.dependencies import (
    ActorContext,
    ActorRole,
    get_current_actor,
    get_db_manager,
    require_student,
)
from app.evaluation.student_report_pdf import render_individual_student_report_pdf
from app.persistence.database import DatabaseManager, parse_db_bool, parse_db_json

router = APIRouter(tags=["Student Academic Reports"])


def _authorize_and_build_student_report(
    db: DatabaseManager,
    *,
    student_profile_id: str,
    actor: ActorContext,
    academic_year: str | None = None,
) -> dict[str, Any]:
    with db.read_connection() as conn:
        prof = conn.execute(
            "SELECT * FROM student_profiles WHERE profile_id = ?",
            (student_profile_id,),
        ).fetchone()
        if prof is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Student profile not found.",
            )

        # Strict backend RBAC
        teacher_classroom_ids: list[str] | None = None
        teacher_name_display: str | None = None

        if actor.role == ActorRole.STUDENT:
            if prof["actor_id"] != actor.actor_id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Students may only access their own academic report.",
                )
        elif actor.role == ActorRole.TEACHER:
            cls_rows = conn.execute(
                """
                SELECT c.classroom_id, c.teacher_name
                FROM classroom_memberships m
                JOIN classrooms c ON c.classroom_id = m.classroom_id
                WHERE m.student_profile_id = ? AND c.teacher_id = ? AND m.status = 'active'
                """,
                (student_profile_id, actor.actor_id),
            ).fetchall()
            if not cls_rows:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Not authorized to generate a report for a student outside your classrooms.",
                )
            teacher_classroom_ids = [r["classroom_id"] for r in cls_rows]
            teacher_name_display = str(cls_rows[0]["teacher_name"] or actor.actor_id)
        elif actor.role == ActorRole.ADMINISTRATOR:
            any_cls = conn.execute(
                """
                SELECT c.teacher_name FROM classroom_memberships m
                JOIN classrooms c ON c.classroom_id = m.classroom_id
                WHERE m.student_profile_id = ? AND m.status = 'active' LIMIT 1
                """,
                (student_profile_id,),
            ).fetchone()
            teacher_name_display = str(any_cls["teacher_name"]) if any_cls else None
        else:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Unauthorized role.")

        # Fetch student's active classrooms (scoped to teacher's classrooms if teacher)
        if teacher_classroom_ids is not None:
            placeholders = ",".join("?" for _ in teacher_classroom_ids)
            assign_params: list[Any] = list(teacher_classroom_ids)
            year_clause = ""
            if academic_year:
                year_clause = " AND a.academic_year = ?"
                assign_params.append(academic_year)
            assign_rows = conn.execute(
                f"""
                SELECT a.assignment_id, a.title, a.subject, a.topic, a.total_max_marks,
                       a.academic_year, a.due_at, a.status
                FROM assignments a
                WHERE a.classroom_id IN ({placeholders})
                  AND a.status != 'draft'
                  {year_clause}
                ORDER BY a.created_at ASC
                """,
                tuple(assign_params),
            ).fetchall()
        else:
            assign_params = [student_profile_id]
            year_clause = ""
            if academic_year:
                year_clause = " AND a.academic_year = ?"
                assign_params.append(academic_year)
            assign_rows = conn.execute(
                f"""
                SELECT a.assignment_id, a.title, a.subject, a.topic, a.total_max_marks,
                       a.academic_year, a.due_at, a.status
                FROM assignments a
                JOIN classroom_memberships m ON m.classroom_id = a.classroom_id
                WHERE m.student_profile_id = ? AND m.status = 'active'
                  AND a.status != 'draft'
                  {year_clause}
                ORDER BY a.created_at ASC
                """,
                tuple(assign_params),
            ).fetchall()

        # Submissions + released results + excused flags
        subs_by_aid: dict[str, Any] = {}
        for s in conn.execute(
            "SELECT * FROM submissions WHERE student_id = ?",
            (prof["actor_id"],),
        ).fetchall():
            subs_by_aid[s["assignment_id"]] = s

        released_by_sub: dict[str, Any] = {}
        for rr in conn.execute(
            """
            SELECT submission_id, confirmed_total_marks, max_marks, teacher_feedback
            FROM released_results
            WHERE student_id = ?
            """,
            (prof["actor_id"],),
        ).fetchall():
            released_by_sub[rr["submission_id"]] = rr

        # Also check teacher-published AI evaluations (ONLY published, never unapproved drafts!)
        ai_pub_by_sub: dict[str, Any] = {}
        for ar in conn.execute(
            """
            SELECT r.submission_id, r.final_total_marks, r.max_total_marks, r.teacher_comments,
                   f.strengths_json, f.weaknesses_json, f.improvement_plan_json
            FROM ai_teacher_reviews r
            LEFT JOIN ai_feedback_reports f ON f.job_id = r.job_id
            JOIN ai_evaluation_jobs j ON j.job_id = r.job_id
            WHERE j.student_actor_id = ? AND r.review_status = 'published'
            """,
            (prof["actor_id"],),
        ).fetchall():
            ai_pub_by_sub[ar["submission_id"]] = ar

        excused_aids = {
            r["assignment_id"]
            for r in conn.execute(
                "SELECT DISTINCT assignment_id FROM assignment_reminders WHERE student_profile_id = ? AND is_excused = ?",
                (student_profile_id, conn.bool_param(True)),
            ).fetchall()
        }

    assignment_items: list[dict[str, Any]] = []
    submitted_count = 0
    awaiting_review_count = 0
    approved_results_count = 0
    approved_earned_sum = 0.0
    approved_max_sum = 0.0
    strong_topics: list[str] = []
    improve_topics: list[str] = []
    ai_suggestions: list[str] = []
    approved_comments: list[str] = []
    recommended_activities: list[str] = []

    for a in assign_rows:
        aid = a["assignment_id"]
        max_m = float(a["total_max_marks"] or 0.0)
        sub = subs_by_aid.get(aid)
        is_excused = aid in excused_aids

        if is_excused and sub is None:
            assignment_items.append(
                {
                    "assignment_id": aid,
                    "assignment_title": a["title"],
                    "subject": a["subject"],
                    "submission_date": None,
                    "marks_obtained": None,
                    "total_marks": max_m,
                    "status": "Excused",
                }
            )
            continue

        if sub is None:
            assignment_items.append(
                {
                    "assignment_id": aid,
                    "assignment_title": a["title"],
                    "subject": a["subject"],
                    "submission_date": None,
                    "marks_obtained": None,
                    "total_marks": max_m,
                    "status": "Not Submitted",
                }
            )
            continue

        submitted_count += 1
        sid = sub["submission_id"]
        rel = released_by_sub.get(sid)
        ai_pub = ai_pub_by_sub.get(sid)

        marks_obt: float | None = None
        status_label = "Under Review"
        if rel is not None:
            marks_obt = float(rel["confirmed_total_marks"])
            status_label = "Feedback Published"
            approved_results_count += 1
            approved_earned_sum += marks_obt
            approved_max_sum += max_m
            if rel["teacher_feedback"]:
                approved_comments.append(f"{a['title']}: {rel['teacher_feedback']}")
        elif ai_pub is not None:
            marks_obt = float(ai_pub["final_total_marks"])
            status_label = "Feedback Published"
            approved_results_count += 1
            approved_earned_sum += marks_obt
            approved_max_sum += float(ai_pub["max_total_marks"] or max_m)
            if ai_pub["teacher_comments"]:
                approved_comments.append(f"{a['title']}: {ai_pub['teacher_comments']}")
            for w in parse_db_json(ai_pub["weaknesses_json"]) or []:
                if w not in ai_suggestions:
                    ai_suggestions.append(str(w))
            plan = parse_db_json(ai_pub["improvement_plan_json"]) or {}
            for t in plan.get("recommended_practice_topics") or []:
                if str(t) not in recommended_activities:
                    recommended_activities.append(f"Practice {t}")
        else:
            awaiting_review_count += 1
            status_label = "Submitted" if sub["status"] == "submitted" else "Under Review"

        # Classify strong / needs-improvement topics ONLY from teacher-approved marks
        topic_label = (a["topic"] or a["subject"] or "").strip()
        if marks_obt is not None and max_m > 0 and topic_label:
            pct = (marks_obt / max_m) * 100.0
            if pct >= 75.0 and topic_label not in strong_topics:
                strong_topics.append(topic_label)
            elif pct < 60.0 and topic_label not in improve_topics:
                improve_topics.append(topic_label)

        assignment_items.append(
            {
                "assignment_id": aid,
                "assignment_title": a["title"],
                "subject": a["subject"],
                "submission_date": str(sub["submitted_at"])[:10] if sub["submitted_at"] else None,
                "marks_obtained": marks_obt,
                "total_marks": max_m,
                "status": status_label,
            }
        )

    avg_pct = (
        round((approved_earned_sum / approved_max_sum) * 100.0, 2)
        if approved_results_count > 0 and approved_max_sum > 0
        else None
    )

    student_code = prof["public_student_id"] or prof["student_code"]
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "reporting_period": academic_year or prof["academic_year"] or "All Available Records",
        "student": {
            "profile_id": prof["profile_id"],
            "full_name": prof["full_name"] or prof["display_name"],
            "student_id": student_code,
            "class_name": prof["class_name"],
            "section": prof["section"],
            "academic_year": academic_year or prof["academic_year"],
            "institution": prof["institution"],
            "teacher_name": teacher_name_display,
        },
        "performance_summary": {
            "total_assignments": len(assignment_items),
            "submitted_count": submitted_count,
            "awaiting_review_count": awaiting_review_count,
            "approved_results_count": approved_results_count,
            "average_percentage": avg_pct,
            "overall_summary": (
                f"Teacher-approved average is {avg_pct}% across {approved_results_count} evaluated assignment(s). "
                "Missing and excused assignments are never counted as zero, and unpublished AI evaluations are excluded."
                if avg_pct is not None
                else "No teacher-approved assignment marks have been published for this reporting period yet."
            ),
        },
        "assignments": assignment_items,
        "learning_progress": {
            "strong_topics": strong_topics,
            "topics_needing_improvement": improve_topics,
            "ai_assisted_suggestions": ai_suggestions,
        },
        "teacher_feedback": {
            "approved_comments": approved_comments,
            "recommended_activities": recommended_activities,
        },
    }


@router.get(
    "/students/me/academic-report/pdf",
    summary="Download Own Published Student Academic Report PDF (Student Self Only)",
)
def download_my_student_report_pdf(
    academic_year: str | None = Query(default=None),
    student: ActorContext = Depends(require_student),
    db: DatabaseManager = Depends(get_db_manager),
) -> Response:
    with db.read_connection() as conn:
        prof = conn.execute(
            "SELECT profile_id FROM student_profiles WHERE actor_id = ?",
            (student.actor_id,),
        ).fetchone()
    if prof is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Student profile not found.",
        )
    return download_individual_student_report_pdf(
        student_profile_id=prof["profile_id"],
        academic_year=academic_year,
        actor=student,
        db=db,
    )


@router.get(
    "/students/{student_profile_id}/academic-report/preview",
    summary="Preview Individual Student Academic Performance Report (Authorized Teacher / Admin / Self)",
)
def preview_individual_student_report(
    student_profile_id: str,
    academic_year: str | None = Query(default=None),
    actor: ActorContext = Depends(get_current_actor),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    return _authorize_and_build_student_report(
        db,
        student_profile_id=student_profile_id,
        actor=actor,
        academic_year=academic_year,
    )


@router.get(
    "/students/{student_profile_id}/academic-report/pdf",
    summary="Download Individual Student Academic Performance Report PDF (Authorized Teacher / Admin / Self)",
)
def download_individual_student_report_pdf(
    student_profile_id: str,
    academic_year: str | None = Query(default=None),
    actor: ActorContext = Depends(get_current_actor),
    db: DatabaseManager = Depends(get_db_manager),
) -> Response:
    report = _authorize_and_build_student_report(
        db,
        student_profile_id=student_profile_id,
        actor=actor,
        academic_year=academic_year,
    )
    pdf_bytes = render_individual_student_report_pdf(report)
    safe_id = "".join(
        ch for ch in str(report["student"].get("student_id") or student_profile_id) if ch.isalnum() or ch in ("-", "_")
    )[:40]
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="classora_student_report_{safe_id}.pdf"',
            "X-Content-Type-Options": "nosniff",
        },
    )
