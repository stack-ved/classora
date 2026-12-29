"""Efficient SQLite tracking and progress analytics repository for NyayaMath AI.

All counts are derived directly from authorized database records.
- Clearly separates unsubmitted assignments (`not_submitted`) from OCR/evaluation states.
- Respects post-publication enrollment eligibility (`enrolled_at <= published_at`).
- Enforces strict teacher ownership and student privacy boundaries.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.domain import DomainRuleViolationError, SubmissionStatus
from app.persistence.database import (
    DatabaseManager,
    RecordNotFoundError,
    parse_db_datetime,
    parse_db_json,
    parse_optional_db_datetime,
)

_AWAITING_OCR_STATUSES = {
    SubmissionStatus.SUBMITTED.value,
    SubmissionStatus.PROCESSING.value,
}
_AWAITING_REVIEW_STATUSES = {
    SubmissionStatus.READY_FOR_TEACHER_REVIEW.value,
    SubmissionStatus.NEEDS_MANUAL_TRANSCRIPTION.value,
    SubmissionStatus.EVALUATION_UNAVAILABLE.value,
    SubmissionStatus.REVIEW_IN_PROGRESS.value,
}


def _derive_ocr_eval_label(status: str | None) -> str:
    if status is None:
        return "not_submitted"
    if status in _AWAITING_OCR_STATUSES:
        return "processing"
    if status == SubmissionStatus.NEEDS_MANUAL_TRANSCRIPTION.value:
        return "needs_manual_transcription"
    if status == SubmissionStatus.EVALUATION_UNAVAILABLE.value:
        return "evaluation_unavailable"
    return "ready"


def _derive_review_label(
    status: str | None,
    is_approved: int | None,
    is_released: int | None,
) -> str:
    if status is None:
        return "not_submitted"
    if status == SubmissionStatus.RELEASED.value or is_released:
        return "released"
    if status == SubmissionStatus.REVIEWED.value:
        return "approved" if is_approved else "reviewed"
    if status == SubmissionStatus.REVIEW_IN_PROGRESS.value:
        return "in_progress"
    return "pending"


def _extract_provisional_marks(provisional_json: Any) -> float | None:
    if not provisional_json:
        return None
    try:
        parsed = parse_db_json(provisional_json)
        val = parsed.get("provisional_awarded_marks")
        return float(val) if val is not None else None
    except (ValueError, TypeError, AttributeError):
        return None


class TrackingRepository:
    """Read-only aggregate tracking queries for teachers and students."""

    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    def get_classroom_overview(
        self,
        classroom_id: str,
        *,
        teacher_id: str,
    ) -> dict[str, Any]:
        """Compute classroom-level and assignment-wise tracking metrics for owning teacher."""
        with self._db.read_connection() as conn:
            cls_row = conn.execute(
                "SELECT * FROM classrooms WHERE classroom_id = ?",
                (classroom_id,),
            ).fetchone()
            if cls_row is None:
                raise RecordNotFoundError(f"Classroom '{classroom_id}' not found.")
            if cls_row["teacher_id"] != teacher_id:
                raise DomainRuleViolationError(
                    "classroom_owner_mismatch",
                    "Not authorized to view analytics for another teacher's classroom.",
                )

            member_rows = conn.execute(
                """
                SELECT p.actor_id, m.enrolled_at
                FROM classroom_memberships m
                JOIN student_profiles p ON p.profile_id = m.student_profile_id
                WHERE m.classroom_id = ? AND m.status = 'active'
                """,
                (classroom_id,),
            ).fetchall()
            total_enrolled = len(member_rows)

            assign_rows = conn.execute(
                """
                SELECT assignment_id, title, status, due_at, published_at,
                       total_max_marks, allow_late_submissions
                FROM assignments
                WHERE classroom_id = ?
                ORDER BY created_at DESC, assignment_id ASC
                """,
                (classroom_id,),
            ).fetchall()

            sub_rows = conn.execute(
                """
                SELECT s.assignment_id, s.student_id, s.status, s.is_late
                FROM submissions s
                JOIN assignments a ON a.assignment_id = s.assignment_id
                WHERE a.classroom_id = ?
                """,
                (classroom_id,),
            ).fetchall()

        subs_by_assignment: dict[str, list[Any]] = {}
        for sr in sub_rows:
            subs_by_assignment.setdefault(sr["assignment_id"], []).append(sr)

        total_published = 0
        total_submissions = 0
        total_pending = 0
        total_late = 0
        total_awaiting_ocr = 0
        total_awaiting_review = 0
        total_reviewed_unreleased = 0
        total_released = 0

        assignment_summaries: list[dict[str, Any]] = []

        for ar in assign_rows:
            a_id = ar["assignment_id"]
            a_status = ar["status"]
            pub_at = ar["published_at"]
            a_subs = subs_by_assignment.get(a_id, [])
            submitted_actors = {r["student_id"] for r in a_subs}

            if a_status in ("open", "closed"):
                total_published += 1

            # Eligible students: enrolled at/before publication (or already submitted)
            if a_status == "draft":
                eligible_count = 0
            else:
                eligible_actors = {
                    mr["actor_id"]
                    for mr in member_rows
                    if pub_at is None or mr["enrolled_at"] <= pub_at
                }
                eligible_actors |= submitted_actors
                eligible_count = len(eligible_actors)

            submitted_count = len(a_subs)
            pending_count = max(0, eligible_count - submitted_count)
            late_count = sum(1 for r in a_subs if r["is_late"])
            awaiting_ocr_count = sum(
                1 for r in a_subs if r["status"] in _AWAITING_OCR_STATUSES
            )
            awaiting_review_count = sum(
                1 for r in a_subs if r["status"] in _AWAITING_REVIEW_STATUSES
            )
            reviewed_unreleased_count = sum(
                1 for r in a_subs if r["status"] == SubmissionStatus.REVIEWED.value
            )
            released_count = sum(
                1 for r in a_subs if r["status"] == SubmissionStatus.RELEASED.value
            )

            total_submissions += submitted_count
            total_pending += pending_count
            total_late += late_count
            total_awaiting_ocr += awaiting_ocr_count
            total_awaiting_review += awaiting_review_count
            total_reviewed_unreleased += reviewed_unreleased_count
            total_released += released_count

            assignment_summaries.append(
                {
                    "assignment_id": a_id,
                    "title": ar["title"],
                    "status": a_status,
                    "due_at": parse_optional_db_datetime(ar["due_at"]),
                    "published_at": parse_optional_db_datetime(pub_at),
                    "total_max_marks": float(ar["total_max_marks"]),
                    "allow_late_submissions": bool(ar["allow_late_submissions"]),
                    "eligible_students": eligible_count,
                    "submitted_count": submitted_count,
                    "pending_count": pending_count,
                    "late_count": late_count,
                    "awaiting_ocr_count": awaiting_ocr_count,
                    "awaiting_review_count": awaiting_review_count,
                    "reviewed_not_released_count": reviewed_unreleased_count,
                    "released_count": released_count,
                }
            )

        return {
            "classroom_id": classroom_id,
            "classroom_name": cls_row["name"],
            "subject": cls_row["subject"],
            "grade_level": cls_row["grade_level"],
            "total_enrolled_students": total_enrolled,
            "total_published_assignments": total_published,
            "total_submissions": total_submissions,
            "pending_submissions": total_pending,
            "late_submissions": total_late,
            "awaiting_ocr_or_evaluation": total_awaiting_ocr,
            "awaiting_teacher_review": total_awaiting_review,
            "reviewed_not_released": total_reviewed_unreleased,
            "released_results": total_released,
            "assignments": assignment_summaries,
        }

    def get_assignment_tracking(
        self,
        assignment_id: str,
        *,
        teacher_id: str,
        search: str | None = None,
        status_filter: str | None = None,
        timeliness: str | None = None,
        sort_order: str = "desc",
    ) -> dict[str, Any]:
        """Return per-student submission tracking rows for an assignment owned by `teacher_id`."""
        with self._db.read_connection() as conn:
            a_row = conn.execute(
                "SELECT * FROM assignments WHERE assignment_id = ?",
                (assignment_id,),
            ).fetchone()
            if a_row is None:
                raise RecordNotFoundError(f"Assignment '{assignment_id}' not found.")
            if a_row["teacher_id"] != teacher_id:
                raise DomainRuleViolationError(
                    "classroom_owner_mismatch",
                    "Not authorized to track submissions for another teacher's assignment.",
                )

            classroom_id = a_row["classroom_id"]
            classroom_name: str | None = None
            pub_at = a_row["published_at"]

            # Load submissions + teacher reviews in a single joined query
            sub_rows = conn.execute(
                """
                SELECT
                    s.submission_id,
                    s.student_id,
                    s.submitted_at,
                    s.status,
                    s.is_late,
                    s.provisional_evaluation_json,
                    tr.confirmed_total_marks,
                    tr.is_approved,
                    tr.is_released,
                    p.profile_id,
                    p.student_code,
                    p.display_name
                FROM submissions s
                LEFT JOIN teacher_reviews tr ON tr.submission_id = s.submission_id
                LEFT JOIN student_profiles p ON p.actor_id = s.student_id
                WHERE s.assignment_id = ?
                """,
                (assignment_id,),
            ).fetchall()
            subs_by_actor = {r["student_id"]: r for r in sub_rows}

            eligible_students: list[dict[str, Any]] = []
            seen_actors: set[str] = set()

            if classroom_id is not None:
                cls_row = conn.execute(
                    "SELECT name FROM classrooms WHERE classroom_id = ?",
                    (classroom_id,),
                ).fetchone()
                classroom_name = cls_row["name"] if cls_row else None

                member_rows = conn.execute(
                    """
                    SELECT p.profile_id, p.actor_id, p.student_code, p.display_name, m.enrolled_at
                    FROM classroom_memberships m
                    JOIN student_profiles p ON p.profile_id = m.student_profile_id
                    WHERE m.classroom_id = ? AND m.status = 'active'
                    ORDER BY p.display_name ASC
                    """,
                    (classroom_id,),
                ).fetchall()
                for mr in member_rows:
                    actor_id = mr["actor_id"]
                    if pub_at is None or mr["enrolled_at"] <= pub_at or actor_id in subs_by_actor:
                        seen_actors.add(actor_id)
                        eligible_students.append(
                            {
                                "profile_id": mr["profile_id"],
                                "actor_id": actor_id,
                                "student_code": mr["student_code"],
                                "student_name": mr["display_name"],
                            }
                        )

            # Include any submitters not already in eligible_students (e.g. non-classroom assignments)
            for actor_id, sr in subs_by_actor.items():
                if actor_id not in seen_actors:
                    seen_actors.add(actor_id)
                    eligible_students.append(
                        {
                            "profile_id": sr["profile_id"],
                            "actor_id": actor_id,
                            "student_code": sr["student_code"],
                            "student_name": sr["display_name"] or actor_id,
                        }
                    )

        rows: list[dict[str, Any]] = []
        for stu in eligible_students:
            sr = subs_by_actor.get(stu["actor_id"])
            if sr is None:
                row_item = {
                    "student_profile_id": stu["profile_id"],
                    "student_actor_id": stu["actor_id"],
                    "student_name": stu["student_name"],
                    "student_code": stu["student_code"],
                    "submission_id": None,
                    "tracking_status": "not_submitted",
                    "submitted_at": None,
                    "timeliness": "not_submitted",
                    "ocr_evaluation_status": "not_submitted",
                    "teacher_review_status": "not_submitted",
                    "is_released": False,
                    "provisional_marks": None,
                    "confirmed_marks": None,
                    "max_marks": float(a_row["total_max_marks"]),
                }
            else:
                st = sr["status"]
                row_item = {
                    "student_profile_id": stu["profile_id"],
                    "student_actor_id": stu["actor_id"],
                    "student_name": stu["student_name"],
                    "student_code": stu["student_code"],
                    "submission_id": sr["submission_id"],
                    "tracking_status": st,
                    "submitted_at": parse_db_datetime(sr["submitted_at"]),
                    "timeliness": "late" if sr["is_late"] else "on_time",
                    "ocr_evaluation_status": _derive_ocr_eval_label(st),
                    "teacher_review_status": _derive_review_label(
                        st, sr["is_approved"], sr["is_released"]
                    ),
                    "is_released": st == SubmissionStatus.RELEASED.value,
                    "provisional_marks": _extract_provisional_marks(
                        sr["provisional_evaluation_json"]
                    ),
                    "confirmed_marks": (
                        float(sr["confirmed_total_marks"])
                        if sr["confirmed_total_marks"] is not None
                        else None
                    ),
                    "max_marks": float(a_row["total_max_marks"]),
                }
            rows.append(row_item)

        # Compute unfiltered summary metrics first
        submitted_count = sum(1 for r in rows if r["submission_id"] is not None)
        pending_count = sum(1 for r in rows if r["submission_id"] is None)
        late_count = sum(1 for r in rows if r["timeliness"] == "late")
        awaiting_review_count = sum(
            1 for r in rows if r["tracking_status"] in _AWAITING_REVIEW_STATUSES
        )
        released_count = sum(1 for r in rows if r["is_released"])

        # Apply search & filters
        filtered = rows
        if search and search.strip():
            q = search.strip().lower()
            filtered = [
                r
                for r in filtered
                if q in r["student_name"].lower()
                or (r["student_code"] and q in r["student_code"].lower())
                or q in r["student_actor_id"].lower()
            ]
        if status_filter and status_filter.strip():
            sf = status_filter.strip().lower()
            filtered = [r for r in filtered if r["tracking_status"] == sf]
        if timeliness and timeliness.strip():
            tf = timeliness.strip().lower()
            filtered = [r for r in filtered if r["timeliness"] == tf]

        # Sort by submission time (unsubmitted always placed at the end)
        reverse = sort_order.lower() != "asc"
        submitted_rows = [r for r in filtered if r["submitted_at"] is not None]
        unsubmitted_rows = [r for r in filtered if r["submitted_at"] is None]
        submitted_rows.sort(key=lambda r: r["submitted_at"], reverse=reverse)
        unsubmitted_rows.sort(key=lambda r: r["student_name"].lower())
        ordered = submitted_rows + unsubmitted_rows

        return {
            "assignment_id": assignment_id,
            "title": a_row["title"],
            "classroom_id": classroom_id,
            "classroom_name": classroom_name,
            "status": a_row["status"],
            "due_at": parse_optional_db_datetime(a_row["due_at"]),
            "due_timezone": a_row["due_timezone"] or "Asia/Kathmandu",
            "allow_late_submissions": bool(a_row["allow_late_submissions"]),
            "total_max_marks": float(a_row["total_max_marks"]),
            "eligible_students": len(rows),
            "submitted_count": submitted_count,
            "pending_count": pending_count,
            "late_count": late_count,
            "awaiting_review_count": awaiting_review_count,
            "released_count": released_count,
            "items": ordered,
        }

    def get_teacher_student_progress(
        self,
        student_profile_id: str,
        *,
        teacher_id: str,
    ) -> dict[str, Any]:
        """Return a student's progress strictly scoped to classrooms owned by `teacher_id`."""
        with self._db.read_connection() as conn:
            p_row = conn.execute(
                "SELECT * FROM student_profiles WHERE profile_id = ?",
                (student_profile_id,),
            ).fetchone()
            if p_row is None:
                raise RecordNotFoundError(f"Student profile '{student_profile_id}' not found.")

            # Find classrooms owned by teacher_id in which this student is actively enrolled
            cls_rows = conn.execute(
                """
                SELECT c.classroom_id, c.name, c.subject, c.grade_level, m.enrolled_at
                FROM classroom_memberships m
                JOIN classrooms c ON c.classroom_id = m.classroom_id
                WHERE m.student_profile_id = ?
                  AND m.status = 'active'
                  AND c.teacher_id = ?
                ORDER BY c.name ASC
                """,
                (student_profile_id, teacher_id),
            ).fetchall()
            if not cls_rows:
                raise DomainRuleViolationError(
                    "classroom_owner_mismatch",
                    "Not authorized to view progress for a student outside your classrooms.",
                )

            enrolled_map = {r["classroom_id"]: r for r in cls_rows}
            cls_ids = list(enrolled_map.keys())
            placeholders = ",".join("?" for _ in cls_ids)

            assign_rows = conn.execute(
                f"""
                SELECT a.assignment_id, a.classroom_id, a.title, a.status,
                       a.due_at, a.published_at, a.total_max_marks
                FROM assignments a
                WHERE a.classroom_id IN ({placeholders})
                  AND a.status IN ('open', 'closed')
                ORDER BY a.created_at DESC, a.assignment_id ASC
                """,
                tuple(cls_ids),
            ).fetchall()

            sub_rows = conn.execute(
                f"""
                SELECT s.assignment_id, s.submission_id, s.submitted_at, s.status,
                       s.is_late, tr.confirmed_total_marks
                FROM submissions s
                LEFT JOIN teacher_reviews tr ON tr.submission_id = s.submission_id
                JOIN assignments a ON a.assignment_id = s.assignment_id
                WHERE s.student_id = ? AND a.classroom_id IN ({placeholders})
                """,
                (p_row["actor_id"], *cls_ids),
            ).fetchall()
            subs_by_assign = {r["assignment_id"]: r for r in sub_rows}

        history: list[dict[str, Any]] = []
        for ar in assign_rows:
            cid = ar["classroom_id"]
            cls_info = enrolled_map[cid]
            sub = subs_by_assign.get(ar["assignment_id"])
            # Exclude assignments published before student enrolled unless already submitted
            if (
                sub is None
                and ar["published_at"] is not None
                and cls_info["enrolled_at"] > ar["published_at"]
            ):
                continue

            history.append(
                {
                    "assignment_id": ar["assignment_id"],
                    "assignment_title": ar["title"],
                    "classroom_id": cid,
                    "classroom_name": cls_info["name"],
                    "due_at": parse_optional_db_datetime(ar["due_at"]),
                    "submission_id": sub["submission_id"] if sub else None,
                    "tracking_status": sub["status"] if sub else "not_submitted",
                    "submitted_at": (
                        parse_db_datetime(sub["submitted_at"]) if sub else None
                    ),
                    "is_late": bool(sub["is_late"]) if sub else False,
                    "is_released": (
                        sub["status"] == SubmissionStatus.RELEASED.value if sub else False
                    ),
                    "confirmed_marks": (
                        float(sub["confirmed_total_marks"])
                        if sub and sub["confirmed_total_marks"] is not None
                        else None
                    ),
                    "max_marks": float(ar["total_max_marks"]),
                }
            )

        submitted_count = sum(1 for h in history if h["submission_id"] is not None)
        pending_count = sum(1 for h in history if h["submission_id"] is None)
        late_count = sum(1 for h in history if h["is_late"])
        reviewed_count = sum(
            1
            for h in history
            if h["tracking_status"]
            in (SubmissionStatus.REVIEWED.value, SubmissionStatus.RELEASED.value)
        )
        released_count = sum(1 for h in history if h["is_released"])

        return {
            "student_profile_id": p_row["profile_id"],
            "student_actor_id": p_row["actor_id"],
            "student_code": p_row["student_code"],
            "student_name": p_row["display_name"],
            "enrolled_classrooms": [
                {
                    "classroom_id": r["classroom_id"],
                    "name": r["name"],
                    "subject": r["subject"],
                    "grade_level": r["grade_level"],
                }
                for r in cls_rows
            ],
            "total_eligible_assignments": len(history),
            "submitted_assignments": submitted_count,
            "pending_assignments": pending_count,
            "late_submissions": late_count,
            "reviewed_assignments": reviewed_count,
            "released_results": released_count,
            "history": history,
        }

    def get_student_self_progress(self, student_actor_id: str) -> dict[str, Any]:
        """Compute student-safe dashboard summary counts (zero provisional/unreleased marks)."""
        with self._db.read_connection() as conn:
            cls_count = conn.execute(
                """
                SELECT COUNT(*) AS cnt
                FROM classroom_memberships m
                JOIN student_profiles p ON p.profile_id = m.student_profile_id
                WHERE p.actor_id = ? AND m.status = 'active'
                """,
                (student_actor_id,),
            ).fetchone()["cnt"]

            visible_assign_rows = conn.execute(
                """
                SELECT a.assignment_id
                FROM assignments a
                WHERE a.status = 'open'
                  AND (
                    a.classroom_id IS NULL
                    OR EXISTS (
                        SELECT 1
                        FROM classroom_memberships m
                        JOIN student_profiles p ON p.profile_id = m.student_profile_id
                        WHERE m.classroom_id = a.classroom_id
                          AND p.actor_id = ?
                          AND m.status = 'active'
                          AND (a.published_at IS NULL OR m.enrolled_at <= a.published_at)
                    )
                    OR EXISTS (
                        SELECT 1 FROM submissions s
                        WHERE s.assignment_id = a.assignment_id AND s.student_id = ?
                    )
                  )
                """,
                (student_actor_id, student_actor_id),
            ).fetchall()
            visible_ids = {r["assignment_id"] for r in visible_assign_rows}

            sub_rows = conn.execute(
                """
                SELECT assignment_id, status, is_late
                FROM submissions
                WHERE student_id = ?
                """,
                (student_actor_id,),
            ).fetchall()

        submitted_ids = {r["assignment_id"] for r in sub_rows}
        pending_assignments = len(visible_ids - submitted_ids)
        late_submissions = sum(1 for r in sub_rows if r["is_late"])
        awaiting_review = sum(
            1
            for r in sub_rows
            if r["status"] != SubmissionStatus.RELEASED.value
        )
        released_results = sum(
            1 for r in sub_rows if r["status"] == SubmissionStatus.RELEASED.value
        )

        return {
            "enrolled_classrooms": int(cls_count),
            "available_assignments": len(visible_ids),
            "submitted_assignments": len(sub_rows),
            "pending_assignments": pending_assignments,
            "late_submissions": late_submissions,
            "awaiting_teacher_review": awaiting_review,
            "released_results": released_results,
        }

    def get_teacher_workbench(
        self,
        teacher_id: str,
        *,
        search: str | None = None,
        classroom_id: str | None = None,
        status_filter: str | None = None,
        review_status: str | None = None,
        sort_by: str = "newest",
    ) -> dict[str, Any]:
        """Aggregate unified teacher workbench stats, upcoming deadlines, and submission inbox."""
        now = datetime.now(timezone.utc)
        with self._db.read_connection() as conn:
            assign_rows = conn.execute(
                """
                SELECT a.assignment_id, a.title, a.classroom_id, a.status,
                       a.due_at, a.published_at, a.total_max_marks,
                       c.name AS classroom_name
                FROM assignments a
                LEFT JOIN classrooms c ON c.classroom_id = a.classroom_id
                WHERE a.teacher_id = ?
                ORDER BY a.created_at DESC, a.assignment_id ASC
                """,
                (teacher_id,),
            ).fetchall()

            member_rows = conn.execute(
                """
                SELECT m.classroom_id, p.actor_id, m.enrolled_at
                FROM classroom_memberships m
                JOIN classrooms c ON c.classroom_id = m.classroom_id
                JOIN student_profiles p ON p.profile_id = m.student_profile_id
                WHERE c.teacher_id = ? AND m.status = 'active'
                """,
                (teacher_id,),
            ).fetchall()

            sub_rows = conn.execute(
                """
                SELECT
                    s.submission_id,
                    s.assignment_id,
                    s.student_id,
                    s.submitted_at,
                    s.status,
                    s.is_late,
                    s.provisional_evaluation_json,
                    a.title AS assignment_title,
                    a.classroom_id,
                    a.total_max_marks,
                    c.name AS classroom_name,
                    p.profile_id AS student_profile_id,
                    p.student_code,
                    p.display_name AS student_name,
                    tr.confirmed_total_marks,
                    tr.is_approved,
                    tr.is_released
                FROM submissions s
                JOIN assignments a ON a.assignment_id = s.assignment_id
                LEFT JOIN classrooms c ON c.classroom_id = a.classroom_id
                LEFT JOIN student_profiles p ON p.actor_id = s.student_id
                LEFT JOIN teacher_reviews tr ON tr.submission_id = s.submission_id
                WHERE a.teacher_id = ?
                ORDER BY s.submitted_at DESC, s.submission_id ASC
                """,
                (teacher_id,),
            ).fetchall()

        members_by_cls: dict[str, list[Any]] = {}
        for mr in member_rows:
            members_by_cls.setdefault(mr["classroom_id"], []).append(mr)

        subs_by_assign: dict[str, list[Any]] = {}
        for sr in sub_rows:
            subs_by_assign.setdefault(sr["assignment_id"], []).append(sr)

        pending_total = 0
        upcoming_deadlines: list[dict[str, Any]] = []

        for ar in assign_rows:
            aid = ar["assignment_id"]
            cid = ar["classroom_id"]
            a_subs = subs_by_assign.get(aid, [])
            submitted_actors = {r["student_id"] for r in a_subs}
            if cid is not None and ar["status"] != "draft":
                eligible = {
                    mr["actor_id"]
                    for mr in members_by_cls.get(cid, [])
                    if ar["published_at"] is None or mr["enrolled_at"] <= ar["published_at"]
                }
                eligible |= submitted_actors
                pending_for_assign = max(0, len(eligible) - len(a_subs))
            else:
                pending_for_assign = 0

            pending_total += pending_for_assign

            if ar["status"] == "open" and ar["due_at"]:
                due_dt = parse_db_datetime(ar["due_at"])
                if due_dt >= now:
                    upcoming_deadlines.append(
                        {
                            "assignment_id": aid,
                            "title": ar["title"],
                            "classroom_id": cid,
                            "classroom_name": ar["classroom_name"],
                            "due_at": due_dt,
                            "submitted_count": len(a_subs),
                            "pending_count": pending_for_assign,
                        }
                    )

        upcoming_deadlines.sort(key=lambda item: item["due_at"])

        inbox_all: list[dict[str, Any]] = []
        for sr in sub_rows:
            st = sr["status"]
            inbox_all.append(
                {
                    "submission_id": sr["submission_id"],
                    "student_profile_id": sr["student_profile_id"],
                    "student_actor_id": sr["student_id"],
                    "student_name": sr["student_name"] or sr["student_id"],
                    "student_code": sr["student_code"],
                    "assignment_id": sr["assignment_id"],
                    "assignment_title": sr["assignment_title"],
                    "classroom_id": sr["classroom_id"],
                    "classroom_name": sr["classroom_name"],
                    "submitted_at": parse_db_datetime(sr["submitted_at"]),
                    "is_late": bool(sr["is_late"]),
                    "evaluation_status": st,
                    "ocr_status": _derive_ocr_eval_label(st),
                    "review_status": _derive_review_label(
                        st, sr["is_approved"], sr["is_released"]
                    ),
                    "provisional_marks": _extract_provisional_marks(
                        sr["provisional_evaluation_json"]
                    ),
                    "confirmed_marks": (
                        float(sr["confirmed_total_marks"])
                        if sr["confirmed_total_marks"] is not None
                        else None
                    ),
                    "max_marks": float(sr["total_max_marks"]),
                }
            )

        awaiting_review_count = sum(
            1 for item in inbox_all if item["evaluation_status"] in _AWAITING_REVIEW_STATUSES
        )
        evaluated_count = sum(
            1
            for item in inbox_all
            if item["evaluation_status"]
            in (SubmissionStatus.REVIEWED.value, SubmissionStatus.RELEASED.value)
        )
        recently_returned_count = sum(
            1 for item in inbox_all if item["evaluation_status"] == SubmissionStatus.RELEASED.value
        )

        # Apply inbox filters
        filtered = inbox_all
        if search and search.strip():
            q = search.strip().lower()
            filtered = [
                item
                for item in filtered
                if q in item["student_name"].lower()
                or (item["student_code"] and q in item["student_code"].lower())
                or q in item["assignment_title"].lower()
            ]
        if classroom_id and classroom_id.strip():
            filtered = [item for item in filtered if item["classroom_id"] == classroom_id.strip()]
        if status_filter and status_filter.strip():
            filtered = [
                item for item in filtered if item["evaluation_status"] == status_filter.strip()
            ]
        if review_status and review_status.strip():
            filtered = [
                item for item in filtered if item["review_status"] == review_status.strip()
            ]

        if sort_by == "oldest":
            filtered.sort(key=lambda item: item["submitted_at"])
        elif sort_by == "student":
            filtered.sort(key=lambda item: item["student_name"].lower())
        else:
            filtered.sort(key=lambda item: item["submitted_at"], reverse=True)

        return {
            "total_assignments": len(assign_rows),
            "pending_submissions": pending_total,
            "awaiting_teacher_review": awaiting_review_count,
            "evaluated_submissions": evaluated_count,
            "recently_returned": recently_returned_count,
            "upcoming_deadlines": upcoming_deadlines[:6],
            "inbox": filtered,
            "inbox_total": len(filtered),
        }
