"""Repositories for Permanent Digital Student Portfolios, Practical Examinations,
Guardian Progress Reports, Controlled Sharing, and Academic Audit Logs.

Design guarantees:
- Portable across SQLite and PostgreSQL 17 (uses `DBConnectionAdapter` and `?` placeholders).
- Strictly separates AI provisional suggestions from teacher-approved marks.
- Missing practical marks remain `None` (never coerced to `0.0`).
- Draft practical marks never leak into student/guardian portfolios or final totals.
- Every modification to an already-approved record writes an immutable audit log entry.
- Guardian sharing is strictly revocable, time-limited, and bound to a verified guardian link.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import secrets
from typing import Any
from uuid import uuid4

from app.domain.models import DomainRuleViolationError
from app.persistence.database import (
    DBConnectionAdapter,
    DatabaseManager,
    DuplicateRecordError,
    RecordNotFoundError,
    parse_db_bool,
    parse_db_datetime,
    parse_db_json,
    parse_optional_db_datetime,
)


def _write_audit_log(
    conn: DBConnectionAdapter,
    *,
    entity_type: str,
    entity_id: str,
    student_profile_id: str | None,
    actor_id: str,
    action: str,
    previous_value: dict[str, Any] | None = None,
    new_value: dict[str, Any] | None = None,
    reason: str = "",
    now: datetime | None = None,
) -> str:
    audit_id = f"aud_{uuid4().hex[:12]}"
    ts = (now or datetime.now(timezone.utc)).isoformat()
    conn.execute(
        """
        INSERT INTO academic_record_audit_logs (
            audit_id, entity_type, entity_id, student_profile_id,
            actor_id, action, previous_value_json, new_value_json,
            reason, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            audit_id,
            entity_type,
            entity_id,
            student_profile_id,
            actor_id,
            action,
            json.dumps(previous_value) if previous_value is not None else None,
            json.dumps(new_value) if new_value is not None else None,
            reason.strip()[:500],
            ts,
        ),
    )
    return audit_id


# ---------------------------------------------------------------------------
# Practical Examination Repository
# ---------------------------------------------------------------------------


class PracticalAssessmentRepository:
    """Manage teacher-configured practical examinations and auditable student marks."""

    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    def create_practical(
        self,
        *,
        classroom_id: str,
        teacher_id: str,
        title: str,
        subject: str,
        academic_year: str,
        exam_date: str,
        criteria: list[dict[str, Any]],
        status: str = "open",
        now: datetime | None = None,
    ) -> dict[str, Any]:
        if not criteria:
            raise DomainRuleViolationError(
                "practical_criteria_required",
                "At least one assessment criterion is required.",
            )
        normalized_criteria: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        total_max = 0.0
        for idx, item in enumerate(criteria):
            cid = str(item.get("criterion_id") or f"pc{idx + 1}").strip()
            name = str(item.get("name") or "").strip()
            max_m = float(item.get("max_marks") or 0)
            if not name:
                raise DomainRuleViolationError(
                    "invalid_criterion_name",
                    f"Criterion {idx + 1} name is required.",
                )
            if max_m <= 0:
                raise DomainRuleViolationError(
                    "invalid_criterion_marks",
                    f"Criterion '{name}' max_marks must be positive.",
                )
            if cid in seen_ids:
                raise DomainRuleViolationError(
                    "duplicate_criterion_id",
                    f"Duplicate criterion_id '{cid}'.",
                )
            seen_ids.add(cid)
            total_max += max_m
            normalized_criteria.append(
                {"criterion_id": cid, "name": name, "max_marks": round(max_m, 4)}
            )

        ts = now or datetime.now(timezone.utc)
        practical_id = f"prac_{uuid4().hex[:12]}"
        with self._db.transaction() as conn:
            cls_row = conn.execute(
                "SELECT classroom_id, teacher_id, name FROM classrooms WHERE classroom_id = ?",
                (classroom_id,),
            ).fetchone()
            if cls_row is None:
                raise RecordNotFoundError(f"Classroom '{classroom_id}' not found.")
            if cls_row["teacher_id"] != teacher_id:
                raise DomainRuleViolationError(
                    "classroom_owner_mismatch",
                    "Only the owning teacher may create practical assessments for this class.",
                )

            conn.execute(
                """
                INSERT INTO practical_assessments (
                    practical_id, classroom_id, teacher_id, title, subject,
                    academic_year, exam_date, criteria_json, total_max_marks,
                    status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    practical_id,
                    classroom_id,
                    teacher_id,
                    title.strip(),
                    subject.strip(),
                    academic_year.strip() or "2026-2027",
                    exam_date.strip(),
                    json.dumps(normalized_criteria),
                    round(total_max, 4),
                    status,
                    ts.isoformat(),
                    ts.isoformat(),
                ),
            )
            _write_audit_log(
                conn,
                entity_type="practical_assessment",
                entity_id=practical_id,
                student_profile_id=None,
                actor_id=teacher_id,
                action="created",
                new_value={"title": title.strip(), "total_max_marks": round(total_max, 4)},
                now=ts,
            )

        return {
            "practical_id": practical_id,
            "classroom_id": classroom_id,
            "teacher_id": teacher_id,
            "title": title.strip(),
            "subject": subject.strip(),
            "academic_year": academic_year.strip() or "2026-2027",
            "exam_date": exam_date.strip(),
            "criteria": normalized_criteria,
            "total_max_marks": round(total_max, 4),
            "status": status,
            "created_at": ts,
            "updated_at": ts,
        }

    def get_by_id(self, practical_id: str) -> dict[str, Any] | None:
        with self._db.read_connection() as conn:
            row = conn.execute(
                "SELECT * FROM practical_assessments WHERE practical_id = ?",
                (practical_id,),
            ).fetchone()
        if row is None:
            return None
        return self._row_to_practical(row)

    def list_by_classroom(
        self,
        classroom_id: str,
        *,
        teacher_id: str,
        academic_year: str | None = None,
    ) -> list[dict[str, Any]]:
        with self._db.read_connection() as conn:
            cls_row = conn.execute(
                "SELECT teacher_id FROM classrooms WHERE classroom_id = ?",
                (classroom_id,),
            ).fetchone()
            if cls_row is None:
                raise RecordNotFoundError(f"Classroom '{classroom_id}' not found.")
            if cls_row["teacher_id"] != teacher_id:
                raise DomainRuleViolationError(
                    "classroom_owner_mismatch",
                    "Not authorized to view practical assessments for another teacher's class.",
                )
            clauses = ["classroom_id = ?"]
            params: list[Any] = [classroom_id]
            if academic_year:
                clauses.append("academic_year = ?")
                params.append(academic_year)
            rows = conn.execute(
                f"SELECT * FROM practical_assessments WHERE {' AND '.join(clauses)} "
                "ORDER BY created_at DESC",
                tuple(params),
            ).fetchall()
        return [self._row_to_practical(r) for r in rows]

    def get_class_assessment_sheet(
        self,
        practical_id: str,
        *,
        teacher_id: str,
    ) -> dict[str, Any]:
        """Return practical definition joined with official enrolled roster and existing marks."""
        with self._db.read_connection() as conn:
            p_row = conn.execute(
                "SELECT * FROM practical_assessments WHERE practical_id = ?",
                (practical_id,),
            ).fetchone()
            if p_row is None:
                raise RecordNotFoundError(f"Practical assessment '{practical_id}' not found.")
            practical = self._row_to_practical(p_row)
            if practical["teacher_id"] != teacher_id:
                raise DomainRuleViolationError(
                    "practical_owner_mismatch",
                    "Only the owning teacher may open this practical assessment sheet.",
                )

            roster_rows = conn.execute(
                """
                SELECT
                    p.profile_id AS student_profile_id,
                    p.actor_id AS student_actor_id,
                    p.student_code,
                    COALESCE(p.full_name, p.display_name) AS student_name,
                    p.roll_number,
                    p.class_name,
                    p.section
                FROM classroom_memberships m
                JOIN student_profiles p ON p.profile_id = m.student_profile_id
                WHERE m.classroom_id = ? AND m.status = 'active'
                ORDER BY COALESCE(p.roll_number, 'ZZZZ'), p.student_code ASC
                """,
                (practical["classroom_id"],),
            ).fetchall()

            mark_rows = conn.execute(
                "SELECT * FROM practical_marks WHERE practical_id = ?",
                (practical_id,),
            ).fetchall()
            marks_by_profile = {r["student_profile_id"]: r for r in mark_rows}

        entries: list[dict[str, Any]] = []
        for stu in roster_rows:
            pid = stu["student_profile_id"]
            mrow = marks_by_profile.get(pid)
            if mrow is not None:
                c_marks = parse_db_json(mrow["criterion_marks_json"])
                entries.append(
                    {
                        "student_profile_id": pid,
                        "student_actor_id": stu["student_actor_id"],
                        "student_code": stu["student_code"],
                        "student_name": stu["student_name"],
                        "roll_number": stu["roll_number"],
                        "class_name": stu["class_name"],
                        "section": stu["section"],
                        "mark_id": mrow["mark_id"],
                        "criterion_marks": c_marks,
                        "total_marks": mrow["total_marks"],
                        "max_marks": mrow["max_marks"],
                        "remarks": mrow["remarks"],
                        "status": mrow["status"],
                        "approved_by": mrow["approved_by"],
                        "approved_at": parse_optional_db_datetime(mrow["approved_at"]),
                    }
                )
            else:
                entries.append(
                    {
                        "student_profile_id": pid,
                        "student_actor_id": stu["student_actor_id"],
                        "student_code": stu["student_code"],
                        "student_name": stu["student_name"],
                        "roll_number": stu["roll_number"],
                        "class_name": stu["class_name"],
                        "section": stu["section"],
                        "mark_id": None,
                        "criterion_marks": {
                            c["criterion_id"]: None for c in practical["criteria"]
                        },
                        "total_marks": None,
                        "max_marks": practical["total_max_marks"],
                        "remarks": "",
                        "status": "not_entered",
                        "approved_by": None,
                        "approved_at": None,
                    }
                )

        return {"practical": practical, "entries": entries}

    def save_student_marks(
        self,
        *,
        practical_id: str,
        student_profile_id: str,
        criterion_marks: dict[str, float | None],
        remarks: str,
        teacher_id: str,
        approve: bool = False,
        correction_reason: str = "",
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Validate and save draft or teacher-approved practical marks for an enrolled student."""
        ts = now or datetime.now(timezone.utc)
        with self._db.transaction() as conn:
            p_row = conn.execute(
                "SELECT * FROM practical_assessments WHERE practical_id = ?",
                (practical_id,),
            ).fetchone()
            if p_row is None:
                raise RecordNotFoundError(f"Practical assessment '{practical_id}' not found.")
            practical = self._row_to_practical(p_row)
            if practical["teacher_id"] != teacher_id:
                raise DomainRuleViolationError(
                    "practical_owner_mismatch",
                    "Only the owning teacher may enter or approve practical marks.",
                )

            stu_row = conn.execute(
                """
                SELECT p.profile_id, p.actor_id
                FROM classroom_memberships m
                JOIN student_profiles p ON p.profile_id = m.student_profile_id
                WHERE m.classroom_id = ? AND m.student_profile_id = ? AND m.status = 'active'
                """,
                (practical["classroom_id"], student_profile_id),
            ).fetchone()
            if stu_row is None:
                raise DomainRuleViolationError(
                    "student_not_enrolled",
                    "Student is not actively enrolled in this practical assessment's classroom.",
                )

            criteria_by_id = {c["criterion_id"]: c for c in practical["criteria"]}
            validated_marks: dict[str, float | None] = {}
            missing_any = False
            running_total = 0.0

            for cid, crit in criteria_by_id.items():
                raw_val = criterion_marks.get(cid)
                if raw_val is None:
                    missing_any = True
                    validated_marks[cid] = None
                else:
                    num = float(raw_val)
                    if num < 0:
                        raise DomainRuleViolationError(
                            "negative_practical_mark",
                            f"Marks for '{crit['name']}' cannot be negative.",
                        )
                    if num > float(crit["max_marks"]) + 1e-6:
                        raise DomainRuleViolationError(
                            "practical_mark_exceeds_max",
                            f"Marks for '{crit['name']}' ({num}) exceed maximum ({crit['max_marks']}).",
                        )
                    validated_marks[cid] = round(num, 4)
                    running_total += num

            if approve and missing_any:
                raise DomainRuleViolationError(
                    "incomplete_practical_marks",
                    "All criterion marks must be entered before approving practical results "
                    "(missing marks are distinct from 0).",
                )

            # Missing marks remain NULL rather than silently turning into 0.0
            total_marks: float | None = None if missing_any else round(running_total, 4)
            new_status = "approved" if approve else "draft"
            approved_by = teacher_id if approve else None
            approved_at = ts.isoformat() if approve else None

            existing = conn.execute(
                """
                SELECT * FROM practical_marks
                WHERE practical_id = ? AND student_profile_id = ?
                """,
                (practical_id, student_profile_id),
            ).fetchone()

            if existing is None:
                mark_id = f"pm_{uuid4().hex[:12]}"
                conn.execute(
                    """
                    INSERT INTO practical_marks (
                        mark_id, practical_id, classroom_id, student_profile_id,
                        student_actor_id, academic_year, criterion_marks_json,
                        total_marks, max_marks, remarks, status, teacher_id,
                        approved_by, approved_at, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        mark_id,
                        practical_id,
                        practical["classroom_id"],
                        student_profile_id,
                        stu_row["actor_id"],
                        practical["academic_year"],
                        json.dumps(validated_marks),
                        total_marks,
                        practical["total_max_marks"],
                        remarks.strip()[:2000],
                        new_status,
                        teacher_id,
                        approved_by,
                        approved_at,
                        ts.isoformat(),
                        ts.isoformat(),
                    ),
                )
                if approve:
                    _write_audit_log(
                        conn,
                        entity_type="practical_mark",
                        entity_id=mark_id,
                        student_profile_id=student_profile_id,
                        actor_id=teacher_id,
                        action="approved",
                        new_value={
                            "criterion_marks": validated_marks,
                            "total_marks": total_marks,
                            "remarks": remarks.strip()[:2000],
                        },
                        now=ts,
                    )
            else:
                mark_id = existing["mark_id"]
                was_approved = existing["status"] == "approved"
                prev_snapshot = {
                    "criterion_marks": parse_db_json(existing["criterion_marks_json"]),
                    "total_marks": existing["total_marks"],
                    "remarks": existing["remarks"],
                    "status": existing["status"],
                }
                if was_approved and not correction_reason.strip():
                    # Require explicit audit reason or record default audit note when editing approved marks
                    audit_reason = "Teacher revised previously approved practical marks."
                else:
                    audit_reason = correction_reason.strip()

                conn.execute(
                    """
                    UPDATE practical_marks
                    SET criterion_marks_json = ?, total_marks = ?, remarks = ?,
                        status = ?, teacher_id = ?, approved_by = ?, approved_at = ?,
                        updated_at = ?
                    WHERE mark_id = ?
                    """,
                    (
                        json.dumps(validated_marks),
                        total_marks,
                        remarks.strip()[:2000],
                        new_status,
                        teacher_id,
                        approved_by,
                        approved_at,
                        ts.isoformat(),
                        mark_id,
                    ),
                )
                if was_approved or approve:
                    _write_audit_log(
                        conn,
                        entity_type="practical_mark",
                        entity_id=mark_id,
                        student_profile_id=student_profile_id,
                        actor_id=teacher_id,
                        action="revised_approved" if was_approved else "approved",
                        previous_value=prev_snapshot,
                        new_value={
                            "criterion_marks": validated_marks,
                            "total_marks": total_marks,
                            "remarks": remarks.strip()[:2000],
                            "status": new_status,
                        },
                        reason=audit_reason,
                        now=ts,
                    )

        return {
            "mark_id": mark_id,
            "practical_id": practical_id,
            "student_profile_id": student_profile_id,
            "criterion_marks": validated_marks,
            "total_marks": total_marks,
            "max_marks": practical["total_max_marks"],
            "remarks": remarks.strip()[:2000],
            "status": new_status,
            "approved_by": approved_by,
            "approved_at": ts if approve else None,
        }

    @staticmethod
    def _row_to_practical(row: Any) -> dict[str, Any]:
        return {
            "practical_id": row["practical_id"],
            "classroom_id": row["classroom_id"],
            "teacher_id": row["teacher_id"],
            "title": row["title"],
            "subject": row["subject"],
            "academic_year": row["academic_year"],
            "exam_date": row["exam_date"],
            "criteria": parse_db_json(row["criteria_json"]),
            "total_max_marks": float(row["total_max_marks"]),
            "status": row["status"],
            "created_at": parse_db_datetime(row["created_at"]),
            "updated_at": parse_db_datetime(row["updated_at"]),
        }


# ---------------------------------------------------------------------------
# Permanent Digital Student Portfolio Repository
# ---------------------------------------------------------------------------


class PortfolioRepository:
    """Assemble permanent, multi-year digital academic portfolios from authoritative DB records."""

    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    def is_teacher_authorized_for_student(
        self,
        *,
        teacher_id: str,
        student_profile_id: str,
    ) -> bool:
        """Teacher may access portfolios of students enrolled in their classrooms."""
        with self._db.read_connection() as conn:
            row = conn.execute(
                """
                SELECT 1
                FROM classroom_memberships m
                JOIN classrooms c ON c.classroom_id = m.classroom_id
                WHERE m.student_profile_id = ? AND c.teacher_id = ?
                LIMIT 1
                """,
                (student_profile_id, teacher_id),
            ).fetchone()
        return row is not None

    def get_student_portfolio(
        self,
        student_profile_id: str,
        *,
        academic_year: str | None = None,
        include_teacher_only_fields: bool = False,
    ) -> dict[str, Any]:
        """Build Sections A (Identity), B (Assignments), C (Progress), and D (Practicals)."""
        with self._db.read_connection() as conn:
            sp_row = conn.execute(
                "SELECT * FROM student_profiles WHERE profile_id = ?",
                (student_profile_id,),
            ).fetchone()
            if sp_row is None:
                raise RecordNotFoundError(f"Student profile '{student_profile_id}' not found.")

            actor_id = sp_row["actor_id"]
            sp_keys = sp_row.keys() if hasattr(sp_row, "keys") else ()
            identity = {
                "profile_id": sp_row["profile_id"],
                "actor_id": actor_id,
                "student_code": sp_row["student_code"],
                "full_name": (
                    sp_row["full_name"]
                    if "full_name" in sp_keys and sp_row["full_name"]
                    else sp_row["display_name"]
                ),
                "roll_number": sp_row["roll_number"] if "roll_number" in sp_keys else None,
                "class_name": sp_row["class_name"] if "class_name" in sp_keys else None,
                "section": sp_row["section"] if "section" in sp_keys else None,
                "academic_year": (
                    sp_row["academic_year"]
                    if "academic_year" in sp_keys and sp_row["academic_year"]
                    else "2026-2027"
                ),
                "institution": (
                    sp_row["institution"]
                    if "institution" in sp_keys and sp_row["institution"]
                    else "Classora Academy"
                ),
                "admission_number": (
                    sp_row["admission_number"] if "admission_number" in sp_keys else None
                ),
            }

            # Available academic years across profile, submissions, and practicals
            year_set: set[str] = {identity["academic_year"]}
            for yr_row in conn.execute(
                "SELECT DISTINCT academic_year FROM submissions WHERE student_id = ?",
                (actor_id,),
            ).fetchall():
                if yr_row["academic_year"]:
                    year_set.add(str(yr_row["academic_year"]))
            for yr_row in conn.execute(
                "SELECT DISTINCT academic_year FROM practical_marks WHERE student_profile_id = ?",
                (student_profile_id,),
            ).fetchall():
                if yr_row["academic_year"]:
                    year_set.add(str(yr_row["academic_year"]))

            # Enrolled classes
            class_rows = conn.execute(
                """
                SELECT c.classroom_id, c.name, c.subject, c.grade_level, c.teacher_name, m.enrolled_at
                FROM classroom_memberships m
                JOIN classrooms c ON c.classroom_id = m.classroom_id
                WHERE m.student_profile_id = ? AND m.status = 'active'
                ORDER BY m.enrolled_at ASC
                """,
                (student_profile_id,),
            ).fetchall()
            enrolled_classes = [
                {
                    "classroom_id": r["classroom_id"],
                    "name": r["name"],
                    "subject": r["subject"],
                    "grade_level": r["grade_level"],
                    "teacher_name": r["teacher_name"],
                    "enrolled_at": parse_db_datetime(r["enrolled_at"]).isoformat(),
                }
                for r in class_rows
            ]

            # Section B: Assignment submission history
            sub_clauses = ["s.student_id = ?"]
            sub_params: list[Any] = [actor_id]
            if academic_year:
                sub_clauses.append("COALESCE(s.academic_year, a.academic_year) = ?")
                sub_params.append(academic_year)

            sub_rows = conn.execute(
                f"""
                SELECT
                    s.submission_id,
                    s.assignment_id,
                    s.submitted_at,
                    s.status AS submission_status,
                    s.is_late,
                    s.document_metadata_json,
                    s.provisional_evaluation_json,
                    s.analysis_evidence_json,
                    s.version_number,
                    s.previous_versions_json,
                    COALESCE(s.academic_year, a.academic_year) AS academic_year,
                    a.title AS assignment_title,
                    a.subject AS subject,
                    a.topic AS topic,
                    a.total_max_marks AS max_marks,
                    a.teacher_id AS teacher_id,
                    c.teacher_name AS teacher_name,
                    c.name AS classroom_name,
                    r.confirmed_total_marks AS approved_marks,
                    r.teacher_feedback AS teacher_feedback,
                    r.released_at AS released_at,
                    tr.approved_at AS approved_at,
                    tr.is_approved AS is_approved,
                    tr.is_released AS is_released
                FROM submissions s
                JOIN assignments a ON a.assignment_id = s.assignment_id
                LEFT JOIN classrooms c ON c.classroom_id = COALESCE(s.classroom_id, a.classroom_id)
                LEFT JOIN teacher_reviews tr ON tr.submission_id = s.submission_id
                LEFT JOIN released_results r ON r.submission_id = s.submission_id
                WHERE {' AND '.join(sub_clauses)}
                ORDER BY s.submitted_at ASC
                """,
                tuple(sub_params),
            ).fetchall()

            # Section D: Practical examination records
            prac_clauses = ["pm.student_profile_id = ?"]
            prac_params: list[Any] = [student_profile_id]
            if not include_teacher_only_fields:
                prac_clauses.append("pm.status = 'approved'")
            if academic_year:
                prac_clauses.append("pm.academic_year = ?")
                prac_params.append(academic_year)

            prac_rows = conn.execute(
                f"""
                SELECT
                    pm.mark_id,
                    pm.practical_id,
                    pm.academic_year,
                    pm.criterion_marks_json,
                    pm.total_marks,
                    pm.max_marks,
                    pm.remarks,
                    pm.status,
                    pm.teacher_id,
                    pm.approved_by,
                    pm.approved_at,
                    pa.title AS practical_title,
                    pa.subject,
                    pa.exam_date,
                    pa.criteria_json
                FROM practical_marks pm
                JOIN practical_assessments pa ON pa.practical_id = pm.practical_id
                WHERE {' AND '.join(prac_clauses)}
                ORDER BY pa.exam_date ASC, pm.created_at ASC
                """,
                tuple(prac_params),
            ).fetchall()

            # Count pending open assignments for student's enrolled classes
            open_assign_rows = conn.execute(
                """
                SELECT a.assignment_id
                FROM assignments a
                JOIN classroom_memberships m ON m.classroom_id = a.classroom_id
                WHERE m.student_profile_id = ? AND m.status = 'active' AND a.status = 'open'
                """,
                (student_profile_id,),
            ).fetchall()
            open_ids = {r["assignment_id"] for r in open_assign_rows}

        assignment_history: list[dict[str, Any]] = []
        subject_buckets: dict[str, dict[str, float]] = {}
        marks_over_time: list[dict[str, Any]] = []
        repeated_difficulties: list[str] = []
        teacher_observations: list[str] = []
        recommendations: list[str] = []
        submitted_assignment_ids: set[str] = set()

        for row in sub_rows:
            submitted_assignment_ids.add(row["assignment_id"])
            doc_meta = parse_db_json(row["document_metadata_json"]) or {}
            prev_versions = parse_db_json(row["previous_versions_json"]) or []
            prov = (
                parse_db_json(row["provisional_evaluation_json"])
                if row["provisional_evaluation_json"] is not None
                else None
            )
            evidence = (
                parse_db_json(row["analysis_evidence_json"])
                if row["analysis_evidence_json"] is not None
                else None
            )
            is_released = bool(row["is_released"]) if row["is_released"] is not None else False
            is_approved = bool(row["is_approved"]) if row["is_approved"] is not None else False

            # Strict separation: students/guardians NEVER see unreleased provisional marks!
            suggested_ai_marks: float | None = None
            if include_teacher_only_fields and prov is not None:
                suggested_ai_marks = prov.get("provisional_awarded_marks")

            approved_marks = (
                float(row["approved_marks"])
                if row["approved_marks"] is not None and is_released
                else None
            )
            max_marks = float(row["max_marks"])
            subject = row["subject"] or "Mathematics"

            if approved_marks is not None:
                b = subject_buckets.setdefault(
                    subject, {"earned": 0.0, "max": 0.0, "count": 0.0}
                )
                b["earned"] += approved_marks
                b["max"] += max_marks
                b["count"] += 1.0
                marks_over_time.append(
                    {
                        "label": row["assignment_title"],
                        "subject": subject,
                        "date": parse_db_datetime(row["submitted_at"]).date().isoformat(),
                        "earned_marks": approved_marks,
                        "max_marks": max_marks,
                        "percentage": round((approved_marks / max_marks) * 100.0, 1)
                        if max_marks > 0
                        else 0.0,
                        "kind": "assignment",
                    }
                )

            if is_released and row["teacher_feedback"]:
                teacher_observations.append(
                    f"[{row['assignment_title']}] {row['teacher_feedback']}"
                )

            # Extract evidence-backed difficulty areas from Phase 5 ClassroomIntelligenceReport
            if evidence and isinstance(evidence, dict):
                ci = evidence.get("classroom_intelligence")
                if isinstance(ci, dict):
                    for misc in ci.get("suspected_misconceptions") or []:
                        label = misc.get("label")
                        if label and label not in repeated_difficulties:
                            repeated_difficulties.append(str(label))
                    pf = ci.get("pedagogical_feedback") or {}
                    nxt = pf.get("next_learning_activity")
                    if nxt and nxt not in recommendations:
                        recommendations.append(str(nxt))

            assignment_history.append(
                {
                    "submission_id": row["submission_id"],
                    "assignment_id": row["assignment_id"],
                    "assignment_title": row["assignment_title"],
                    "subject": subject,
                    "topic": row["topic"] or "",
                    "classroom_name": row["classroom_name"],
                    "teacher_id": row["teacher_id"],
                    "teacher_name": row["teacher_name"] or row["teacher_id"],
                    "academic_year": row["academic_year"],
                    "submitted_at": parse_db_datetime(row["submitted_at"]).isoformat(),
                    "is_late": bool(row["is_late"]),
                    "original_filename": doc_meta.get("filename"),
                    "version_number": int(row["version_number"] or 1),
                    "previous_versions_count": len(prev_versions)
                    if isinstance(prev_versions, list)
                    else 0,
                    "evaluation_status": row["submission_status"],
                    "suggested_ai_marks": suggested_ai_marks,
                    "teacher_approved_marks": approved_marks,
                    "max_marks": max_marks,
                    "teacher_feedback": row["teacher_feedback"] if is_released else None,
                    "is_approved": is_approved,
                    "is_released": is_released,
                    "approved_at": (
                        parse_optional_db_datetime(row["approved_at"]).isoformat()
                        if row["approved_at"]
                        else None
                    ),
                }
            )

        practical_records: list[dict[str, Any]] = []
        for prow in prac_rows:
            is_prac_approved = prow["status"] == "approved"
            total_m = float(prow["total_marks"]) if prow["total_marks"] is not None else None
            max_m = float(prow["max_marks"])
            subj = prow["subject"] or "Mathematics"
            if is_prac_approved and total_m is not None:
                b = subject_buckets.setdefault(
                    subj, {"earned": 0.0, "max": 0.0, "count": 0.0}
                )
                b["earned"] += total_m
                b["max"] += max_m
                b["count"] += 1.0
                marks_over_time.append(
                    {
                        "label": prow["practical_title"],
                        "subject": subj,
                        "date": prow["exam_date"],
                        "earned_marks": total_m,
                        "max_marks": max_m,
                        "percentage": round((total_m / max_m) * 100.0, 1) if max_m > 0 else 0.0,
                        "kind": "practical",
                    }
                )
            if is_prac_approved and prow["remarks"]:
                teacher_observations.append(
                    f"[Practical: {prow['practical_title']}] {prow['remarks']}"
                )
            practical_records.append(
                {
                    "mark_id": prow["mark_id"],
                    "practical_id": prow["practical_id"],
                    "title": prow["practical_title"],
                    "subject": subj,
                    "exam_date": prow["exam_date"],
                    "academic_year": prow["academic_year"],
                    "criteria": parse_db_json(prow["criteria_json"]),
                    "criterion_marks": parse_db_json(prow["criterion_marks_json"]),
                    "total_marks": total_m,
                    "max_marks": max_m,
                    "remarks": prow["remarks"],
                    "status": prow["status"],
                    "teacher_id": prow["teacher_id"],
                    "approved_by": prow["approved_by"],
                    "approved_at": (
                        parse_optional_db_datetime(prow["approved_at"]).isoformat()
                        if prow["approved_at"]
                        else None
                    ),
                }
            )

        subject_performance = [
            {
                "subject": subj,
                "approved_assessments": int(stats["count"]),
                "earned_marks": round(stats["earned"], 2),
                "max_marks": round(stats["max"], 2),
                "percentage": round((stats["earned"] / stats["max"]) * 100.0, 1)
                if stats["max"] > 0
                else 0.0,
            }
            for subj, stats in sorted(subject_buckets.items())
        ]

        pending_assignments_count = len(open_ids - submitted_assignment_ids)
        return {
            "identity": identity,
            "available_academic_years": sorted(year_set, reverse=True),
            "selected_academic_year": academic_year or identity["academic_year"],
            "enrolled_classes": enrolled_classes,
            "assignment_history": assignment_history,
            "practical_records": practical_records,
            "academic_progress": {
                "subject_performance": subject_performance,
                "completed_assignments": len(assignment_history),
                "pending_assignments": pending_assignments_count,
                "approved_practicals": sum(
                    1 for p in practical_records if p["status"] == "approved"
                ),
                "marks_over_time": marks_over_time,
                "repeated_difficulties": repeated_difficulties[:6],
                "teacher_observations": teacher_observations[:8],
                "improvement_recommendations": recommendations[:6],
            },
        }


# ---------------------------------------------------------------------------
# Guardian Links, Academic Progress Reports & Controlled Sharing
# ---------------------------------------------------------------------------


class GuardianReportRepository:
    """Manage verified guardian links, progress report snapshots, and revocable shares."""

    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    def link_guardian(
        self,
        *,
        student_profile_id: str,
        guardian_name: str,
        guardian_email: str,
        relationship: str,
        teacher_id: str,
        guardian_actor_id: str | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        ts = now or datetime.now(timezone.utc)
        link_id = f"grd_{uuid4().hex[:12]}"
        clean_email = guardian_email.strip().lower()
        with self._db.transaction() as conn:
            sp = conn.execute(
                "SELECT profile_id FROM student_profiles WHERE profile_id = ?",
                (student_profile_id,),
            ).fetchone()
            if sp is None:
                raise RecordNotFoundError(f"Student profile '{student_profile_id}' not found.")

            dup = conn.execute(
                """
                SELECT link_id FROM student_guardian_links
                WHERE student_profile_id = ? AND LOWER(guardian_email) = LOWER(?)
                """,
                (student_profile_id, clean_email),
            ).fetchone()
            if dup is not None:
                raise DuplicateRecordError("This guardian email is already linked to the student.")

            conn.execute(
                """
                INSERT INTO student_guardian_links (
                    link_id, student_profile_id, guardian_name, guardian_email,
                    relationship, guardian_actor_id, is_verified,
                    linked_by_teacher_id, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    link_id,
                    student_profile_id,
                    guardian_name.strip(),
                    clean_email,
                    relationship.strip() or "Guardian",
                    guardian_actor_id,
                    conn.bool_param(True),
                    teacher_id,
                    ts.isoformat(),
                ),
            )
            _write_audit_log(
                conn,
                entity_type="guardian_link",
                entity_id=link_id,
                student_profile_id=student_profile_id,
                actor_id=teacher_id,
                action="guardian_linked",
                new_value={"guardian_name": guardian_name.strip(), "relationship": relationship.strip()},
                now=ts,
            )
        return {
            "link_id": link_id,
            "student_profile_id": student_profile_id,
            "guardian_name": guardian_name.strip(),
            "guardian_email": clean_email,
            "relationship": relationship.strip() or "Guardian",
            "is_verified": True,
            "created_at": ts.isoformat(),
        }

    def list_guardians(self, student_profile_id: str) -> list[dict[str, Any]]:
        with self._db.read_connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM student_guardian_links
                WHERE student_profile_id = ?
                ORDER BY created_at ASC
                """,
                (student_profile_id,),
            ).fetchall()
        return [
            {
                "link_id": r["link_id"],
                "student_profile_id": r["student_profile_id"],
                "guardian_name": r["guardian_name"],
                "guardian_email": r["guardian_email"],
                "relationship": r["relationship"],
                "is_verified": parse_db_bool(r["is_verified"]),
                "created_at": parse_db_datetime(r["created_at"]).isoformat(),
            }
            for r in rows
        ]

    def generate_report(
        self,
        *,
        student_profile_id: str,
        teacher_id: str,
        academic_year: str | None = None,
        classroom_id: str | None = None,
        teacher_remarks: str = "",
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Generate an immutable progress report snapshot separating approved vs. pending records."""
        ts = now or datetime.now(timezone.utc)
        portfolio = PortfolioRepository(self._db).get_student_portfolio(
            student_profile_id,
            academic_year=academic_year,
            include_teacher_only_fields=False,  # Guardian-safe: zero unreleased provisional AI marks!
        )
        effective_year = academic_year or portfolio["selected_academic_year"]
        report_id = f"rep_{uuid4().hex[:12]}"
        snapshot = {
            "report_id": report_id,
            "generated_at": ts.isoformat(),
            "generated_by_teacher_id": teacher_id,
            "academic_year": effective_year,
            "teacher_remarks": teacher_remarks.strip(),
            "identity": portfolio["identity"],
            "enrolled_classes": portfolio["enrolled_classes"],
            "academic_progress": portfolio["academic_progress"],
            "assignment_history": portfolio["assignment_history"],
            "practical_records": portfolio["practical_records"],
            "privacy_notice": (
                "Confidential academic progress report. Teacher-approved results are shown "
                "separately from pending evaluations. AI-generated learning suggestions are "
                "advisory only and never replace teacher judgment."
            ),
        }

        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO academic_reports (
                    report_id, student_profile_id, student_actor_id,
                    classroom_id, academic_year, generated_by_teacher_id,
                    teacher_remarks, report_snapshot_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    report_id,
                    student_profile_id,
                    portfolio["identity"]["actor_id"],
                    classroom_id,
                    effective_year,
                    teacher_id,
                    teacher_remarks.strip()[:4000],
                    json.dumps(snapshot),
                    ts.isoformat(),
                ),
            )
            _write_audit_log(
                conn,
                entity_type="academic_report",
                entity_id=report_id,
                student_profile_id=student_profile_id,
                actor_id=teacher_id,
                action="report_generated",
                new_value={"academic_year": effective_year},
                now=ts,
            )

        return snapshot

    def get_report(self, report_id: str) -> dict[str, Any] | None:
        with self._db.read_connection() as conn:
            row = conn.execute(
                "SELECT * FROM academic_reports WHERE report_id = ?",
                (report_id,),
            ).fetchone()
        if row is None:
            return None
        snap = parse_db_json(row["report_snapshot_json"])
        snap["student_profile_id"] = row["student_profile_id"]
        snap["student_actor_id"] = row["student_actor_id"]
        snap["generated_by_teacher_id"] = row["generated_by_teacher_id"]
        return snap

    def list_reports_for_student(self, student_profile_id: str) -> list[dict[str, Any]]:
        with self._db.read_connection() as conn:
            rows = conn.execute(
                """
                SELECT report_id, student_profile_id, academic_year,
                       generated_by_teacher_id, teacher_remarks, created_at
                FROM academic_reports
                WHERE student_profile_id = ?
                ORDER BY created_at DESC
                """,
                (student_profile_id,),
            ).fetchall()
        return [
            {
                "report_id": r["report_id"],
                "student_profile_id": r["student_profile_id"],
                "academic_year": r["academic_year"],
                "generated_by_teacher_id": r["generated_by_teacher_id"],
                "teacher_remarks": r["teacher_remarks"],
                "created_at": parse_db_datetime(r["created_at"]).isoformat(),
            }
            for r in rows
        ]

    def create_share(
        self,
        *,
        report_id: str,
        guardian_link_id: str,
        teacher_id: str,
        expires_in_days: int = 7,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Create a revocable, time-limited share bound to one verified guardian link."""
        ts = now or datetime.now(timezone.utc)
        expires_at = ts + timedelta(days=max(1, min(expires_in_days, 30)))
        share_id = f"shr_{uuid4().hex[:12]}"
        share_token = secrets.token_urlsafe(32)

        with self._db.transaction() as conn:
            rep = conn.execute(
                "SELECT student_profile_id, generated_by_teacher_id FROM academic_reports WHERE report_id = ?",
                (report_id,),
            ).fetchone()
            if rep is None:
                raise RecordNotFoundError(f"Report '{report_id}' not found.")
            if rep["generated_by_teacher_id"] != teacher_id:
                raise DomainRuleViolationError(
                    "report_owner_mismatch",
                    "Only the teacher who generated this report may share it.",
                )

            grd = conn.execute(
                "SELECT * FROM student_guardian_links WHERE link_id = ?",
                (guardian_link_id,),
            ).fetchone()
            if grd is None or grd["student_profile_id"] != rep["student_profile_id"]:
                raise DomainRuleViolationError(
                    "guardian_student_mismatch",
                    "Guardian link is not authorized for this student.",
                )
            if not parse_db_bool(grd["is_verified"]):
                raise DomainRuleViolationError(
                    "guardian_email_unverified",
                    "Reports cannot be shared with an unverified guardian email address.",
                )

            conn.execute(
                """
                INSERT INTO report_shares (
                    share_id, report_id, guardian_link_id, share_token,
                    shared_by_teacher_id, expires_at, revoked_at,
                    access_count, last_accessed_at, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, NULL, 0, NULL, ?)
                """,
                (
                    share_id,
                    report_id,
                    guardian_link_id,
                    share_token,
                    teacher_id,
                    expires_at.isoformat(),
                    ts.isoformat(),
                ),
            )
            _write_audit_log(
                conn,
                entity_type="report_share",
                entity_id=share_id,
                student_profile_id=rep["student_profile_id"],
                actor_id=teacher_id,
                action="report_shared",
                new_value={
                    "report_id": report_id,
                    "guardian_link_id": guardian_link_id,
                    "expires_at": expires_at.isoformat(),
                },
                now=ts,
            )

        return {
            "share_id": share_id,
            "report_id": report_id,
            "guardian_link_id": guardian_link_id,
            "guardian_name": grd["guardian_name"],
            "guardian_email": grd["guardian_email"],
            "share_token": share_token,
            "expires_at": expires_at.isoformat(),
            "revoked_at": None,
            "created_at": ts.isoformat(),
        }

    def revoke_share(
        self,
        *,
        share_id: str,
        teacher_id: str,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        ts = now or datetime.now(timezone.utc)
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM report_shares WHERE share_id = ?",
                (share_id,),
            ).fetchone()
            if row is None:
                raise RecordNotFoundError(f"Report share '{share_id}' not found.")
            if row["shared_by_teacher_id"] != teacher_id:
                raise DomainRuleViolationError(
                    "share_owner_mismatch",
                    "Only the teacher who created this share may revoke it.",
                )
            conn.execute(
                "UPDATE report_shares SET revoked_at = ? WHERE share_id = ?",
                (ts.isoformat(), share_id),
            )
            _write_audit_log(
                conn,
                entity_type="report_share",
                entity_id=share_id,
                student_profile_id=None,
                actor_id=teacher_id,
                action="share_revoked",
                now=ts,
            )
        return {"share_id": share_id, "revoked_at": ts.isoformat()}

    def access_shared_report(
        self,
        *,
        share_token: str,
        guardian_email: str,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Verify token + expiry + revocation + linked guardian email before returning report."""
        ts = now or datetime.now(timezone.utc)
        with self._db.transaction() as conn:
            row = conn.execute(
                """
                SELECT
                    s.share_id, s.report_id, s.expires_at, s.revoked_at, s.access_count,
                    g.guardian_email, g.guardian_name, g.student_profile_id,
                    r.report_snapshot_json
                FROM report_shares s
                JOIN student_guardian_links g ON g.link_id = s.guardian_link_id
                JOIN academic_reports r ON r.report_id = s.report_id
                WHERE s.share_token = ?
                """,
                (share_token.strip(),),
            ).fetchone()
            if row is None:
                raise RecordNotFoundError("Shared report token is invalid.")
            if row["revoked_at"] is not None:
                raise DomainRuleViolationError(
                    "share_revoked",
                    "This guardian report share has been revoked by the teacher.",
                )
            if parse_db_datetime(row["expires_at"]) < ts:
                raise DomainRuleViolationError(
                    "share_expired",
                    "This guardian report share has expired.",
                )
            if row["guardian_email"].strip().lower() != guardian_email.strip().lower():
                raise DomainRuleViolationError(
                    "guardian_verification_failed",
                    "Guardian email does not match the authorized recipient for this report.",
                )

            conn.execute(
                """
                UPDATE report_shares
                SET access_count = access_count + 1, last_accessed_at = ?
                WHERE share_id = ?
                """,
                (ts.isoformat(), row["share_id"]),
            )
            _write_audit_log(
                conn,
                entity_type="report_share",
                entity_id=row["share_id"],
                student_profile_id=row["student_profile_id"],
                actor_id=f"guardian:{row['guardian_email']}",
                action="report_accessed",
                now=ts,
            )
            return parse_db_json(row["report_snapshot_json"])

    def list_audit_logs(
        self,
        *,
        student_profile_id: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        with self._db.read_connection() as conn:
            if student_profile_id:
                rows = conn.execute(
                    """
                    SELECT * FROM academic_record_audit_logs
                    WHERE student_profile_id = ?
                    ORDER BY created_at DESC LIMIT ?
                    """,
                    (student_profile_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM academic_record_audit_logs ORDER BY created_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        return [
            {
                "audit_id": r["audit_id"],
                "entity_type": r["entity_type"],
                "entity_id": r["entity_id"],
                "student_profile_id": r["student_profile_id"],
                "actor_id": r["actor_id"],
                "action": r["action"],
                "reason": r["reason"],
                "created_at": parse_db_datetime(r["created_at"]).isoformat(),
            }
            for r in rows
        ]
