"""Teacher Daily Desk repository: timetable, attendance, lesson progress, explainable
student attention signals, private notes, follow-up actions, overview, and daily summary.

Design principles:
- Strictly teacher-owned and classroom-scoped (zero cross-teacher/cross-classroom leakage).
- Portable across SQLite and PostgreSQL 17.
- Uses Nepal local time (`Asia/Kathmandu`, UTC+05:45) consistently for daily scheduling.
- Missing attendance records remain `None` (never treated as `'absent'`).
- Student attention signals are 100% evidence-backed with non-stigmatizing phrasing.
- Transparent deterministic prioritization rules (no arbitrary AI urgency scores).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import re
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.domain.models import DomainRuleViolationError
from app.persistence.database import (
    DBConnectionAdapter,
    DatabaseManager,
    RecordNotFoundError,
    parse_db_bool,
    parse_db_datetime,
    parse_db_json,
    parse_optional_db_datetime,
)
from app.persistence.portfolio_repository import _write_audit_log
from app.persistence.tracking_repository import TrackingRepository

try:
    NEPAL_TZ = ZoneInfo("Asia/Kathmandu")
except ZoneInfoNotFoundError:
    NEPAL_TZ = timezone(timedelta(hours=5, minutes=45))  # type: ignore[assignment]

_TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

WEEKDAY_NAMES = [
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
]


def nepal_today_str() -> str:
    return datetime.now(NEPAL_TZ).date().isoformat()


def _validate_date_str(raw: str, field_name: str = "date") -> str:
    cleaned = (raw or "").strip()
    if not _DATE_RE.fullmatch(cleaned):
        raise DomainRuleViolationError(
            "invalid_date_format",
            f"{field_name} must be in YYYY-MM-DD format.",
        )
    try:
        date.fromisoformat(cleaned)
    except ValueError as exc:
        raise DomainRuleViolationError(
            "invalid_date_value",
            f"{field_name} is not a valid calendar date.",
        ) from exc
    return cleaned


def _validate_time_range(start_time: str, end_time: str) -> tuple[str, str]:
    s = (start_time or "").strip()
    e = (end_time or "").strip()
    if not _TIME_RE.fullmatch(s) or not _TIME_RE.fullmatch(e):
        raise DomainRuleViolationError(
            "invalid_time_format",
            "Start and end times must be in 24-hour HH:MM format.",
        )
    if s >= e:
        raise DomainRuleViolationError(
            "invalid_time_range",
            "End time must be strictly after start time.",
        )
    return s, e


def _assert_teacher_owns_classroom(
    conn: DBConnectionAdapter,
    classroom_id: str,
    teacher_id: str,
) -> Any:
    row = conn.execute(
        "SELECT * FROM classrooms WHERE classroom_id = ?",
        (classroom_id,),
    ).fetchone()
    if row is None:
        raise RecordNotFoundError(f"Classroom '{classroom_id}' not found.")
    if row["teacher_id"] != teacher_id:
        raise DomainRuleViolationError(
            "classroom_owner_mismatch",
            "Only the owning teacher may access or modify this classroom's records.",
        )
    return row


class DailyDeskRepository:
    """Unified persistence layer for Phase 1 Teacher Daily Desk."""

    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    # ------------------------------------------------------------------
    # B. Teacher Timetable (Daily & Weekly, Overlap-Checked)
    # ------------------------------------------------------------------

    def list_timetable(
        self,
        teacher_id: str,
        *,
        day_of_week: int | None = None,
    ) -> list[dict[str, Any]]:
        clauses = ["t.teacher_id = ?"]
        params: list[Any] = [teacher_id]
        if day_of_week is not None:
            clauses.append("t.day_of_week = ?")
            params.append(day_of_week)

        with self._db.read_connection() as conn:
            rows = conn.execute(
                f"""
                SELECT
                    t.*,
                    c.name AS classroom_name,
                    (
                        SELECT COUNT(*)
                        FROM classroom_memberships m
                        WHERE m.classroom_id = t.classroom_id AND m.status = 'active'
                    ) AS enrolled_count
                FROM teacher_timetable_entries t
                JOIN classrooms c ON c.classroom_id = t.classroom_id
                WHERE {' AND '.join(clauses)}
                ORDER BY t.day_of_week ASC, t.start_time ASC
                """,
                tuple(params),
            ).fetchall()
        return [self._row_to_timetable(r) for r in rows]

    def create_timetable_entry(
        self,
        *,
        teacher_id: str,
        classroom_id: str,
        day_of_week: int,
        start_time: str,
        end_time: str,
        subject: str | None = None,
        grade_level: str | None = None,
        room: str = "",
        lesson_topic: str = "",
        status: str = "scheduled",
        now: datetime | None = None,
    ) -> dict[str, Any]:
        if day_of_week < 0 or day_of_week > 6:
            raise DomainRuleViolationError("invalid_day_of_week", "day_of_week must be 0 (Mon) through 6 (Sun).")
        s_time, e_time = _validate_time_range(start_time, end_time)
        ts = now or datetime.now(timezone.utc)
        entry_id = f"tt_{uuid4().hex[:12]}"

        with self._db.transaction() as conn:
            cls_row = _assert_teacher_owns_classroom(conn, classroom_id, teacher_id)
            if status != "cancelled":
                conflict = conn.execute(
                    """
                    SELECT entry_id, start_time, end_time
                    FROM teacher_timetable_entries
                    WHERE teacher_id = ? AND day_of_week = ? AND status != 'cancelled'
                      AND start_time < ? AND end_time > ?
                    LIMIT 1
                    """,
                    (teacher_id, day_of_week, e_time, s_time),
                ).fetchone()
                if conflict is not None:
                    raise DomainRuleViolationError(
                        "timetable_conflict",
                        f"Schedule overlaps with an existing {WEEKDAY_NAMES[day_of_week]} class "
                        f"({conflict['start_time']}–{conflict['end_time']}).",
                    )

            eff_subject = (subject or cls_row["subject"] or "Mathematics").strip()
            eff_grade = (grade_level or cls_row["grade_level"] or "").strip()
            conn.execute(
                """
                INSERT INTO teacher_timetable_entries (
                    entry_id, teacher_id, classroom_id, subject, grade_level,
                    day_of_week, start_time, end_time, room, lesson_topic,
                    status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    entry_id,
                    teacher_id,
                    classroom_id,
                    eff_subject,
                    eff_grade,
                    day_of_week,
                    s_time,
                    e_time,
                    room.strip()[:80],
                    lesson_topic.strip()[:200],
                    status,
                    ts.isoformat(),
                    ts.isoformat(),
                ),
            )
            row = conn.execute(
                """
                SELECT t.*, c.name AS classroom_name,
                       (SELECT COUNT(*) FROM classroom_memberships m
                        WHERE m.classroom_id = t.classroom_id AND m.status = 'active') AS enrolled_count
                FROM teacher_timetable_entries t
                JOIN classrooms c ON c.classroom_id = t.classroom_id
                WHERE t.entry_id = ?
                """,
                (entry_id,),
            ).fetchone()
            assert row is not None
            return self._row_to_timetable(row)

    def update_timetable_entry(
        self,
        entry_id: str,
        *,
        teacher_id: str,
        day_of_week: int | None = None,
        start_time: str | None = None,
        end_time: str | None = None,
        room: str | None = None,
        lesson_topic: str | None = None,
        status: str | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        ts = now or datetime.now(timezone.utc)
        with self._db.transaction() as conn:
            existing = conn.execute(
                "SELECT * FROM teacher_timetable_entries WHERE entry_id = ?",
                (entry_id,),
            ).fetchone()
            if existing is None:
                raise RecordNotFoundError(f"Timetable entry '{entry_id}' not found.")
            if existing["teacher_id"] != teacher_id:
                raise DomainRuleViolationError(
                    "classroom_owner_mismatch",
                    "Not authorized to modify another teacher's timetable entry.",
                )

            new_day = day_of_week if day_of_week is not None else int(existing["day_of_week"])
            new_start, new_end = _validate_time_range(
                start_time if start_time is not None else existing["start_time"],
                end_time if end_time is not None else existing["end_time"],
            )
            new_status = status if status is not None else existing["status"]
            if new_status != "cancelled":
                conflict = conn.execute(
                    """
                    SELECT entry_id, start_time, end_time
                    FROM teacher_timetable_entries
                    WHERE teacher_id = ? AND day_of_week = ? AND status != 'cancelled'
                      AND entry_id != ? AND start_time < ? AND end_time > ?
                    LIMIT 1
                    """,
                    (teacher_id, new_day, entry_id, new_end, new_start),
                ).fetchone()
                if conflict is not None:
                    raise DomainRuleViolationError(
                        "timetable_conflict",
                        f"Schedule overlaps with an existing {WEEKDAY_NAMES[new_day]} class "
                        f"({conflict['start_time']}–{conflict['end_time']}).",
                    )

            conn.execute(
                """
                UPDATE teacher_timetable_entries
                SET day_of_week = ?, start_time = ?, end_time = ?,
                    room = ?, lesson_topic = ?, status = ?, updated_at = ?
                WHERE entry_id = ?
                """,
                (
                    new_day,
                    new_start,
                    new_end,
                    room.strip()[:80] if room is not None else existing["room"],
                    lesson_topic.strip()[:200] if lesson_topic is not None else existing["lesson_topic"],
                    new_status,
                    ts.isoformat(),
                    entry_id,
                ),
            )
            row = conn.execute(
                """
                SELECT t.*, c.name AS classroom_name,
                       (SELECT COUNT(*) FROM classroom_memberships m
                        WHERE m.classroom_id = t.classroom_id AND m.status = 'active') AS enrolled_count
                FROM teacher_timetable_entries t
                JOIN classrooms c ON c.classroom_id = t.classroom_id
                WHERE t.entry_id = ?
                """,
                (entry_id,),
            ).fetchone()
            assert row is not None
            return self._row_to_timetable(row)

    def delete_timetable_entry(self, entry_id: str, *, teacher_id: str) -> None:
        with self._db.transaction() as conn:
            existing = conn.execute(
                "SELECT teacher_id FROM teacher_timetable_entries WHERE entry_id = ?",
                (entry_id,),
            ).fetchone()
            if existing is None:
                raise RecordNotFoundError(f"Timetable entry '{entry_id}' not found.")
            if existing["teacher_id"] != teacher_id:
                raise DomainRuleViolationError(
                    "classroom_owner_mismatch",
                    "Not authorized to delete another teacher's timetable entry.",
                )
            conn.execute("DELETE FROM teacher_timetable_entries WHERE entry_id = ?", (entry_id,))

    @staticmethod
    def _row_to_timetable(row: Any) -> dict[str, Any]:
        dow = int(row["day_of_week"])
        return {
            "entry_id": row["entry_id"],
            "teacher_id": row["teacher_id"],
            "classroom_id": row["classroom_id"],
            "classroom_name": row["classroom_name"],
            "subject": row["subject"],
            "grade_level": row["grade_level"],
            "day_of_week": dow,
            "day_name": WEEKDAY_NAMES[dow],
            "start_time": row["start_time"],
            "end_time": row["end_time"],
            "timezone": "Asia/Kathmandu",
            "room": row["room"],
            "lesson_topic": row["lesson_topic"],
            "status": row["status"],
            "enrolled_count": int(row["enrolled_count"] or 0),
        }

    # ------------------------------------------------------------------
    # C. Classroom Attendance (Missing != Absent, Auditable Corrections)
    # ------------------------------------------------------------------

    def get_attendance_sheet(
        self,
        classroom_id: str,
        attendance_date: str,
        *,
        teacher_id: str,
    ) -> dict[str, Any]:
        clean_date = _validate_date_str(attendance_date, "attendance_date")
        with self._db.read_connection() as conn:
            cls_row = _assert_teacher_owns_classroom(conn, classroom_id, teacher_id)
            session_row = conn.execute(
                """
                SELECT * FROM classroom_attendance_sessions
                WHERE classroom_id = ? AND attendance_date = ?
                """,
                (classroom_id, clean_date),
            ).fetchone()

            roster = conn.execute(
                """
                SELECT
                    p.profile_id AS student_profile_id,
                    p.student_code,
                    p.public_student_id,
                    COALESCE(p.full_name, p.display_name) AS student_name,
                    p.roll_number
                FROM classroom_memberships m
                JOIN student_profiles p ON p.profile_id = m.student_profile_id
                WHERE m.classroom_id = ? AND m.status = 'active'
                ORDER BY COALESCE(p.roll_number, 'ZZZZ'), p.student_code ASC
                """,
                (classroom_id,),
            ).fetchall()

            rec_rows = conn.execute(
                """
                SELECT * FROM classroom_attendance_records
                WHERE classroom_id = ? AND attendance_date = ?
                """,
                (classroom_id, clean_date),
            ).fetchall()
            rec_by_stu = {r["student_profile_id"]: r for r in rec_rows}

        entries: list[dict[str, Any]] = []
        present_c = absent_c = late_c = unrecorded_c = 0
        for stu in roster:
            pid = stu["student_profile_id"]
            rec = rec_by_stu.get(pid)
            st = rec["status"] if rec is not None else None
            if st == "present":
                present_c += 1
            elif st == "absent":
                absent_c += 1
            elif st == "late":
                late_c += 1
            else:
                unrecorded_c += 1
            entries.append(
                {
                    "student_profile_id": pid,
                    "student_name": stu["student_name"],
                    "roll_number": stu["roll_number"],
                    "student_id": stu["public_student_id"] or stu["student_code"],
                    "status": st,  # None when unrecorded — NEVER coerced to 'absent'
                    "note": rec["note"] if rec is not None else "",
                    "recorded_by": rec["recorded_by"] if rec is not None else None,
                    "updated_at": (
                        parse_db_datetime(rec["updated_at"]).isoformat()
                        if rec is not None
                        else None
                    ),
                }
            )

        return {
            "classroom_id": classroom_id,
            "classroom_name": cls_row["name"],
            "attendance_date": clean_date,
            "timezone": "Asia/Kathmandu",
            "session_id": session_row["session_id"] if session_row is not None else None,
            "session_status": session_row["status"] if session_row is not None else "not_started",
            "updated_by": session_row["updated_by"] if session_row is not None else None,
            "updated_at": (
                parse_db_datetime(session_row["updated_at"]).isoformat()
                if session_row is not None
                else None
            ),
            "total_students": len(entries),
            "present_count": present_c,
            "absent_count": absent_c,
            "late_count": late_c,
            "unrecorded_count": unrecorded_c,
            "entries": entries,
        }

    def save_attendance_sheet(
        self,
        classroom_id: str,
        attendance_date: str,
        *,
        teacher_id: str,
        records: list[dict[str, Any]],
        session_status: str = "completed",
        now: datetime | None = None,
    ) -> dict[str, Any]:
        clean_date = _validate_date_str(attendance_date, "attendance_date")
        ts = now or datetime.now(timezone.utc)
        seen_students: set[str] = set()

        with self._db.transaction() as conn:
            _assert_teacher_owns_classroom(conn, classroom_id, teacher_id)
            enrolled_ids = {
                r["student_profile_id"]
                for r in conn.execute(
                    "SELECT student_profile_id FROM classroom_memberships "
                    "WHERE classroom_id = ? AND status = 'active'",
                    (classroom_id,),
                ).fetchall()
            }

            existing_sess = conn.execute(
                """
                SELECT * FROM classroom_attendance_sessions
                WHERE classroom_id = ? AND attendance_date = ?
                """,
                (classroom_id, clean_date),
            ).fetchone()

            is_correction = existing_sess is not None
            if existing_sess is None:
                session_id = f"att_{uuid4().hex[:12]}"
                conn.execute(
                    """
                    INSERT INTO classroom_attendance_sessions (
                        session_id, classroom_id, teacher_id, attendance_date,
                        status, created_by, updated_by, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        session_id,
                        classroom_id,
                        teacher_id,
                        clean_date,
                        session_status,
                        teacher_id,
                        teacher_id,
                        ts.isoformat(),
                        ts.isoformat(),
                    ),
                )
            else:
                session_id = existing_sess["session_id"]
                conn.execute(
                    """
                    UPDATE classroom_attendance_sessions
                    SET status = ?, updated_by = ?, updated_at = ?
                    WHERE session_id = ?
                    """,
                    (session_status, teacher_id, ts.isoformat(), session_id),
                )

            for item in records:
                pid = str(item["student_profile_id"]).strip()
                if pid in seen_students:
                    raise DomainRuleViolationError(
                        "duplicate_attendance_entry",
                        f"Duplicate attendance entry for student '{pid}' on {clean_date}.",
                    )
                seen_students.add(pid)
                if pid not in enrolled_ids:
                    raise DomainRuleViolationError(
                        "student_not_enrolled",
                        f"Student '{pid}' is not enrolled in this classroom.",
                    )
                st = item.get("status")
                if st is None:
                    # Leave unrecorded (do not coerce to absent!)
                    continue
                if st not in ("present", "absent", "late"):
                    raise DomainRuleViolationError(
                        "invalid_attendance_status",
                        f"Invalid attendance status '{st}'.",
                    )
                note = str(item.get("note") or "").strip()[:300]

                existing_rec = conn.execute(
                    """
                    SELECT record_id FROM classroom_attendance_records
                    WHERE classroom_id = ? AND student_profile_id = ? AND attendance_date = ?
                    """,
                    (classroom_id, pid, clean_date),
                ).fetchone()
                if existing_rec is None:
                    conn.execute(
                        """
                        INSERT INTO classroom_attendance_records (
                            record_id, session_id, classroom_id, student_profile_id,
                            attendance_date, status, note, recorded_by, updated_by,
                            created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            f"atr_{uuid4().hex[:12]}",
                            session_id,
                            classroom_id,
                            pid,
                            clean_date,
                            st,
                            note,
                            teacher_id,
                            teacher_id,
                            ts.isoformat(),
                            ts.isoformat(),
                        ),
                    )
                else:
                    conn.execute(
                        """
                        UPDATE classroom_attendance_records
                        SET status = ?, note = ?, updated_by = ?, updated_at = ?
                        WHERE record_id = ?
                        """,
                        (st, note, teacher_id, ts.isoformat(), existing_rec["record_id"]),
                    )

            _write_audit_log(
                conn,
                entity_type="attendance_session",
                entity_id=session_id,
                student_profile_id=None,
                actor_id=teacher_id,
                action="attendance_updated" if is_correction else "attendance_recorded",
                new_value={
                    "classroom_id": classroom_id,
                    "attendance_date": clean_date,
                    "records_submitted": len(records),
                    "session_status": session_status,
                },
                now=ts,
            )

        return self.get_attendance_sheet(classroom_id, clean_date, teacher_id=teacher_id)

    # ------------------------------------------------------------------
    # D. Lesson Progress Tracking
    # ------------------------------------------------------------------

    def list_lessons(
        self,
        teacher_id: str,
        *,
        classroom_id: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses = ["l.teacher_id = ?"]
        params: list[Any] = [teacher_id]
        if classroom_id:
            clauses.append("l.classroom_id = ?")
            params.append(classroom_id)
        if status:
            clauses.append("l.status = ?")
            params.append(status)

        with self._db.read_connection() as conn:
            rows = conn.execute(
                f"""
                SELECT l.*, c.name AS classroom_name
                FROM lesson_progress_records l
                JOIN classrooms c ON c.classroom_id = l.classroom_id
                WHERE {' AND '.join(clauses)}
                ORDER BY l.planned_date ASC, l.created_at ASC
                """,
                tuple(params),
            ).fetchall()
        return [self._row_to_lesson(r) for r in rows]

    def create_lesson(
        self,
        *,
        teacher_id: str,
        classroom_id: str,
        subject: str | None,
        topic: str,
        learning_objective: str = "",
        planned_date: str,
        status: str = "not_started",
        teacher_notes: str = "",
        now: datetime | None = None,
    ) -> dict[str, Any]:
        clean_date = _validate_date_str(planned_date, "planned_date")
        ts = now or datetime.now(timezone.utc)
        lesson_id = f"les_{uuid4().hex[:12]}"
        comp_date = nepal_today_str() if status == "completed" else None

        with self._db.transaction() as conn:
            cls_row = _assert_teacher_owns_classroom(conn, classroom_id, teacher_id)
            eff_subject = (subject or cls_row["subject"] or "Mathematics").strip()
            conn.execute(
                """
                INSERT INTO lesson_progress_records (
                    lesson_id, classroom_id, teacher_id, subject, topic,
                    learning_objective, planned_date, completed_date,
                    status, teacher_notes, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    lesson_id,
                    classroom_id,
                    teacher_id,
                    eff_subject,
                    topic.strip()[:200],
                    learning_objective.strip()[:500],
                    clean_date,
                    comp_date,
                    status,
                    teacher_notes.strip()[:2000],
                    ts.isoformat(),
                    ts.isoformat(),
                ),
            )
            row = conn.execute(
                """
                SELECT l.*, c.name AS classroom_name
                FROM lesson_progress_records l
                JOIN classrooms c ON c.classroom_id = l.classroom_id
                WHERE l.lesson_id = ?
                """,
                (lesson_id,),
            ).fetchone()
            assert row is not None
            return self._row_to_lesson(row)

    def update_lesson(
        self,
        lesson_id: str,
        *,
        teacher_id: str,
        topic: str | None = None,
        learning_objective: str | None = None,
        planned_date: str | None = None,
        completed_date: str | None = None,
        status: str | None = None,
        teacher_notes: str | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        ts = now or datetime.now(timezone.utc)
        with self._db.transaction() as conn:
            existing = conn.execute(
                "SELECT * FROM lesson_progress_records WHERE lesson_id = ?",
                (lesson_id,),
            ).fetchone()
            if existing is None:
                raise RecordNotFoundError(f"Lesson '{lesson_id}' not found.")
            if existing["teacher_id"] != teacher_id:
                raise DomainRuleViolationError(
                    "classroom_owner_mismatch",
                    "Not authorized to update another teacher's lesson progress.",
                )

            new_planned = (
                _validate_date_str(planned_date, "planned_date")
                if planned_date is not None
                else existing["planned_date"]
            )
            new_status = status if status is not None else existing["status"]
            new_completed = existing["completed_date"]
            if completed_date is not None:
                new_completed = (
                    _validate_date_str(completed_date, "completed_date")
                    if completed_date.strip()
                    else None
                )
            elif new_status == "completed" and not new_completed:
                new_completed = nepal_today_str()
            elif new_status != "completed":
                new_completed = None

            conn.execute(
                """
                UPDATE lesson_progress_records
                SET topic = ?, learning_objective = ?, planned_date = ?,
                    completed_date = ?, status = ?, teacher_notes = ?, updated_at = ?
                WHERE lesson_id = ?
                """,
                (
                    topic.strip()[:200] if topic is not None else existing["topic"],
                    (
                        learning_objective.strip()[:500]
                        if learning_objective is not None
                        else existing["learning_objective"]
                    ),
                    new_planned,
                    new_completed,
                    new_status,
                    (
                        teacher_notes.strip()[:2000]
                        if teacher_notes is not None
                        else existing["teacher_notes"]
                    ),
                    ts.isoformat(),
                    lesson_id,
                ),
            )
            row = conn.execute(
                """
                SELECT l.*, c.name AS classroom_name
                FROM lesson_progress_records l
                JOIN classrooms c ON c.classroom_id = l.classroom_id
                WHERE l.lesson_id = ?
                """,
                (lesson_id,),
            ).fetchone()
            assert row is not None
            return self._row_to_lesson(row)

    def delete_lesson(self, lesson_id: str, *, teacher_id: str) -> None:
        with self._db.transaction() as conn:
            existing = conn.execute(
                "SELECT teacher_id FROM lesson_progress_records WHERE lesson_id = ?",
                (lesson_id,),
            ).fetchone()
            if existing is None:
                raise RecordNotFoundError(f"Lesson '{lesson_id}' not found.")
            if existing["teacher_id"] != teacher_id:
                raise DomainRuleViolationError(
                    "classroom_owner_mismatch",
                    "Not authorized to delete another teacher's lesson.",
                )
            conn.execute("DELETE FROM lesson_progress_records WHERE lesson_id = ?", (lesson_id,))

    @staticmethod
    def _row_to_lesson(row: Any) -> dict[str, Any]:
        return {
            "lesson_id": row["lesson_id"],
            "classroom_id": row["classroom_id"],
            "classroom_name": row["classroom_name"],
            "teacher_id": row["teacher_id"],
            "subject": row["subject"],
            "topic": row["topic"],
            "learning_objective": row["learning_objective"],
            "planned_date": row["planned_date"],
            "completed_date": row["completed_date"],
            "status": row["status"],
            "teacher_notes": row["teacher_notes"],
        }

    # ------------------------------------------------------------------
    # F. Explainable Evidence-Based Student Attention Signals
    # ------------------------------------------------------------------

    def get_student_attention_signals(
        self,
        teacher_id: str,
        *,
        include_dismissed: bool = False,
    ) -> list[dict[str, Any]]:
        """Derive purely evidence-based support signals with non-stigmatizing phrasing."""
        signals: list[dict[str, Any]] = []
        with self._db.read_connection() as conn:
            ack_rows = conn.execute(
                "SELECT * FROM student_attention_acknowledgements WHERE teacher_id = ?",
                (teacher_id,),
            ).fetchall()
            acks = {r["signal_key"]: r for r in ack_rows}

            # Signal 1: Repeated recorded absences (>= 2 'absent' rows; missing records ignored!)
            abs_rows = conn.execute(
                """
                SELECT
                    r.student_profile_id,
                    r.classroom_id,
                    c.name AS classroom_name,
                    COALESCE(p.full_name, p.display_name) AS student_name,
                    p.roll_number,
                    COUNT(*) AS absent_count,
                    MIN(r.attendance_date) AS first_date,
                    MAX(r.attendance_date) AS last_date
                FROM classroom_attendance_records r
                JOIN classrooms c ON c.classroom_id = r.classroom_id
                JOIN student_profiles p ON p.profile_id = r.student_profile_id
                WHERE c.teacher_id = ? AND r.status = 'absent'
                GROUP BY r.student_profile_id, r.classroom_id, c.name, p.full_name, p.display_name, p.roll_number
                HAVING COUNT(*) >= 2
                ORDER BY absent_count DESC
                """,
                (teacher_id,),
            ).fetchall()
            for r in abs_rows:
                skey = f"absence:{r['classroom_id']}:{r['student_profile_id']}"
                signals.append(
                    {
                        "signal_key": skey,
                        "signal_type": "repeated_absence",
                        "student_profile_id": r["student_profile_id"],
                        "student_name": r["student_name"],
                        "roll_number": r["roll_number"],
                        "classroom_id": r["classroom_id"],
                        "classroom_name": r["classroom_name"],
                        "observed_evidence": (
                            f"{r['absent_count']} recorded absences between {r['first_date']} "
                            f"and {r['last_date']}."
                        ),
                        "period": f"{r['first_date']} to {r['last_date']}",
                        "why_surfaced": (
                            "Surfaced because 2 or more absences were recorded in classroom attendance "
                            "(without assuming the underlying reason)."
                        ),
                        "suggested_action": (
                            "Check in with the student on missed lessons and share revision notes or "
                            "schedule a guardian follow-up if needed."
                        ),
                    }
                )

            # Signal 2: Missing open assignments (>= 2 unsubmitted open assignments in a class)
            miss_rows = conn.execute(
                """
                SELECT
                    p.profile_id AS student_profile_id,
                    c.classroom_id,
                    c.name AS classroom_name,
                    COALESCE(p.full_name, p.display_name) AS student_name,
                    p.roll_number,
                    COUNT(a.assignment_id) AS missing_count
                FROM classroom_memberships m
                JOIN classrooms c ON c.classroom_id = m.classroom_id
                JOIN student_profiles p ON p.profile_id = m.student_profile_id
                JOIN assignments a ON a.classroom_id = c.classroom_id
                LEFT JOIN submissions s
                    ON s.assignment_id = a.assignment_id AND s.student_id = p.actor_id
                WHERE c.teacher_id = ?
                  AND m.status = 'active'
                  AND a.status = 'open'
                  AND (a.published_at IS NULL OR m.enrolled_at <= a.published_at)
                  AND s.submission_id IS NULL
                GROUP BY p.profile_id, c.classroom_id, c.name, p.full_name, p.display_name, p.roll_number
                HAVING COUNT(a.assignment_id) >= 2
                """,
                (teacher_id,),
            ).fetchall()
            for r in miss_rows:
                skey = f"missing_assignments:{r['classroom_id']}:{r['student_profile_id']}"
                signals.append(
                    {
                        "signal_key": skey,
                        "signal_type": "missing_assignments",
                        "student_profile_id": r["student_profile_id"],
                        "student_name": r["student_name"],
                        "roll_number": r["roll_number"],
                        "classroom_id": r["classroom_id"],
                        "classroom_name": r["classroom_name"],
                        "observed_evidence": (
                            f"{r['missing_count']} published assignments currently have no submission."
                        ),
                        "period": "Current open assignments",
                        "why_surfaced": (
                            "Surfaced because 2 or more open classroom assignments have not yet been submitted."
                        ),
                        "suggested_action": (
                            "Verify whether the student needs clarification on assignment instructions or deadline support."
                        ),
                    }
                )

            # Signal 3: Evidence-backed misconceptions from Phase 5 Classroom Intelligence
            ev_rows = conn.execute(
                """
                SELECT
                    s.submission_id,
                    s.submitted_at,
                    s.analysis_evidence_json,
                    a.classroom_id,
                    a.title AS assignment_title,
                    c.name AS classroom_name,
                    p.profile_id AS student_profile_id,
                    COALESCE(p.full_name, p.display_name) AS student_name,
                    p.roll_number
                FROM submissions s
                JOIN assignments a ON a.assignment_id = s.assignment_id
                JOIN classrooms c ON c.classroom_id = a.classroom_id
                JOIN student_profiles p ON p.actor_id = s.student_id
                WHERE c.teacher_id = ? AND s.analysis_evidence_json IS NOT NULL
                ORDER BY s.submitted_at DESC
                """,
                (teacher_id,),
            ).fetchall()
            for r in ev_rows:
                ev = parse_db_json(r["analysis_evidence_json"])
                if not isinstance(ev, dict):
                    continue
                ci = ev.get("classroom_intelligence")
                if not isinstance(ci, dict):
                    continue
                miscs = ci.get("suspected_misconceptions") or []
                if not miscs:
                    continue
                first = miscs[0]
                code = str(first.get("misconception_code") or "topic_error")
                label = str(first.get("label") or code)
                intervention = str(
                    first.get("suggested_intervention")
                    or "Review this concept with guided worked examples."
                )
                skey = f"misconception:{r['classroom_id']}:{r['student_profile_id']}:{code}"
                if any(s["signal_key"] == skey for s in signals):
                    continue
                dt_str = parse_db_datetime(r["submitted_at"]).date().isoformat()
                signals.append(
                    {
                        "signal_key": skey,
                        "signal_type": "topic_misconception",
                        "student_profile_id": r["student_profile_id"],
                        "student_name": r["student_name"],
                        "roll_number": r["roll_number"],
                        "classroom_id": r["classroom_id"],
                        "classroom_name": r["classroom_name"],
                        "observed_evidence": (
                            f"Observed '{label}' in submission for '{r['assignment_title']}'."
                        ),
                        "period": dt_str,
                        "why_surfaced": (
                            "Surfaced from deterministic step-level verification evidence in the submitted work."
                        ),
                        "suggested_action": intervention,
                    }
                )

            # Signal 4: Declining approved assessment performance (>= 2 released results, drop >= 15%)
            rel_rows = conn.execute(
                """
                SELECT
                    r.student_id,
                    r.confirmed_total_marks,
                    r.max_marks,
                    r.released_at,
                    a.classroom_id,
                    a.title AS assignment_title,
                    c.name AS classroom_name,
                    p.profile_id AS student_profile_id,
                    COALESCE(p.full_name, p.display_name) AS student_name,
                    p.roll_number
                FROM released_results r
                JOIN assignments a ON a.assignment_id = r.assignment_id
                JOIN classrooms c ON c.classroom_id = a.classroom_id
                JOIN student_profiles p ON p.actor_id = r.student_id
                WHERE c.teacher_id = ?
                ORDER BY r.released_at ASC
                """,
                (teacher_id,),
            ).fetchall()
            by_stu_cls: dict[tuple[str, str], list[Any]] = {}
            for r in rel_rows:
                by_stu_cls.setdefault((r["student_profile_id"], r["classroom_id"]), []).append(r)
            for (pid, cid), items in by_stu_cls.items():
                if len(items) < 2:
                    continue
                prev_item, curr_item = items[-2], items[-1]
                prev_pct = (float(prev_item["confirmed_total_marks"]) / float(prev_item["max_marks"])) * 100.0
                curr_pct = (float(curr_item["confirmed_total_marks"]) / float(curr_item["max_marks"])) * 100.0
                if prev_pct - curr_pct >= 15.0:
                    skey = f"decline:{cid}:{pid}"
                    signals.append(
                        {
                            "signal_key": skey,
                            "signal_type": "declining_performance",
                            "student_profile_id": pid,
                            "student_name": curr_item["student_name"],
                            "roll_number": curr_item["roll_number"],
                            "classroom_id": cid,
                            "classroom_name": curr_item["classroom_name"],
                            "observed_evidence": (
                                f"Teacher-approved score moved from {prev_pct:.0f}% "
                                f"({prev_item['assignment_title']}) to {curr_pct:.0f}% "
                                f"({curr_item['assignment_title']})."
                            ),
                            "period": parse_db_datetime(curr_item["released_at"]).date().isoformat(),
                            "why_surfaced": (
                                "Surfaced because approved scores decreased by 15+ percentage points "
                                "across consecutive released assessments."
                            ),
                            "suggested_action": (
                                "Review recent feedback with the student and check for foundational gaps."
                            ),
                        }
                    )

        enriched: list[dict[str, Any]] = []
        for sig in signals:
            ack = acks.get(sig["signal_key"])
            ack_action = ack["action"] if ack is not None else "open"
            if ack_action == "dismissed" and not include_dismissed:
                continue
            enriched.append(
                {
                    **sig,
                    "teacher_status": ack_action,
                    "teacher_note": ack["note"] if ack is not None else "",
                }
            )
        return enriched

    def act_on_attention_signal(
        self,
        *,
        teacher_id: str,
        student_profile_id: str,
        classroom_id: str,
        signal_key: str,
        action: str,
        note: str = "",
        followup_title: str | None = None,
        followup_due_date: str | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        ts = now or datetime.now(timezone.utc)
        created_followup_id: str | None = None
        with self._db.transaction() as conn:
            _assert_teacher_owns_classroom(conn, classroom_id, teacher_id)
            existing = conn.execute(
                """
                SELECT ack_id FROM student_attention_acknowledgements
                WHERE teacher_id = ? AND signal_key = ?
                """,
                (teacher_id, signal_key),
            ).fetchone()
            if existing is None:
                ack_id = f"ack_{uuid4().hex[:12]}"
                conn.execute(
                    """
                    INSERT INTO student_attention_acknowledgements (
                        ack_id, teacher_id, student_profile_id, classroom_id,
                        signal_key, action, note, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        ack_id,
                        teacher_id,
                        student_profile_id,
                        classroom_id,
                        signal_key,
                        action,
                        note.strip()[:500],
                        ts.isoformat(),
                        ts.isoformat(),
                    ),
                )
            else:
                ack_id = existing["ack_id"]
                conn.execute(
                    """
                    UPDATE student_attention_acknowledgements
                    SET action = ?, note = ?, updated_at = ?
                    WHERE ack_id = ?
                    """,
                    (action, note.strip()[:500], ts.isoformat(), ack_id),
                )

            if action == "followup_created":
                created_followup_id = f"fup_{uuid4().hex[:12]}"
                due_clean = (
                    _validate_date_str(followup_due_date, "followup_due_date")
                    if followup_due_date
                    else None
                )
                conn.execute(
                    """
                    INSERT INTO teacher_follow_ups (
                        followup_id, teacher_id, classroom_id, student_profile_id,
                        signal_key, title, details, due_date, status,
                        completed_at, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'open', NULL, ?, ?)
                    """,
                    (
                        created_followup_id,
                        teacher_id,
                        classroom_id,
                        student_profile_id,
                        signal_key,
                        (followup_title or "Student learning follow-up").strip()[:200],
                        note.strip()[:1000],
                        due_clean,
                        ts.isoformat(),
                        ts.isoformat(),
                    ),
                )

        return {
            "ack_id": ack_id,
            "signal_key": signal_key,
            "action": action,
            "followup_id": created_followup_id,
        }

    # ------------------------------------------------------------------
    # G. Private Teacher Notes & Follow-Ups
    # ------------------------------------------------------------------

    def list_notes(
        self,
        teacher_id: str,
        *,
        note_date: str | None = None,
        category: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses = ["n.teacher_id = ?"]
        params: list[Any] = [teacher_id]
        if note_date:
            clauses.append("n.note_date = ?")
            params.append(_validate_date_str(note_date, "note_date"))
        if category:
            clauses.append("n.category = ?")
            params.append(category)

        with self._db.read_connection() as conn:
            rows = conn.execute(
                f"""
                SELECT n.*, c.name AS classroom_name,
                       COALESCE(p.full_name, p.display_name) AS student_name
                FROM teacher_daily_notes n
                LEFT JOIN classrooms c ON c.classroom_id = n.classroom_id
                LEFT JOIN student_profiles p ON p.profile_id = n.student_profile_id
                WHERE {' AND '.join(clauses)}
                ORDER BY n.note_date DESC, n.created_at DESC
                """,
                tuple(params),
            ).fetchall()
        return [
            {
                "note_id": r["note_id"],
                "teacher_id": r["teacher_id"],
                "classroom_id": r["classroom_id"],
                "classroom_name": r["classroom_name"],
                "student_profile_id": r["student_profile_id"],
                "student_name": r["student_name"],
                "note_date": r["note_date"],
                "category": r["category"],
                "content": r["content"],
                "is_private": parse_db_bool(r["is_private"]),
                "created_at": parse_db_datetime(r["created_at"]).isoformat(),
            }
            for r in rows
        ]

    def create_note(
        self,
        *,
        teacher_id: str,
        content: str,
        category: str = "observation",
        note_date: str | None = None,
        classroom_id: str | None = None,
        student_profile_id: str | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        ts = now or datetime.now(timezone.utc)
        eff_date = _validate_date_str(note_date, "note_date") if note_date else nepal_today_str()
        note_id = f"note_{uuid4().hex[:12]}"
        with self._db.transaction() as conn:
            if classroom_id:
                _assert_teacher_owns_classroom(conn, classroom_id, teacher_id)
            conn.execute(
                """
                INSERT INTO teacher_daily_notes (
                    note_id, teacher_id, classroom_id, student_profile_id,
                    note_date, category, content, is_private, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    note_id,
                    teacher_id,
                    classroom_id,
                    student_profile_id,
                    eff_date,
                    category,
                    content.strip()[:2000],
                    conn.bool_param(True),
                    ts.isoformat(),
                    ts.isoformat(),
                ),
            )
        return {
            "note_id": note_id,
            "teacher_id": teacher_id,
            "classroom_id": classroom_id,
            "student_profile_id": student_profile_id,
            "note_date": eff_date,
            "category": category,
            "content": content.strip()[:2000],
            "is_private": True,
            "created_at": ts.isoformat(),
        }

    def delete_note(self, note_id: str, *, teacher_id: str) -> None:
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT teacher_id FROM teacher_daily_notes WHERE note_id = ?",
                (note_id,),
            ).fetchone()
            if row is None:
                raise RecordNotFoundError(f"Note '{note_id}' not found.")
            if row["teacher_id"] != teacher_id:
                raise DomainRuleViolationError(
                    "classroom_owner_mismatch",
                    "Not authorized to delete another teacher's private note.",
                )
            conn.execute("DELETE FROM teacher_daily_notes WHERE note_id = ?", (note_id,))

    def list_follow_ups(
        self,
        teacher_id: str,
        *,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses = ["f.teacher_id = ?"]
        params: list[Any] = [teacher_id]
        if status:
            clauses.append("f.status = ?")
            params.append(status)

        with self._db.read_connection() as conn:
            rows = conn.execute(
                f"""
                SELECT f.*, c.name AS classroom_name,
                       COALESCE(p.full_name, p.display_name) AS student_name
                FROM teacher_follow_ups f
                LEFT JOIN classrooms c ON c.classroom_id = f.classroom_id
                LEFT JOIN student_profiles p ON p.profile_id = f.student_profile_id
                WHERE {' AND '.join(clauses)}
                ORDER BY CASE WHEN f.status = 'open' THEN 0 ELSE 1 END,
                         COALESCE(f.due_date, '9999-12-31') ASC,
                         f.created_at DESC
                """,
                tuple(params),
            ).fetchall()
        return [
            {
                "followup_id": r["followup_id"],
                "teacher_id": r["teacher_id"],
                "classroom_id": r["classroom_id"],
                "classroom_name": r["classroom_name"],
                "student_profile_id": r["student_profile_id"],
                "student_name": r["student_name"],
                "signal_key": r["signal_key"],
                "title": r["title"],
                "details": r["details"],
                "due_date": r["due_date"],
                "status": r["status"],
                "completed_at": (
                    parse_optional_db_datetime(r["completed_at"]).isoformat()
                    if r["completed_at"]
                    else None
                ),
                "created_at": parse_db_datetime(r["created_at"]).isoformat(),
            }
            for r in rows
        ]

    def create_follow_up(
        self,
        *,
        teacher_id: str,
        title: str,
        details: str = "",
        due_date: str | None = None,
        classroom_id: str | None = None,
        student_profile_id: str | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        ts = now or datetime.now(timezone.utc)
        due_clean = _validate_date_str(due_date, "due_date") if due_date else None
        fid = f"fup_{uuid4().hex[:12]}"
        with self._db.transaction() as conn:
            if classroom_id:
                _assert_teacher_owns_classroom(conn, classroom_id, teacher_id)
            conn.execute(
                """
                INSERT INTO teacher_follow_ups (
                    followup_id, teacher_id, classroom_id, student_profile_id,
                    signal_key, title, details, due_date, status,
                    completed_at, created_at, updated_at
                ) VALUES (?, ?, ?, ?, NULL, ?, ?, ?, 'open', NULL, ?, ?)
                """,
                (
                    fid,
                    teacher_id,
                    classroom_id,
                    student_profile_id,
                    title.strip()[:200],
                    details.strip()[:1000],
                    due_clean,
                    ts.isoformat(),
                    ts.isoformat(),
                ),
            )
        return {
            "followup_id": fid,
            "teacher_id": teacher_id,
            "classroom_id": classroom_id,
            "student_profile_id": student_profile_id,
            "title": title.strip()[:200],
            "details": details.strip()[:1000],
            "due_date": due_clean,
            "status": "open",
            "completed_at": None,
            "created_at": ts.isoformat(),
        }

    def update_follow_up(
        self,
        followup_id: str,
        *,
        teacher_id: str,
        status: str | None = None,
        title: str | None = None,
        details: str | None = None,
        due_date: str | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        ts = now or datetime.now(timezone.utc)
        with self._db.transaction() as conn:
            existing = conn.execute(
                "SELECT * FROM teacher_follow_ups WHERE followup_id = ?",
                (followup_id,),
            ).fetchone()
            if existing is None:
                raise RecordNotFoundError(f"Follow-up '{followup_id}' not found.")
            if existing["teacher_id"] != teacher_id:
                raise DomainRuleViolationError(
                    "classroom_owner_mismatch",
                    "Not authorized to modify another teacher's follow-up.",
                )
            new_status = status if status is not None else existing["status"]
            comp_at = existing["completed_at"]
            if new_status == "completed" and comp_at is None:
                comp_at = ts.isoformat()
            elif new_status != "completed":
                comp_at = None
            new_due = (
                (_validate_date_str(due_date, "due_date") if due_date.strip() else None)
                if due_date is not None
                else existing["due_date"]
            )
            conn.execute(
                """
                UPDATE teacher_follow_ups
                SET title = ?, details = ?, due_date = ?, status = ?,
                    completed_at = ?, updated_at = ?
                WHERE followup_id = ?
                """,
                (
                    title.strip()[:200] if title is not None else existing["title"],
                    details.strip()[:1000] if details is not None else existing["details"],
                    new_due,
                    new_status,
                    comp_at,
                    ts.isoformat(),
                    followup_id,
                ),
            )
        return {
            "followup_id": followup_id,
            "status": new_status,
            "completed_at": comp_at,
        }

    # ------------------------------------------------------------------
    # A, H & Section 3: Daily Desk Overview, Prioritized Attention & Daily Summary
    # ------------------------------------------------------------------

    def get_daily_desk_overview(
        self,
        teacher_id: str,
        *,
        target_date: str | None = None,
    ) -> dict[str, Any]:
        eff_date = _validate_date_str(target_date, "date") if target_date else nepal_today_str()
        dow = date.fromisoformat(eff_date).weekday()
        today_schedule = self.list_timetable(teacher_id, day_of_week=dow)
        active_today_classes = [s for s in today_schedule if s["status"] != "cancelled"]

        # Distinct classrooms scheduled today -> total enrolled students across today's classes
        seen_cls: dict[str, int] = {}
        for item in active_today_classes:
            seen_cls[item["classroom_id"]] = item["enrolled_count"]
        total_enrolled_today = sum(seen_cls.values())

        with self._db.read_connection() as conn:
            att_sessions = conn.execute(
                """
                SELECT classroom_id, status FROM classroom_attendance_sessions
                WHERE teacher_id = ? AND attendance_date = ?
                """,
                (teacher_id, eff_date),
            ).fetchall()
            att_by_cls = {r["classroom_id"]: r["status"] for r in att_sessions}

            pending_practicals = conn.execute(
                """
                SELECT COUNT(*) AS cnt FROM practical_marks
                WHERE teacher_id = ? AND status = 'draft'
                """,
                (teacher_id,),
            ).fetchone()["cnt"]

        att_completed_today = sum(
            1 for cid in seen_cls if att_by_cls.get(cid) == "completed"
        )
        lessons = self.list_lessons(teacher_id)
        lessons_planned = len(lessons)
        lessons_completed = sum(1 for l in lessons if l["status"] == "completed")
        overdue_lessons = [
            l for l in lessons if l["status"] != "completed" and l["planned_date"] < eff_date
        ]

        wb = TrackingRepository(self._db).get_teacher_workbench(teacher_id)
        signals = self.get_student_attention_signals(teacher_id)
        open_signals = [s for s in signals if s["teacher_status"] == "open"]
        follow_ups = self.list_follow_ups(teacher_id, status="open")
        overdue_follow_ups = [
            f for f in follow_ups if f["due_date"] and f["due_date"] < eff_date
        ]

        # Section 3: Transparent, deterministic "What Needs Your Attention" prioritization
        priorities: list[dict[str, Any]] = []

        # Rule 1: Classes today whose attendance is not yet recorded
        for cls_entry in active_today_classes:
            if att_by_cls.get(cls_entry["classroom_id"]) != "completed":
                priorities.append(
                    {
                        "priority_rank": 1,
                        "category": "attendance_unrecorded",
                        "title": f"Record attendance for {cls_entry['classroom_name']}",
                        "reason": (
                            f"Scheduled today ({cls_entry['start_time']}–{cls_entry['end_time']} NPT) "
                            "and attendance is not yet marked completed."
                        ),
                        "target_tab": "attendance",
                        "classroom_id": cls_entry["classroom_id"],
                    }
                )

        # Rule 2: Submissions awaiting teacher review
        if wb["awaiting_teacher_review"] > 0:
            priorities.append(
                {
                    "priority_rank": 2,
                    "category": "submissions_awaiting_review",
                    "title": f"{wb['awaiting_teacher_review']} submission(s) awaiting teacher review",
                    "reason": (
                        "Student work has been submitted and requires teacher verification "
                        "before marks or feedback can be published."
                    ),
                    "target_tab": "work_queue",
                    "classroom_id": None,
                }
            )

        # Rule 3: Overdue follow-up actions
        for fup in overdue_follow_ups[:3]:
            priorities.append(
                {
                    "priority_rank": 3,
                    "category": "overdue_followup",
                    "title": f"Overdue follow-up: {fup['title']}",
                    "reason": f"Due date ({fup['due_date']}) has passed and action is still open.",
                    "target_tab": "notes",
                    "classroom_id": fup["classroom_id"],
                }
            )

        # Rule 4: Upcoming assignment deadlines
        for dl in wb["upcoming_deadlines"][:3]:
            due_at_val = dl["due_at"]
            due_date_str = (
                due_at_val.isoformat()[:10]
                if hasattr(due_at_val, "isoformat")
                else str(due_at_val)[:10]
            )
            priorities.append(
                {
                    "priority_rank": 4,
                    "category": "upcoming_deadline",
                    "title": f"Upcoming deadline: {dl['title']}",
                    "reason": (
                        f"{dl['pending_count']} pending submission(s); due {due_date_str}."
                    ),
                    "target_tab": "work_queue",
                    "classroom_id": None,
                }
            )

        # Rule 5: Evidence-backed student learning/attendance signals
        for sig in open_signals[:3]:
            priorities.append(
                {
                    "priority_rank": 5,
                    "category": "student_attention_signal",
                    "title": f"Check in with {sig['student_name']} ({sig['classroom_name']})",
                    "reason": sig["observed_evidence"],
                    "target_tab": "attention",
                    "classroom_id": sig["classroom_id"],
                }
            )

        # Rule 6: Incomplete planned lessons past planned date
        for les in overdue_lessons[:3]:
            priorities.append(
                {
                    "priority_rank": 6,
                    "category": "incomplete_lesson",
                    "title": f"Reschedule or complete lesson: {les['topic']}",
                    "reason": (
                        f"Planned for {les['planned_date']} in {les['classroom_name']} "
                        f"and currently '{les['status']}'."
                    ),
                    "target_tab": "lessons",
                    "classroom_id": les["classroom_id"],
                }
            )

        return {
            "date": eff_date,
            "day_name": WEEKDAY_NAMES[dow],
            "timezone": "Asia/Kathmandu",
            "metrics": {
                "todays_classes_count": len(active_today_classes),
                "total_enrolled_today": total_enrolled_today,
                "attendance_completed_today": att_completed_today,
                "attendance_total_classes_today": len(seen_cls),
                "assignments_awaiting_review": wb["awaiting_teacher_review"],
                "pending_submissions": wb["pending_submissions"],
                "upcoming_deadlines_count": len(wb["upcoming_deadlines"]),
                "lessons_planned": lessons_planned,
                "lessons_completed": lessons_completed,
                "students_needing_attention": len(open_signals),
                "open_follow_ups": len(follow_ups),
                "pending_practical_drafts": int(pending_practicals),
            },
            "todays_schedule": active_today_classes,
            "what_needs_attention": priorities,
        }

    def get_daily_summary(
        self,
        teacher_id: str,
        *,
        target_date: str | None = None,
        include_private_notes: bool = False,
    ) -> dict[str, Any]:
        """Build a clean, printable daily summary excluding private notes by default."""
        overview = self.get_daily_desk_overview(teacher_id, target_date=target_date)
        eff_date = overview["date"]
        lessons_today = [
            l for l in self.list_lessons(teacher_id) if l["completed_date"] == eff_date
        ]
        signals = self.get_student_attention_signals(teacher_id)
        follow_ups = self.list_follow_ups(teacher_id)
        private_notes = (
            self.list_notes(teacher_id, note_date=eff_date)
            if include_private_notes
            else []
        )
        return {
            "date": eff_date,
            "day_name": overview["day_name"],
            "timezone": "Asia/Kathmandu",
            "generated_at": datetime.now(NEPAL_TZ).isoformat(),
            "metrics": overview["metrics"],
            "classes_scheduled": overview["todays_schedule"],
            "lessons_completed_today": lessons_today,
            "important_signals": [
                {
                    "student_name": s["student_name"],
                    "classroom_name": s["classroom_name"],
                    "observed_evidence": s["observed_evidence"],
                    "suggested_action": s["suggested_action"],
                    "teacher_status": s["teacher_status"],
                }
                for s in signals[:10]
            ],
            "follow_up_actions": [
                {
                    "title": f["title"],
                    "status": f["status"],
                    "due_date": f["due_date"],
                    "classroom_name": f["classroom_name"],
                }
                for f in follow_ups[:15]
            ],
            "include_private_notes": include_private_notes,
            "private_notes": private_notes,
        }
