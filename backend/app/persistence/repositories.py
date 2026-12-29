"""SQLite repositories reusing Step 5.1 domain contracts and lifecycle rules.

All SQL statements are strictly parameterized. Repositories never store raw uploaded
document bytes in SQLite and never bypass Step 5.1 domain lifecycle validation.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
from typing import Any
from uuid import uuid4

from app.domain import (
    Assignment,
    AssignmentQuestion,
    AssignmentStatus,
    DomainRuleViolationError,
    OCRCorrection,
    ProvisionalEvaluationSummary,
    QuestionMarkAdjustment,
    StudentQuestionResult,
    StudentReleasedResult,
    StudentSubmission,
    SubmissionDocumentMetadata,
    SubmissionStatus,
    TeacherReviewDecision,
    approve_teacher_review,
    begin_teacher_review,
    build_student_result_view,
    complete_teacher_review,
    create_student_submission,
    record_workflow_preparation,
    release_submission_result,
    start_submission_processing,
)
from app.evaluation.assignment_workflow import AssignmentWorkflowResult
from app.evaluation.workbench_evidence import (
    PersonalizedFeedbackDraft,
    SubmissionAnalysisEvidence,
    build_analysis_evidence_from_workflow,
    parse_analysis_evidence,
    parse_structured_feedback,
)
from app.persistence.database import (
    DBConnectionAdapter,
    DatabaseManager,
    DuplicateRecordError,
    RecordNotFoundError,
    parse_db_json,
    parse_optional_db_datetime,
)

_ALLOWED_ASSIGNMENT_STATUS_TRANSITIONS: dict[
    AssignmentStatus, frozenset[AssignmentStatus]
] = {
    AssignmentStatus.DRAFT: frozenset(
        {AssignmentStatus.OPEN, AssignmentStatus.ARCHIVED}
    ),
    AssignmentStatus.OPEN: frozenset(
        {AssignmentStatus.CLOSED, AssignmentStatus.ARCHIVED}
    ),
    AssignmentStatus.CLOSED: frozenset(
        {AssignmentStatus.OPEN, AssignmentStatus.ARCHIVED}
    ),
    AssignmentStatus.ARCHIVED: frozenset(),
}


def _to_iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt is not None else None


def _from_iso(raw: Any) -> datetime | None:
    return parse_optional_db_datetime(raw)


def _row_to_assignment(row: Any) -> Assignment:
    raw_questions = parse_db_json(row["questions_json"])
    questions = [AssignmentQuestion.model_validate(q) for q in raw_questions]
    keys = row.keys() if hasattr(row, "keys") else ()
    return Assignment(
        assignment_id=row["assignment_id"],
        teacher_id=row["teacher_id"],
        title=row["title"],
        description=row["description"],
        subject=(row["subject"] if "subject" in keys and row["subject"] else "Mathematics"),
        topic=(row["topic"] if "topic" in keys and row["topic"] is not None else ""),
        assessment_instructions=(
            row["assessment_instructions"]
            if "assessment_instructions" in keys and row["assessment_instructions"] is not None
            else ""
        ),
        academic_year=(
            row["academic_year"] if "academic_year" in keys and row["academic_year"] else "2026-2027"
        ),
        questions=questions,
        total_max_marks=row["total_max_marks"],
        rubric_version_id=row["rubric_version_id"],
        classroom_id=row["classroom_id"],
        created_at=_from_iso(row["created_at"]),  # type: ignore[arg-type]
        published_at=_from_iso(row["published_at"]),
        due_at=_from_iso(row["due_at"]),
        due_timezone=row["due_timezone"] or "Asia/Kathmandu",
        allow_late_submissions=bool(row["allow_late_submissions"]),
        allow_resubmission=(
            bool(row["allow_resubmission"]) if "allow_resubmission" in keys else False
        ),
        status=AssignmentStatus(row["status"]),
    )


def _row_to_teacher_review(row: Any) -> TeacherReviewDecision:
    corrections = [
        OCRCorrection.model_validate(item)
        for item in parse_db_json(row["ocr_corrections_json"])
    ]
    adjustments = [
        QuestionMarkAdjustment.model_validate(item)
        for item in parse_db_json(row["question_adjustments_json"])
    ]
    return TeacherReviewDecision(
        review_id=row["review_id"],
        submission_id=row["submission_id"],
        teacher_id=row["teacher_id"],
        ocr_corrections=corrections,
        question_adjustments=adjustments,
        confirmed_total_marks=row["confirmed_total_marks"],
        max_marks=row["max_marks"],
        teacher_feedback=row["teacher_feedback"],
        reviewed_at=_from_iso(row["reviewed_at"]),  # type: ignore[arg-type]
        is_approved=bool(row["is_approved"]),
        approved_at=_from_iso(row["approved_at"]),
        is_released=bool(row["is_released"]),
        released_at=_from_iso(row["released_at"]),
    )


def _row_to_submission(
    row: Any,
    review_row: Any | None,
) -> StudentSubmission:
    doc_meta = SubmissionDocumentMetadata.model_validate(
        parse_db_json(row["document_metadata_json"])
    )
    provisional = (
        ProvisionalEvaluationSummary.model_validate(
            parse_db_json(row["provisional_evaluation_json"])
        )
        if row["provisional_evaluation_json"] is not None
        else None
    )
    teacher_review = (
        _row_to_teacher_review(review_row) if review_row is not None else None
    )
    keys = row.keys() if hasattr(row, "keys") else ()
    prev_versions = (
        parse_db_json(row["previous_versions_json"])
        if "previous_versions_json" in keys and row["previous_versions_json"] is not None
        else []
    )
    return StudentSubmission(
        submission_id=row["submission_id"],
        assignment_id=row["assignment_id"],
        student_id=row["student_id"],
        submitted_at=_from_iso(row["submitted_at"]),  # type: ignore[arg-type]
        updated_at=_from_iso(row["updated_at"]),  # type: ignore[arg-type]
        document_metadata=doc_meta,
        status=SubmissionStatus(row["status"]),
        is_late=bool(row["is_late"]),
        classroom_id=row["classroom_id"] if "classroom_id" in keys else None,
        academic_year=(
            row["academic_year"] if "academic_year" in keys and row["academic_year"] else "2026-2027"
        ),
        version_number=(
            int(row["version_number"])
            if "version_number" in keys and row["version_number"] is not None
            else 1
        ),
        previous_versions=prev_versions if isinstance(prev_versions, list) else [],
        review_package=None,  # Raw image bytes are never stored in the database
        provisional_evaluation=provisional,
        active_reviewer_id=row["active_reviewer_id"],
        teacher_review=teacher_review,
    )


def _row_to_released_result(row: Any) -> StudentReleasedResult:
    question_results = [
        StudentQuestionResult.model_validate(item)
        for item in parse_db_json(row["question_results_json"])
    ]
    return StudentReleasedResult(
        submission_id=row["submission_id"],
        assignment_id=row["assignment_id"],
        student_id=row["student_id"],
        confirmed_total_marks=row["confirmed_total_marks"],
        max_marks=row["max_marks"],
        question_results=question_results,
        teacher_feedback=row["teacher_feedback"],
        reviewed_by_teacher_id=row["reviewed_by_teacher_id"],
        released_at=_from_iso(row["released_at"]),  # type: ignore[arg-type]
    )


def _load_submission_in_conn(
    conn: DBConnectionAdapter,
    submission_id: str,
) -> StudentSubmission | None:
    sub_row = conn.execute(
        "SELECT * FROM submissions WHERE submission_id = ?",
        (submission_id,),
    ).fetchone()
    if sub_row is None:
        return None
    rev_row = conn.execute(
        "SELECT * FROM teacher_reviews WHERE submission_id = ?",
        (submission_id,),
    ).fetchone()
    return _row_to_submission(sub_row, rev_row)


def _load_assignment_in_conn(
    conn: DBConnectionAdapter,
    assignment_id: str,
) -> Assignment | None:
    row = conn.execute(
        "SELECT * FROM assignments WHERE assignment_id = ?",
        (assignment_id,),
    ).fetchone()
    return _row_to_assignment(row) if row is not None else None


# ---------------------------------------------------------------------------
# Assignment Repository
# ---------------------------------------------------------------------------


def _create_publish_notifications_in_conn(
    conn: DBConnectionAdapter,
    assignment: Assignment,
    published_at: datetime,
) -> int:
    """Transactionally create one in-app notification per enrolled classroom student.

    Uses `ON CONFLICT DO NOTHING` backed by `UNIQUE(student_actor_id, assignment_id)` so
    re-publishing or reopening never creates duplicate notifications (portable across
    SQLite >= 3.24 and PostgreSQL 17).
    """
    if assignment.classroom_id is None:
        return 0
    cls_row = conn.execute(
        "SELECT name FROM classrooms WHERE classroom_id = ?",
        (assignment.classroom_id,),
    ).fetchone()
    if cls_row is None:
        return 0
    classroom_name = str(cls_row["name"])

    enrolled_rows = conn.execute(
        """
        SELECT p.actor_id AS student_actor_id
        FROM classroom_memberships m
        JOIN student_profiles p ON p.profile_id = m.student_profile_id
        WHERE m.classroom_id = ? AND m.status = 'active' AND m.enrolled_at <= ?
        """,
        (assignment.classroom_id, published_at.isoformat()),
    ).fetchall()

    created_count = 0
    link_path = f"/student/assignments/{assignment.assignment_id}/submit"
    message = f"New assignment '{assignment.title}' published in {classroom_name}."
    for row in enrolled_rows:
        cursor = conn.execute(
            """
            INSERT INTO student_notifications (
                notification_id, student_actor_id, classroom_id, classroom_name,
                assignment_id, assignment_title, due_at, link_path, message,
                is_read, created_at, read_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)
            ON CONFLICT (student_actor_id, assignment_id) DO NOTHING
            """,
            (
                f"ntf_{uuid4().hex[:12]}",
                row["student_actor_id"],
                assignment.classroom_id,
                classroom_name,
                assignment.assignment_id,
                assignment.title,
                _to_iso(assignment.due_at),
                link_path,
                message,
                conn.bool_param(False),
                published_at.isoformat(),
            ),
        )
        created_count += cursor.rowcount
    return created_count


class AssignmentRepository:
    """Persistence repository for teacher assignments."""

    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    def create(
        self,
        assignment: Assignment,
        *,
        source_document_ref: str | None = None,
    ) -> Assignment:
        """Persist a new validated Assignment and notify enrolled students if published."""
        published_at = assignment.published_at
        if assignment.status == AssignmentStatus.OPEN and published_at is None:
            published_at = assignment.created_at
            assignment = Assignment.model_validate(
                assignment.model_copy(update={"published_at": published_at}).model_dump()
            )

        questions_json = json.dumps(
            [q.model_dump(mode="json") for q in assignment.questions]
        )
        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO assignments (
                    assignment_id, teacher_id, title, description,
                    subject, topic, assessment_instructions, academic_year,
                    questions_json, total_max_marks, rubric_version_id,
                    classroom_id, created_at, published_at, due_at,
                    due_timezone, allow_late_submissions, allow_resubmission,
                    status, source_document_ref
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    assignment.assignment_id,
                    assignment.teacher_id,
                    assignment.title,
                    assignment.description,
                    assignment.subject,
                    assignment.topic,
                    assignment.assessment_instructions,
                    assignment.academic_year,
                    questions_json,
                    assignment.total_max_marks,
                    assignment.rubric_version_id,
                    assignment.classroom_id,
                    _to_iso(assignment.created_at),
                    _to_iso(assignment.published_at),
                    _to_iso(assignment.due_at),
                    assignment.due_timezone,
                    conn.bool_param(assignment.allow_late_submissions),
                    conn.bool_param(assignment.allow_resubmission),
                    assignment.status.value,
                    source_document_ref,
                ),
            )
            if assignment.status == AssignmentStatus.OPEN and published_at is not None:
                _create_publish_notifications_in_conn(conn, assignment, published_at)
        return assignment

    def get_source_document_ref(self, assignment_id: str) -> str | None:
        """Retrieve the opaque storage key for an assignment's original question PDF."""
        with self._db.read_connection() as conn:
            row = conn.execute(
                "SELECT source_document_ref FROM assignments WHERE assignment_id = ?",
                (assignment_id,),
            ).fetchone()
        if row is None:
            return None
        return row["source_document_ref"]

    def get_by_id(self, assignment_id: str) -> Assignment | None:
        """Retrieve an Assignment by its unique identifier."""
        with self._db.read_connection() as conn:
            return _load_assignment_in_conn(conn, assignment_id)

    def list(
        self,
        *,
        teacher_id: str | None = None,
        classroom_id: str | None = None,
        status: AssignmentStatus | None = None,
    ) -> list[Assignment]:
        """List assignments with optional teacher_id, classroom_id, and status filtering."""
        clauses: list[str] = []
        params: list[object] = []
        if teacher_id is not None:
            clauses.append("teacher_id = ?")
            params.append(teacher_id)
        if classroom_id is not None:
            clauses.append("classroom_id = ?")
            params.append(classroom_id)
        if status is not None:
            clauses.append("status = ?")
            params.append(status.value)

        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        query = f"SELECT * FROM assignments{where} ORDER BY created_at ASC, assignment_id ASC"
        with self._db.read_connection() as conn:
            rows = conn.execute(query, tuple(params)).fetchall()
        return [_row_to_assignment(row) for row in rows]

    def list_visible_to_student(
        self,
        student_actor_id: str,
        *,
        classroom_id: str | None = None,
    ) -> list[Assignment]:
        """Return open assignments strictly scoped to classrooms the student is enrolled in.

        - Never exposes unassigned/global assignments (`classroom_id IS NULL`) to all students.
        - Never exposes draft assignments or assignments scheduled for future publication.
        - Always preserves access to assignments the student has already submitted.
        """
        now_iso = datetime.now(timezone.utc).isoformat()
        clauses = ["a.status = 'open'", "a.classroom_id IS NOT NULL"]
        params: list[object] = []
        if classroom_id is not None:
            clauses.append("a.classroom_id = ?")
            params.append(classroom_id)

        access_clause = """(
            (
                (a.published_at IS NULL OR a.published_at <= ?)
                AND EXISTS (
                    SELECT 1
                    FROM classroom_memberships m
                    JOIN student_profiles p ON p.profile_id = m.student_profile_id
                    WHERE m.classroom_id = a.classroom_id
                      AND p.actor_id = ?
                      AND m.status = 'active'
                      AND (a.published_at IS NULL OR m.enrolled_at <= a.published_at)
                )
            )
            OR EXISTS (
                SELECT 1 FROM submissions s
                WHERE s.assignment_id = a.assignment_id AND s.student_id = ?
            )
        )"""
        clauses.append(access_clause)
        params.extend([now_iso, student_actor_id, student_actor_id])

        query = (
            f"SELECT a.* FROM assignments a WHERE {' AND '.join(clauses)} "
            "ORDER BY a.created_at ASC, a.assignment_id ASC"
        )
        with self._db.read_connection() as conn:
            rows = conn.execute(query, tuple(params)).fetchall()
        return [_row_to_assignment(row) for row in rows]

    def is_student_enrolled_for_assignment(
        self,
        assignment: Assignment,
        student_actor_id: str,
    ) -> bool:
        """Check whether a student is actively enrolled in the assignment's target classroom."""
        if assignment.classroom_id is None:
            return False
        with self._db.read_connection() as conn:
            row = conn.execute(
                """
                SELECT 1
                FROM classroom_memberships m
                JOIN student_profiles p ON p.profile_id = m.student_profile_id
                WHERE m.classroom_id = ?
                  AND p.actor_id = ?
                  AND m.status = 'active'
                  AND (? IS NULL OR m.enrolled_at <= ?)
                """,
                (
                    assignment.classroom_id,
                    student_actor_id,
                    _to_iso(assignment.published_at),
                    _to_iso(assignment.published_at),
                ),
            ).fetchone()
        return row is not None

    def update_status(
        self,
        assignment_id: str,
        new_status: AssignmentStatus,
        *,
        now: datetime | None = None,
    ) -> Assignment:
        """Update assignment availability status and create notifications on publish."""
        ts = now or datetime.now(timezone.utc)
        with self._db.transaction() as conn:
            existing = _load_assignment_in_conn(conn, assignment_id)
            if existing is None:
                raise RecordNotFoundError(f"Assignment '{assignment_id}' not found.")
            if existing.status == new_status:
                return existing
            allowed = _ALLOWED_ASSIGNMENT_STATUS_TRANSITIONS[existing.status]
            if new_status not in allowed:
                raise DomainRuleViolationError(
                    "invalid_assignment_status_transition",
                    f"Assignment cannot transition from '{existing.status.value}' "
                    f"to '{new_status.value}'.",
                )

            published_at = existing.published_at
            if new_status == AssignmentStatus.OPEN and published_at is None:
                published_at = ts

            updated = Assignment.model_validate(
                existing.model_copy(
                    update={"status": new_status, "published_at": published_at}
                ).model_dump()
            )
            conn.execute(
                """
                UPDATE assignments
                SET status = ?, published_at = ?
                WHERE assignment_id = ?
                """,
                (updated.status.value, _to_iso(updated.published_at), assignment_id),
            )
            if new_status == AssignmentStatus.OPEN and published_at is not None:
                _create_publish_notifications_in_conn(conn, updated, published_at)
        return updated


# ---------------------------------------------------------------------------
# Submission Repository
# ---------------------------------------------------------------------------


class SubmissionRepository:
    """Persistence repository for student submissions and lifecycle transitions."""

    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    def create_submission(
        self,
        assignment_id: str,
        *,
        submission_id: str,
        student_id: str,
        document_metadata: SubmissionDocumentMetadata,
        submitted_at: datetime,
        document_ref: str | None = None,
    ) -> StudentSubmission:
        """Validate via Step 5.1 domain rules and persist a new student submission."""
        with self._db.transaction() as conn:
            assignment = _load_assignment_in_conn(conn, assignment_id)
            if assignment is None:
                raise RecordNotFoundError(f"Assignment '{assignment_id}' not found.")

            existing_rows = conn.execute(
                "SELECT * FROM submissions WHERE assignment_id = ? OR submission_id = ?",
                (assignment_id, submission_id),
            ).fetchall()
            existing_subs = [_row_to_submission(r, None) for r in existing_rows]

            # If resubmission is explicitly enabled and this student already submitted
            # (and the result has not been released yet), preserve the prior version!
            prior_sub = next(
                (s for s in existing_subs if s.assignment_id == assignment_id and s.student_id == student_id),
                None,
            )
            if prior_sub is not None and assignment.allow_resubmission:
                if prior_sub.status == SubmissionStatus.RELEASED:
                    raise DomainRuleViolationError(
                        "submission_already_released",
                        "Cannot resubmit an assignment whose teacher-approved result has already been released.",
                    )
                if not assignment.can_accept_submission(submitted_at):
                    raise DomainRuleViolationError(
                        "assignment_closed_or_past_due",
                        "Assignment is closed or past its submission deadline.",
                    )
                prior_doc_ref_row = conn.execute(
                    "SELECT document_ref FROM submissions WHERE submission_id = ?",
                    (prior_sub.submission_id,),
                ).fetchone()
                prior_ref = prior_doc_ref_row["document_ref"] if prior_doc_ref_row else None
                archived_versions = list(prior_sub.previous_versions)
                archived_versions.append(
                    {
                        "version_number": prior_sub.version_number,
                        "submitted_at": prior_sub.submitted_at.isoformat(),
                        "document_metadata": prior_sub.document_metadata.model_dump(mode="json"),
                        "document_ref": prior_ref,
                    }
                )
                new_version = prior_sub.version_number + 1
                is_late = bool(assignment.due_at is not None and submitted_at > assignment.due_at)
                stable_ref = document_ref or document_metadata.document_sha256
                conn.execute(
                    """
                    UPDATE submissions
                    SET submitted_at = ?, updated_at = ?, document_metadata_json = ?,
                        document_ref = ?, status = ?, provisional_evaluation_json = NULL,
                        analysis_evidence_json = NULL, active_reviewer_id = NULL,
                        is_late = ?, classroom_id = ?, academic_year = ?,
                        version_number = ?, previous_versions_json = ?
                    WHERE submission_id = ?
                    """,
                    (
                        _to_iso(submitted_at),
                        _to_iso(submitted_at),
                        document_metadata.model_dump_json(),
                        stable_ref,
                        SubmissionStatus.SUBMITTED.value,
                        conn.bool_param(is_late),
                        assignment.classroom_id,
                        assignment.academic_year,
                        new_version,
                        json.dumps(archived_versions),
                        prior_sub.submission_id,
                    ),
                )
                reloaded = _load_submission_in_conn(conn, prior_sub.submission_id)
                assert reloaded is not None
                return reloaded

            submission = create_student_submission(
                assignment,
                submission_id=submission_id,
                student_id=student_id,
                document_metadata=document_metadata,
                submitted_at=submitted_at,
                existing_submissions=existing_subs,
            )
            submission = submission.model_copy(
                update={
                    "classroom_id": assignment.classroom_id,
                    "academic_year": assignment.academic_year,
                    "version_number": 1,
                    "previous_versions": [],
                }
            )

            stable_ref = document_ref or document_metadata.document_sha256
            conn.execute(
                """
                INSERT INTO submissions (
                    submission_id, assignment_id, student_id,
                    submitted_at, updated_at, document_metadata_json,
                    document_ref, status, provisional_evaluation_json,
                    active_reviewer_id, is_late, classroom_id, academic_year,
                    version_number, previous_versions_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    submission.submission_id,
                    submission.assignment_id,
                    submission.student_id,
                    _to_iso(submission.submitted_at),
                    _to_iso(submission.updated_at),
                    submission.document_metadata.model_dump_json(),
                    stable_ref,
                    submission.status.value,
                    None,
                    None,
                    conn.bool_param(submission.is_late),
                    submission.classroom_id,
                    submission.academic_year,
                    submission.version_number,
                    json.dumps(submission.previous_versions),
                ),
            )
        return submission

    def get_by_id(self, submission_id: str) -> StudentSubmission | None:
        """Retrieve a StudentSubmission (including teacher review if present)."""
        with self._db.read_connection() as conn:
            return _load_submission_in_conn(conn, submission_id)

    def get_document_ref(self, submission_id: str) -> str | None:
        """Retrieve the opaque server-controlled storage key for a submission."""
        with self._db.read_connection() as conn:
            row = conn.execute(
                "SELECT document_ref FROM submissions WHERE submission_id = ?",
                (submission_id,),
            ).fetchone()
        if row is None:
            return None
        return row["document_ref"]

    def list_by_assignment(
        self,
        assignment_id: str,
        *,
        status: SubmissionStatus | None = None,
    ) -> list[StudentSubmission]:
        """List all submissions for an assignment with optional status filter."""
        return self._list_filtered(
            "assignment_id = ?", [assignment_id], status=status
        )

    def list_by_student(
        self,
        student_id: str,
        *,
        status: SubmissionStatus | None = None,
    ) -> list[StudentSubmission]:
        """List all submissions for a student with optional status filter."""
        return self._list_filtered("student_id = ?", [student_id], status=status)

    def _list_filtered(
        self,
        base_clause: str,
        base_params: list[object],
        *,
        status: SubmissionStatus | None = None,
    ) -> list[StudentSubmission]:
        clauses = [base_clause]
        params = list(base_params)
        if status is not None:
            clauses.append("status = ?")
            params.append(status.value)
        query = (
            f"SELECT * FROM submissions WHERE {' AND '.join(clauses)} "
            "ORDER BY submitted_at ASC, submission_id ASC"
        )
        with self._db.read_connection() as conn:
            sub_rows = conn.execute(query, tuple(params)).fetchall()
            results: list[StudentSubmission] = []
            for sub_row in sub_rows:
                rev_row = conn.execute(
                    "SELECT * FROM teacher_reviews WHERE submission_id = ?",
                    (sub_row["submission_id"],),
                ).fetchone()
                results.append(_row_to_submission(sub_row, rev_row))
        return results

    def start_processing(
        self,
        submission_id: str,
        *,
        updated_at: datetime,
    ) -> StudentSubmission:
        """Transition a submission from `submitted` to `processing`."""
        with self._db.transaction() as conn:
            current = _load_submission_in_conn(conn, submission_id)
            if current is None:
                raise RecordNotFoundError(f"Submission '{submission_id}' not found.")
            updated = start_submission_processing(current, updated_at=updated_at)
            conn.execute(
                "UPDATE submissions SET status = ?, updated_at = ? WHERE submission_id = ?",
                (updated.status.value, _to_iso(updated.updated_at), submission_id),
            )
        return updated

    def record_workflow_preparation(
        self,
        submission_id: str,
        workflow_result: AssignmentWorkflowResult,
        *,
        updated_at: datetime,
    ) -> StudentSubmission:
        """Persist provisional workflow preparation results without storing raw document bytes."""
        with self._db.transaction() as conn:
            current = _load_submission_in_conn(conn, submission_id)
            if current is None:
                raise RecordNotFoundError(f"Submission '{submission_id}' not found.")
            updated = record_workflow_preparation(
                current,
                workflow_result,
                updated_at=updated_at,
            )
            provisional_json = (
                updated.provisional_evaluation.model_dump_json()
                if updated.provisional_evaluation is not None
                else None
            )
            evidence_snapshot = build_analysis_evidence_from_workflow(workflow_result)
            conn.execute(
                """
                UPDATE submissions
                SET status = ?, updated_at = ?, provisional_evaluation_json = ?,
                    analysis_evidence_json = ?
                WHERE submission_id = ?
                """,
                (
                    updated.status.value,
                    _to_iso(updated.updated_at),
                    provisional_json,
                    evidence_snapshot.model_dump_json(),
                    submission_id,
                ),
            )
        return updated.model_copy(update={"review_package": None})

    def get_analysis_evidence(
        self, submission_id: str
    ) -> SubmissionAnalysisEvidence | None:
        """Retrieve persisted byte-free OCR & mathematical analysis evidence."""
        with self._db.read_connection() as conn:
            row = conn.execute(
                "SELECT analysis_evidence_json FROM submissions WHERE submission_id = ?",
                (submission_id,),
            ).fetchone()
        if row is None:
            return None
        return parse_analysis_evidence(row["analysis_evidence_json"])

    def begin_teacher_review(
        self,
        submission_id: str,
        *,
        teacher_id: str,
        started_at: datetime,
    ) -> StudentSubmission:
        """Transition a submission into `review_in_progress`."""
        with self._db.transaction() as conn:
            current = _load_submission_in_conn(conn, submission_id)
            if current is None:
                raise RecordNotFoundError(f"Submission '{submission_id}' not found.")
            updated = begin_teacher_review(
                current,
                teacher_id=teacher_id,
                started_at=started_at,
            )
            conn.execute(
                """
                UPDATE submissions
                SET status = ?, active_reviewer_id = ?, updated_at = ?
                WHERE submission_id = ?
                """,
                (
                    updated.status.value,
                    updated.active_reviewer_id,
                    _to_iso(updated.updated_at),
                    submission_id,
                ),
            )
        return updated


# ---------------------------------------------------------------------------
# Teacher Review Repository
# ---------------------------------------------------------------------------


class TeacherReviewRepository:
    """Persistence repository for teacher review, approval, and atomic result release."""

    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    def save_review(
        self,
        submission_id: str,
        decision: TeacherReviewDecision,
        *,
        updated_at: datetime,
        structured_feedback: PersonalizedFeedbackDraft | None = None,
    ) -> StudentSubmission:
        """Atomically persist a teacher's review decision and transition submission to `reviewed`.

        Preserves original document metadata and provisional evaluation evidence untouched.
        """
        with self._db.transaction() as conn:
            current = _load_submission_in_conn(conn, submission_id)
            if current is None:
                raise RecordNotFoundError(f"Submission '{submission_id}' not found.")
            assignment = _load_assignment_in_conn(conn, current.assignment_id)
            if assignment is None:
                raise RecordNotFoundError(
                    f"Assignment '{current.assignment_id}' not found."
                )

            updated = complete_teacher_review(
                current,
                decision,
                assignment=assignment,
                updated_at=updated_at,
            )
            assert updated.teacher_review is not None
            review = updated.teacher_review

            ocr_json = json.dumps(
                [c.model_dump(mode="json") for c in review.ocr_corrections]
            )
            adj_json = json.dumps(
                [a.model_dump(mode="json") for a in review.question_adjustments]
            )
            sf_json = (
                structured_feedback.model_dump_json()
                if structured_feedback is not None
                else None
            )

            existing_review = conn.execute(
                "SELECT review_id FROM teacher_reviews WHERE submission_id = ?",
                (submission_id,),
            ).fetchone()

            if existing_review is None:
                conn.execute(
                    """
                    INSERT INTO teacher_reviews (
                        review_id, submission_id, teacher_id,
                        ocr_corrections_json, question_adjustments_json,
                        confirmed_total_marks, max_marks, teacher_feedback,
                        structured_feedback_json, reviewed_at, is_approved,
                        approved_at, is_released, released_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        review.review_id,
                        review.submission_id,
                        review.teacher_id,
                        ocr_json,
                        adj_json,
                        review.confirmed_total_marks,
                        review.max_marks,
                        review.teacher_feedback,
                        sf_json,
                        _to_iso(review.reviewed_at),
                        conn.bool_param(review.is_approved),
                        _to_iso(review.approved_at),
                        conn.bool_param(review.is_released),
                        _to_iso(review.released_at),
                    ),
                )
            else:
                conn.execute(
                    """
                    UPDATE teacher_reviews
                    SET review_id = ?, teacher_id = ?, ocr_corrections_json = ?,
                        question_adjustments_json = ?, confirmed_total_marks = ?,
                        max_marks = ?, teacher_feedback = ?, structured_feedback_json = ?,
                        reviewed_at = ?, is_approved = ?, approved_at = ?,
                        is_released = ?, released_at = ?
                    WHERE submission_id = ?
                    """,
                    (
                        review.review_id,
                        review.teacher_id,
                        ocr_json,
                        adj_json,
                        review.confirmed_total_marks,
                        review.max_marks,
                        review.teacher_feedback,
                        sf_json,
                        _to_iso(review.reviewed_at),
                        conn.bool_param(review.is_approved),
                        _to_iso(review.approved_at),
                        conn.bool_param(review.is_released),
                        _to_iso(review.released_at),
                        submission_id,
                    ),
                )

            conn.execute(
                """
                UPDATE submissions
                SET status = ?, active_reviewer_id = ?, updated_at = ?
                WHERE submission_id = ?
                """,
                (
                    updated.status.value,
                    updated.active_reviewer_id,
                    _to_iso(updated.updated_at),
                    submission_id,
                ),
            )
        return updated

    def get_structured_feedback(
        self, submission_id: str
    ) -> PersonalizedFeedbackDraft | None:
        with self._db.read_connection() as conn:
            row = conn.execute(
                "SELECT structured_feedback_json FROM teacher_reviews WHERE submission_id = ?",
                (submission_id,),
            ).fetchone()
        if row is None:
            return None
        return parse_structured_feedback(row["structured_feedback_json"])

    def reopen_review(
        self,
        submission_id: str,
        *,
        teacher_id: str,
        reopened_at: datetime,
    ) -> StudentSubmission:
        """Reopen an unreleased reviewed submission for revision (clears prior approval)."""
        with self._db.transaction() as conn:
            current = _load_submission_in_conn(conn, submission_id)
            if current is None:
                raise RecordNotFoundError(f"Submission '{submission_id}' not found.")
            updated = begin_teacher_review(
                current,
                teacher_id=teacher_id,
                started_at=reopened_at,
            )
            conn.execute(
                """
                UPDATE teacher_reviews
                SET is_approved = ?, approved_at = NULL
                WHERE submission_id = ? AND is_released = ?
                """,
                (conn.bool_param(False), submission_id, conn.bool_param(False)),
            )
            conn.execute(
                """
                UPDATE submissions
                SET status = ?, active_reviewer_id = ?, updated_at = ?
                WHERE submission_id = ?
                """,
                (
                    updated.status.value,
                    updated.active_reviewer_id,
                    _to_iso(updated.updated_at),
                    submission_id,
                ),
            )
            reloaded = _load_submission_in_conn(conn, submission_id)
            assert reloaded is not None
        return reloaded

    def get_by_submission_id(self, submission_id: str) -> TeacherReviewDecision | None:
        """Retrieve a TeacherReviewDecision for a submission if one exists."""
        with self._db.read_connection() as conn:
            row = conn.execute(
                "SELECT * FROM teacher_reviews WHERE submission_id = ?",
                (submission_id,),
            ).fetchone()
        return _row_to_teacher_review(row) if row is not None else None

    def approve_review(
        self,
        submission_id: str,
        *,
        teacher_id: str,
        approved_at: datetime,
    ) -> StudentSubmission:
        """Explicitly approve a completed teacher review without releasing it."""
        with self._db.transaction() as conn:
            current = _load_submission_in_conn(conn, submission_id)
            if current is None:
                raise RecordNotFoundError(f"Submission '{submission_id}' not found.")
            updated = approve_teacher_review(
                current,
                teacher_id=teacher_id,
                approved_at=approved_at,
            )
            assert updated.teacher_review is not None
            conn.execute(
                """
                UPDATE teacher_reviews
                SET is_approved = ?, approved_at = ?
                WHERE submission_id = ?
                """,
                (conn.bool_param(True), _to_iso(updated.teacher_review.approved_at), submission_id),
            )
            conn.execute(
                "UPDATE submissions SET updated_at = ? WHERE submission_id = ?",
                (_to_iso(updated.updated_at), submission_id),
            )
        return updated

    def release_result(
        self,
        submission_id: str,
        *,
        teacher_id: str,
        released_at: datetime,
    ) -> tuple[StudentSubmission, StudentReleasedResult]:
        """Atomically release an approved review and persist the student-facing result.

        Prevents duplicate releases and rolls back completely if any write fails.
        """
        with self._db.transaction() as conn:
            current = _load_submission_in_conn(conn, submission_id)
            if current is None:
                raise RecordNotFoundError(f"Submission '{submission_id}' not found.")

            existing_release = conn.execute(
                "SELECT submission_id FROM released_results WHERE submission_id = ?",
                (submission_id,),
            ).fetchone()
            if existing_release is not None:
                raise DuplicateRecordError(
                    f"Result for submission '{submission_id}' has already been released."
                )

            released_sub = release_submission_result(
                current,
                teacher_id=teacher_id,
                released_at=released_at,
            )
            student_result = build_student_result_view(released_sub)
            assert released_sub.teacher_review is not None

            conn.execute(
                """
                UPDATE teacher_reviews
                SET is_released = ?, released_at = ?
                WHERE submission_id = ?
                """,
                (conn.bool_param(True), _to_iso(released_sub.teacher_review.released_at), submission_id),
            )
            conn.execute(
                """
                UPDATE submissions
                SET status = ?, updated_at = ?
                WHERE submission_id = ?
                """,
                (
                    released_sub.status.value,
                    _to_iso(released_sub.updated_at),
                    submission_id,
                ),
            )
            conn.execute(
                """
                INSERT INTO released_results (
                    submission_id, assignment_id, student_id,
                    confirmed_total_marks, max_marks, question_results_json,
                    teacher_feedback, reviewed_by_teacher_id, released_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    student_result.submission_id,
                    student_result.assignment_id,
                    student_result.student_id,
                    student_result.confirmed_total_marks,
                    student_result.max_marks,
                    json.dumps(
                        [q.model_dump(mode="json") for q in student_result.question_results]
                    ),
                    student_result.teacher_feedback,
                    student_result.reviewed_by_teacher_id,
                    _to_iso(student_result.released_at),
                ),
            )
        return released_sub, student_result


# ---------------------------------------------------------------------------
# Student Result Repository
# ---------------------------------------------------------------------------


class StudentResultRepository:
    """Read-only student-facing result repository enforcing strict release gating."""

    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    def get_released_result(
        self,
        submission_id: str,
        *,
        student_id: str | None = None,
    ) -> StudentReleasedResult:
        """Return a released student result or raise DomainRuleViolationError if unreleased."""
        with self._db.read_connection() as conn:
            sub_row = conn.execute(
                "SELECT submission_id, student_id, status FROM submissions WHERE submission_id = ?",
                (submission_id,),
            ).fetchone()
            if sub_row is None:
                raise RecordNotFoundError(f"Submission '{submission_id}' not found.")
            if student_id is not None and sub_row["student_id"] != student_id:
                raise RecordNotFoundError(
                    f"Submission '{submission_id}' not found for student '{student_id}'."
                )
            if sub_row["status"] != SubmissionStatus.RELEASED.value:
                raise DomainRuleViolationError(
                    "result_not_released",
                    "Student cannot access marks or feedback until the teacher approves and releases the submission.",
                )
            res_row = conn.execute(
                "SELECT * FROM released_results WHERE submission_id = ?",
                (submission_id,),
            ).fetchone()
            if res_row is None:
                raise DomainRuleViolationError(
                    "result_not_released",
                    "Released result record is not available.",
                )
        return _row_to_released_result(res_row)

    def list_released_for_student(
        self,
        student_id: str,
    ) -> list[StudentReleasedResult]:
        """List only explicitly released results belonging to a student."""
        with self._db.read_connection() as conn:
            rows = conn.execute(
                """
                SELECT r.*
                FROM released_results r
                JOIN submissions s ON s.submission_id = r.submission_id
                WHERE r.student_id = ? AND s.status = ?
                ORDER BY r.released_at ASC, r.submission_id ASC
                """,
                (student_id, SubmissionStatus.RELEASED.value),
            ).fetchall()
        return [_row_to_released_result(row) for row in rows]
