"""Persistence repository for the authenticated Guardian Portal & Admin verification workflow.

Security guarantees:
- Guardians NEVER auto-verify by guessing student IDs or names.
- Every linking request starts in `pending` and requires explicit administrator approval.
- Supports many-to-many relationships (multiple guardians per student, multiple students per guardian).
- `get_verified_student_dashboard` strictly enforces BOTH verified guardian account status AND
  verified guardian-student relationship before returning any student data.
- Strictly returns ONLY teacher-approved, released feedback (`released_results` / `is_released = 1`).
  Never exposes provisional or draft AI evaluations.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
from typing import Any
from uuid import uuid4

from app.persistence.database import (
    DatabaseManager,
    RecordNotFoundError,
    parse_db_bool,
)

VALID_GUARDIAN_STATUSES = frozenset({"pending", "verified", "rejected", "suspended"})


class GuardianPortalRepository:
    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    def ensure_profile(
        self,
        guardian_user_id: str,
        *,
        full_name: str | None = None,
        phone_masked: str | None = None,
        preferred_language: str = "en",
        now: datetime | None = None,
    ) -> dict[str, Any]:
        ts = (now or datetime.now(timezone.utc)).isoformat()
        lang = preferred_language if preferred_language in ("en", "ne") else "en"
        clean_name = (full_name or "").strip() or "Parent / Guardian"

        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM guardian_profiles WHERE guardian_user_id = ?",
                (guardian_user_id,),
            ).fetchone()
            if row is None:
                conn.execute(
                    """
                    INSERT INTO guardian_profiles (
                        guardian_user_id, full_name, phone_masked,
                        preferred_language, account_status, created_at, updated_at
                    )
                    VALUES (?, ?, ?, ?, 'pending', ?, ?)
                    """,
                    (guardian_user_id, clean_name, phone_masked, lang, ts, ts),
                )
            else:
                next_name = (full_name or "").strip() or row["full_name"]
                next_phone = phone_masked if phone_masked is not None else row["phone_masked"]
                next_lang = (
                    preferred_language
                    if preferred_language in ("en", "ne")
                    else row["preferred_language"]
                )
                conn.execute(
                    """
                    UPDATE guardian_profiles
                    SET full_name = ?, phone_masked = ?, preferred_language = ?, updated_at = ?
                    WHERE guardian_user_id = ?
                    """,
                    (next_name, next_phone, next_lang, ts, guardian_user_id),
                )
            updated = conn.execute(
                "SELECT * FROM guardian_profiles WHERE guardian_user_id = ?",
                (guardian_user_id,),
            ).fetchone()
        return dict(updated)

    def get_profile(self, guardian_user_id: str) -> dict[str, Any]:
        with self._db.read_connection() as conn:
            row = conn.execute(
                "SELECT * FROM guardian_profiles WHERE guardian_user_id = ?",
                (guardian_user_id,),
            ).fetchone()
        if row is not None:
            return dict(row)
        return self.ensure_profile(guardian_user_id)

    def create_link_request(
        self,
        *,
        guardian_user_id: str,
        guardian_name: str | None,
        student_identifier_input: str,
        student_name_input: str,
        relationship_label: str = "Parent",
        verification_note: str = "",
        now: datetime | None = None,
    ) -> dict[str, Any]:
        ts = (now or datetime.now(timezone.utc)).isoformat()
        self.ensure_profile(guardian_user_id, full_name=guardian_name, now=now)

        clean_ident = student_identifier_input.strip()
        clean_student_name = student_name_input.strip()
        clean_rel = (relationship_label or "Parent").strip()[:60] or "Parent"
        clean_note = (verification_note or "").strip()[:500]

        request_id = f"greq_{uuid4().hex[:12]}"

        with self._db.transaction() as conn:
            # Look up candidate student profile without revealing whether it exists to the guardian
            student_row = conn.execute(
                """
                SELECT profile_id FROM student_profiles
                WHERE profile_id = ? OR public_student_id = ? OR actor_id = ?
                LIMIT 1
                """,
                (clean_ident, clean_ident, clean_ident),
            ).fetchone()
            matched_profile_id = str(student_row["profile_id"]) if student_row else None

            conn.execute(
                """
                INSERT INTO guardian_verification_requests (
                    request_id, guardian_user_id, student_profile_id,
                    student_identifier_input, student_name_input,
                    relationship_label, verification_note,
                    status, created_at, admin_decision_note
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?, '')
                """,
                (
                    request_id,
                    guardian_user_id,
                    matched_profile_id,
                    clean_ident,
                    clean_student_name,
                    clean_rel,
                    clean_note,
                    ts,
                ),
            )

            if matched_profile_id is not None:
                existing_rel = conn.execute(
                    """
                    SELECT relationship_id, status FROM guardian_student_relationships
                    WHERE guardian_user_id = ? AND student_profile_id = ?
                    """,
                    (guardian_user_id, matched_profile_id),
                ).fetchone()
                if existing_rel is None:
                    conn.execute(
                        """
                        INSERT INTO guardian_student_relationships (
                            relationship_id, guardian_user_id, student_profile_id,
                            relationship_label, status, requested_at, review_note
                        )
                        VALUES (?, ?, ?, ?, 'pending', ?, '')
                        """,
                        (
                            f"grel_{uuid4().hex[:12]}",
                            guardian_user_id,
                            matched_profile_id,
                            clean_rel,
                            ts,
                        ),
                    )

            row = conn.execute(
                "SELECT * FROM guardian_verification_requests WHERE request_id = ?",
                (request_id,),
            ).fetchone()

        # Never leak whether student_profile_id matched before admin verification
        result = dict(row)
        result["student_profile_id"] = None
        return result

    def list_requests_for_guardian(self, guardian_user_id: str) -> list[dict[str, Any]]:
        with self._db.read_connection() as conn:
            rows = conn.execute(
                """
                SELECT request_id, guardian_user_id, student_identifier_input,
                       student_name_input, relationship_label, verification_note,
                       status, created_at, reviewed_at, admin_decision_note
                FROM guardian_verification_requests
                WHERE guardian_user_id = ?
                ORDER BY created_at DESC
                """,
                (guardian_user_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def list_verified_students_for_guardian(self, guardian_user_id: str) -> list[dict[str, Any]]:
        with self._db.read_connection() as conn:
            profile = conn.execute(
                "SELECT account_status FROM guardian_profiles WHERE guardian_user_id = ?",
                (guardian_user_id,),
            ).fetchone()
            if profile is None or str(profile["account_status"]) != "verified":
                return []

            rows = conn.execute(
                """
                SELECT
                    r.relationship_id,
                    r.relationship_label,
                    r.status AS relationship_status,
                    r.reviewed_at,
                    p.profile_id AS student_profile_id,
                    p.public_student_id,
                    COALESCE(p.full_name, p.display_name) AS student_name,
                    p.class_name,
                    p.section,
                    p.institution,
                    p.academic_year
                FROM guardian_student_relationships r
                JOIN student_profiles p ON p.profile_id = r.student_profile_id
                WHERE r.guardian_user_id = ? AND r.status = 'verified'
                ORDER BY student_name ASC
                """,
                (guardian_user_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def is_verified_guardian_of_student(
        self, guardian_user_id: str, student_profile_id: str
    ) -> bool:
        with self._db.read_connection() as conn:
            row = conn.execute(
                """
                SELECT 1
                FROM guardian_profiles gp
                JOIN guardian_student_relationships r
                  ON r.guardian_user_id = gp.guardian_user_id
                WHERE gp.guardian_user_id = ?
                  AND gp.account_status = 'verified'
                  AND r.student_profile_id = ?
                  AND r.status = 'verified'
                LIMIT 1
                """,
                (guardian_user_id, student_profile_id),
            ).fetchone()
        return row is not None

    def get_verified_student_dashboard(
        self,
        guardian_user_id: str,
        student_profile_id: str,
        *,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Return full guardian view for a verified linked student.

        Strictly raises PermissionError if guardian is not verified for this student.
        Strictly returns ONLY teacher-approved, released feedback (never draft AI).
        """
        if not self.is_verified_guardian_of_student(guardian_user_id, student_profile_id):
            raise PermissionError(
                "Access denied. Only school-verified guardians linked to this student may view records."
            )

        ts_now = now or datetime.now(timezone.utc)

        with self._db.read_connection() as conn:
            student_row = conn.execute(
                """
                SELECT
                    profile_id, actor_id, public_student_id,
                    COALESCE(full_name, display_name) AS student_name,
                    class_name, section, institution, academic_year
                FROM student_profiles
                WHERE profile_id = ?
                """,
                (student_profile_id,),
            ).fetchone()
            if student_row is None:
                raise RecordNotFoundError("Student profile not found.")

            student_actor_id = str(student_row["actor_id"])

            # 1. Attendance overview
            att_rows = conn.execute(
                """
                SELECT status FROM classroom_attendance_records
                WHERE student_profile_id = ?
                """,
                (student_profile_id,),
            ).fetchall()
            total_days = len(att_rows)
            present_days = sum(
                1 for r in att_rows if str(r["status"]).lower() in ("present", "late")
            )
            attendance_pct = (
                round((present_days / total_days) * 100.0, 1) if total_days > 0 else 100.0
            )

            # 2. Enrolled classrooms & assignments
            asg_rows = conn.execute(
                """
                SELECT
                    a.assignment_id, a.title, a.subject, a.due_at, a.total_max_marks,
                    a.status AS assignment_status, a.published_at,
                    c.name AS classroom_name,
                    s.submission_id, s.submitted_at, s.status AS submission_status, s.is_late
                FROM classroom_memberships m
                JOIN classrooms c ON c.classroom_id = m.classroom_id
                JOIN assignments a ON a.classroom_id = m.classroom_id
                LEFT JOIN submissions s
                  ON s.assignment_id = a.assignment_id AND s.student_id = ?
                WHERE m.student_profile_id = ?
                  AND m.status = 'active'
                  AND a.status IN ('open', 'closed')
                ORDER BY COALESCE(a.due_at, a.created_at) DESC
                """,
                (student_actor_id, student_profile_id),
            ).fetchall()

            assignments_out: list[dict[str, Any]] = []
            completed_count = 0
            pending_count = 0
            missing_count = 0

            for r in asg_rows:
                submitted = r["submission_id"] is not None
                due_at_raw = r["due_at"]
                is_past_due = False
                if due_at_raw:
                    try:
                        due_dt = datetime.fromisoformat(str(due_at_raw))
                        if due_dt.tzinfo is None:
                            due_dt = due_dt.replace(tzinfo=timezone.utc)
                        is_past_due = due_dt < ts_now
                    except ValueError:
                        is_past_due = False

                if submitted:
                    completed_count += 1
                    tracking_state = (
                        "published"
                        if str(r["submission_status"]) == "released"
                        else "submitted"
                    )
                elif is_past_due:
                    missing_count += 1
                    tracking_state = "missing"
                else:
                    pending_count += 1
                    tracking_state = "pending"

                # Never expose internal AI provisional states as "approved"
                eval_status = (
                    "Feedback Published"
                    if str(r["submission_status"]) == "released"
                    else ("Waiting for Teacher" if submitted else ("Missing" if is_past_due else "Pending"))
                )

                assignments_out.append(
                    {
                        "assignment_id": r["assignment_id"],
                        "title": r["title"],
                        "subject": r["subject"],
                        "classroom_name": r["classroom_name"],
                        "due_at": r["due_at"],
                        "max_marks": float(r["total_max_marks"]),
                        "submitted_at": r["submitted_at"],
                        "is_late": parse_db_bool(r["is_late"]) if submitted else False,
                        "tracking_state": tracking_state,
                        "evaluation_status": eval_status,
                    }
                )

            # 3. ONLY Teacher-Approved & Published Feedback (NEVER draft AI evaluations)
            released_rows = conn.execute(
                """
                SELECT
                    rr.submission_id, rr.assignment_id, rr.confirmed_total_marks, rr.max_marks,
                    rr.teacher_feedback, rr.question_results_json, rr.released_at,
                    a.title AS assignment_title, a.subject,
                    tr.structured_feedback_json
                FROM released_results rr
                JOIN assignments a ON a.assignment_id = rr.assignment_id
                LEFT JOIN teacher_reviews tr
                  ON tr.submission_id = rr.submission_id
                 AND tr.is_approved = 1
                 AND tr.is_released = 1
                WHERE rr.student_id = ?
                ORDER BY rr.released_at DESC
                """,
                (student_actor_id,),
            ).fetchall()

            published_feedback: list[dict[str, Any]] = []
            score_percentages: list[float] = []
            for rr in released_rows:
                total_m = float(rr["confirmed_total_marks"])
                max_m = float(rr["max_marks"]) or 1.0
                pct = round((total_m / max_m) * 100.0, 1)
                score_percentages.append(pct)
                try:
                    q_breakdown = json.loads(rr["question_results_json"] or "[]")
                except json.JSONDecodeError:
                    q_breakdown = []
                try:
                    structured = (
                        json.loads(rr["structured_feedback_json"])
                        if rr["structured_feedback_json"]
                        else {}
                    )
                except json.JSONDecodeError:
                    structured = {}

                published_feedback.append(
                    {
                        "submission_id": rr["submission_id"],
                        "assignment_id": rr["assignment_id"],
                        "assignment_title": rr["assignment_title"],
                        "subject": rr["subject"],
                        "total_marks": total_m,
                        "max_marks": max_m,
                        "percentage": pct,
                        "teacher_feedback": rr["teacher_feedback"],
                        "strengths": structured.get("strengths") or [],
                        "improvements": structured.get("areas_for_improvement")
                        or structured.get("suggestions")
                        or [],
                        "question_breakdown": q_breakdown,
                        "released_at": rr["released_at"],
                    }
                )

            avg_score = (
                round(sum(score_percentages) / len(score_percentages), 1)
                if score_percentages
                else None
            )

            # 4. Notifications & School Announcements
            notif_rows = conn.execute(
                """
                SELECT notification_id, assignment_id, channel, notification_type, status, created_at
                FROM guardian_notifications
                WHERE student_profile_id = ?
                ORDER BY created_at DESC
                LIMIT 20
                """,
                (student_profile_id,),
            ).fetchall()

            ann_rows = conn.execute(
                """
                SELECT announcement_id, title, body, audience, created_at
                FROM school_announcements
                ORDER BY created_at DESC
                LIMIT 10
                """
            ).fetchall()

        return {
            "student": {
                "student_profile_id": student_row["profile_id"],
                "public_student_id": student_row["public_student_id"],
                "student_name": student_row["student_name"],
                "class_name": student_row["class_name"] or "Unassigned",
                "section": student_row["section"] or "",
                "institution": student_row["institution"] or "Classora Academy",
                "academic_year": student_row["academic_year"] or "2026-2027",
            },
            "attendance": {
                "total_days": total_days,
                "present_days": present_days,
                "attendance_percentage": attendance_pct,
            },
            "academic_summary": {
                "total_assignments": len(assignments_out),
                "completed_assignments": completed_count,
                "pending_assignments": pending_count,
                "missing_assignments": missing_count,
                "published_reports_count": len(published_feedback),
                "average_percentage": avg_score,
            },
            "assignments": assignments_out,
            "published_feedback": published_feedback,
            "notifications": [dict(n) for n in notif_rows],
            "announcements": [dict(a) for a in ann_rows],
        }

    # ---- Administrator Guardian Verification & Management ----

    def admin_list_guardians(self) -> list[dict[str, Any]]:
        with self._db.read_connection() as conn:
            rows = conn.execute(
                """
                SELECT
                    gp.guardian_user_id,
                    gp.full_name,
                    gp.phone_masked,
                    gp.preferred_language,
                    gp.account_status,
                    gp.created_at,
                    gp.updated_at,
                    (
                        SELECT COUNT(*)
                        FROM guardian_student_relationships r
                        WHERE r.guardian_user_id = gp.guardian_user_id
                          AND r.status = 'verified'
                    ) AS verified_students_count
                FROM guardian_profiles gp
                ORDER BY gp.created_at DESC
                """
            ).fetchall()
        return [dict(r) for r in rows]

    def admin_list_requests(self, status_filter: str | None = None) -> list[dict[str, Any]]:
        with self._db.read_connection() as conn:
            if status_filter and status_filter in VALID_GUARDIAN_STATUSES:
                rows = conn.execute(
                    """
                    SELECT r.*, gp.full_name AS guardian_name, gp.account_status AS guardian_account_status
                    FROM guardian_verification_requests r
                    JOIN guardian_profiles gp ON gp.guardian_user_id = r.guardian_user_id
                    WHERE r.status = ?
                    ORDER BY r.created_at DESC
                    """,
                    (status_filter,),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT r.*, gp.full_name AS guardian_name, gp.account_status AS guardian_account_status
                    FROM guardian_verification_requests r
                    JOIN guardian_profiles gp ON gp.guardian_user_id = r.guardian_user_id
                    ORDER BY r.created_at DESC
                    """
                ).fetchall()
        return [dict(r) for r in rows]

    def admin_decide_request(
        self,
        *,
        request_id: str,
        admin_user_id: str,
        decision: str,
        student_profile_id: str | None = None,
        decision_note: str = "",
        now: datetime | None = None,
    ) -> dict[str, Any]:
        if decision not in VALID_GUARDIAN_STATUSES:
            raise ValueError(f"Invalid decision status: {decision}")

        ts = (now or datetime.now(timezone.utc)).isoformat()
        with self._db.transaction() as conn:
            req = conn.execute(
                "SELECT * FROM guardian_verification_requests WHERE request_id = ?",
                (request_id,),
            ).fetchone()
            if req is None:
                raise RecordNotFoundError("Guardian verification request not found.")

            resolved_student_id = student_profile_id or req["student_profile_id"]
            if decision == "verified" and not resolved_student_id:
                raise ValueError(
                    "A valid student_profile_id is required to approve a guardian linking request."
                )

            conn.execute(
                """
                UPDATE guardian_verification_requests
                SET status = ?, student_profile_id = ?, reviewed_by_admin_id = ?,
                    reviewed_at = ?, admin_decision_note = ?
                WHERE request_id = ?
                """,
                (decision, resolved_student_id, admin_user_id, ts, decision_note.strip(), request_id),
            )

            guardian_uid = str(req["guardian_user_id"])
            if resolved_student_id:
                existing_rel = conn.execute(
                    """
                    SELECT relationship_id FROM guardian_student_relationships
                    WHERE guardian_user_id = ? AND student_profile_id = ?
                    """,
                    (guardian_uid, resolved_student_id),
                ).fetchone()
                if existing_rel is None:
                    conn.execute(
                        """
                        INSERT INTO guardian_student_relationships (
                            relationship_id, guardian_user_id, student_profile_id,
                            relationship_label, status, requested_at,
                            reviewed_by_admin_id, reviewed_at, review_note
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            f"grel_{uuid4().hex[:12]}",
                            guardian_uid,
                            resolved_student_id,
                            req["relationship_label"],
                            decision,
                            req["created_at"],
                            admin_user_id,
                            ts,
                            decision_note.strip(),
                        ),
                    )
                else:
                    conn.execute(
                        """
                        UPDATE guardian_student_relationships
                        SET status = ?, reviewed_by_admin_id = ?, reviewed_at = ?, review_note = ?
                        WHERE relationship_id = ?
                        """,
                        (decision, admin_user_id, ts, decision_note.strip(), existing_rel["relationship_id"]),
                    )

            # Update guardian account status accordingly
            if decision in ("verified", "suspended"):
                conn.execute(
                    """
                    UPDATE guardian_profiles
                    SET account_status = ?, updated_at = ?
                    WHERE guardian_user_id = ?
                    """,
                    (decision, ts, guardian_uid),
                )
            elif decision == "rejected":
                # Keep verified if they already have another verified student link
                other_verified = conn.execute(
                    """
                    SELECT 1 FROM guardian_student_relationships
                    WHERE guardian_user_id = ? AND status = 'verified'
                    LIMIT 1
                    """,
                    (guardian_uid,),
                ).fetchone()
                if other_verified is None:
                    conn.execute(
                        """
                        UPDATE guardian_profiles
                        SET account_status = 'rejected', updated_at = ?
                        WHERE guardian_user_id = ?
                        """,
                        (ts, guardian_uid),
                    )

            updated = conn.execute(
                "SELECT * FROM guardian_verification_requests WHERE request_id = ?",
                (request_id,),
            ).fetchone()
        return dict(updated)

    def admin_set_guardian_status(
        self,
        *,
        guardian_user_id: str,
        status_value: str,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        if status_value not in VALID_GUARDIAN_STATUSES:
            raise ValueError(f"Invalid guardian status: {status_value}")
        ts = (now or datetime.now(timezone.utc)).isoformat()
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM guardian_profiles WHERE guardian_user_id = ?",
                (guardian_user_id,),
            ).fetchone()
            if row is None:
                raise RecordNotFoundError("Guardian profile not found.")
            conn.execute(
                """
                UPDATE guardian_profiles
                SET account_status = ?, updated_at = ?
                WHERE guardian_user_id = ?
                """,
                (status_value, ts, guardian_user_id),
            )
            updated = conn.execute(
                "SELECT * FROM guardian_profiles WHERE guardian_user_id = ?",
                (guardian_user_id,),
            ).fetchone()
        return dict(updated)

    def create_announcement(
        self,
        *,
        admin_user_id: str,
        title: str,
        body: str,
        audience: str = "all",
        now: datetime | None = None,
    ) -> dict[str, Any]:
        ts = (now or datetime.now(timezone.utc)).isoformat()
        ann_id = f"ann_{uuid4().hex[:12]}"
        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO school_announcements (
                    announcement_id, title, body, audience, created_by_admin_id, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (ann_id, title.strip(), body.strip(), audience.strip() or "all", admin_user_id, ts),
            )
            row = conn.execute(
                "SELECT * FROM school_announcements WHERE announcement_id = ?",
                (ann_id,),
            ).fetchone()
        return dict(row)

    def list_announcements(self) -> list[dict[str, Any]]:
        with self._db.read_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM school_announcements ORDER BY created_at DESC LIMIT 30"
            ).fetchall()
        return [dict(r) for r in rows]
