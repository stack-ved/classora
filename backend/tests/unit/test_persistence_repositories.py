"""Isolated temporary-database tests for Phase 5 Step 5.2 persistence & repositories."""

from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from app.document_processing import DocumentFormat, validate_document
from app.domain import (
    Assignment,
    AssignmentQuestion,
    AssignmentStatus,
    DomainRuleViolationError,
    OCRCorrection,
    QuestionMarkAdjustment,
    SubmissionDocumentMetadata,
    SubmissionStatus,
    TeacherReviewDecision,
)
from app.evaluation import (
    CriterionType,
    MarkingRubric,
    RubricCriterion,
    prepare_assignment_for_teacher_review,
)
from app.integrations.ocr import (
    MockOCRProvider,
    OCRBlockType,
    OCRPageResult,
    OCRTextBlock,
)
from app.persistence import (
    AssignmentRepository,
    DatabaseManager,
    DuplicateRecordError,
    IntegrityConstraintError,
    RecordNotFoundError,
    StudentResultRepository,
    SubmissionRepository,
    TeacherReviewRepository,
)

T0 = datetime(2026, 5, 1, 9, 0, tzinfo=timezone.utc)
T_DUE = datetime(2026, 5, 10, 23, 59, tzinfo=timezone.utc)
T_SUBMIT = datetime(2026, 5, 2, 10, 0, tzinfo=timezone.utc)
T_PROCESS = datetime(2026, 5, 2, 10, 1, tzinfo=timezone.utc)
T_PREP_DONE = datetime(2026, 5, 2, 10, 2, tzinfo=timezone.utc)
T_REVIEW_START = datetime(2026, 5, 3, 14, 0, tzinfo=timezone.utc)
T_REVIEW_DONE = datetime(2026, 5, 3, 14, 15, tzinfo=timezone.utc)
T_APPROVE = datetime(2026, 5, 3, 14, 20, tzinfo=timezone.utc)
T_RELEASE = datetime(2026, 5, 3, 14, 25, tzinfo=timezone.utc)


def _sample_rubric(question_id: str = "q1", max_marks: float = 4.0) -> MarkingRubric:
    return MarkingRubric(
        question_id=question_id,
        rubric_version_id="rubric_v1",
        max_marks=max_marks,
        criteria=[
            RubricCriterion(
                criterion_id="c1",
                description="Isolate variable term",
                marks=2.0,
                criterion_type=CriterionType.INTERMEDIATE_STEP,
                expected_math="2*x = 6",
            ),
            RubricCriterion(
                criterion_id="c2",
                description="Final value of x",
                marks=max_marks - 2.0,
                criterion_type=CriterionType.FINAL_ANSWER,
                expected_math="x = 3",
            ),
        ],
    )


def _sample_assignment(
    assignment_id: str = "assign_01",
    *,
    teacher_id: str = "teacher_1",
    status: AssignmentStatus = AssignmentStatus.OPEN,
) -> Assignment:
    return Assignment(
        assignment_id=assignment_id,
        teacher_id=teacher_id,
        title="Algebra Linear Equations",
        description="Show all intermediate algebraic steps.",
        questions=[
            AssignmentQuestion(
                question_id="q1",
                prompt="Solve 2x + 4 = 10",
                max_marks=4.0,
                rubric=_sample_rubric("q1", 4.0),
            ),
            AssignmentQuestion(
                question_id="q2",
                prompt="Simplify (x + 1)^2",
                max_marks=2.0,
                rubric_version_id="rubric_q2_v1",
            ),
        ],
        total_max_marks=6.0,
        rubric_version_id="assign_rubric_v1",
        created_at=T0,
        due_at=T_DUE,
        status=status,
    )


def _sample_doc_metadata() -> SubmissionDocumentMetadata:
    return SubmissionDocumentMetadata(
        filename="homework_p1.png",
        source_format=DocumentFormat.PNG,
        mime_type="image/png",
        file_size_bytes=2048,
        page_count=1,
        document_sha256="b" * 64,
    )


def _make_workflow_result(submission_id: str):
    img = Image.new("RGB", (320, 160), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.rectangle([20, 20, 300, 140], outline=(0, 0, 0), width=3)
    buf = BytesIO()
    img.save(buf, format="PNG")
    png_bytes = buf.getvalue()

    validation = validate_document(
        png_bytes, filename="homework_p1.png", content_type="image/png"
    )
    assert validation.is_valid
    blocks = [
        OCRTextBlock(
            text="2x + 4 = 10",
            block_type=OCRBlockType.EQUATION,
            reading_order=0,
            confidence=0.95,
        ),
        OCRTextBlock(
            text="2x = 6",
            block_type=OCRBlockType.EQUATION,
            reading_order=1,
            confidence=0.94,
        ),
        OCRTextBlock(
            text="x = 3",
            block_type=OCRBlockType.EQUATION,
            reading_order=2,
            confidence=0.96,
        ),
    ]
    provider = MockOCRProvider(
        canned_pages=[
            OCRPageResult(
                page_index=0,
                page_number=1,
                extracted_text="\n".join(b.text for b in blocks),
                blocks=blocks,
                confidence=0.95,
            )
        ]
    )
    return prepare_assignment_for_teacher_review(
        png_bytes,
        validation,
        _sample_rubric("q1", 4.0),
        provider,
        submission_id=submission_id,
    )


def _sample_review(
    submission_id: str = "sub_001",
    *,
    review_id: str = "rev_001",
    teacher_id: str = "teacher_1",
    q1_marks: float = 3.5,
    q2_marks: float = 1.5,
) -> TeacherReviewDecision:
    return TeacherReviewDecision(
        review_id=review_id,
        submission_id=submission_id,
        teacher_id=teacher_id,
        ocr_corrections=[
            OCRCorrection(
                page_index=0,
                page_number=1,
                block_reading_order=1,
                original_ocr_text="2x = b",
                corrected_text="2x = 6",
                note="Corrected misread digit 6",
            )
        ],
        question_adjustments=[
            QuestionMarkAdjustment(
                question_id="q1",
                max_marks=4.0,
                provisional_marks=4.0,
                confirmed_marks=q1_marks,
                adjustment_reason="Minor notation slip in intermediate step.",
            ),
            QuestionMarkAdjustment(
                question_id="q2",
                max_marks=2.0,
                provisional_marks=None,
                confirmed_marks=q2_marks,
                adjustment_reason="Partially correct expansion.",
            ),
        ],
        confirmed_total_marks=q1_marks + q2_marks,
        max_marks=6.0,
        teacher_feedback="Good algebra structure; watch constant term sign in Q2.",
        reviewed_at=T_REVIEW_DONE,
    )


def _init_db(tmp_path: Path) -> DatabaseManager:
    db = DatabaseManager(tmp_path / "test_nyayamath.sqlite3")
    db.initialize_schema()
    return db


# ---------------------------------------------------------------------------
# 1. Database Initialization, Schema Constraints & Foreign Keys
# ---------------------------------------------------------------------------


def test_database_initialization_foreign_keys_and_constraints(tmp_path: Path) -> None:
    db = _init_db(tmp_path)
    # Idempotent second initialization succeeds cleanly
    db.initialize_schema()

    with db.read_connection() as conn:
        tables = {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        assert {
            "assignments",
            "submissions",
            "teacher_reviews",
            "released_results",
        }.issubset(tables)
        fk_enabled = conn.execute("PRAGMA foreign_keys;").fetchone()[0]
        assert fk_enabled == 1

    # Foreign key constraint rejects orphan submission referencing non-existent assignment
    with pytest.raises(IntegrityConstraintError):
        with db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO submissions (
                    submission_id, assignment_id, student_id, submitted_at,
                    updated_at, document_metadata_json, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "orphan_sub",
                    "missing_assign",
                    "student_1",
                    T_SUBMIT.isoformat(),
                    T_SUBMIT.isoformat(),
                    _sample_doc_metadata().model_dump_json(),
                    "submitted",
                ),
            )

    # CHECK constraint rejects invalid status at DB layer
    with pytest.raises(IntegrityConstraintError):
        with db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO assignments (
                    assignment_id, teacher_id, title, description,
                    questions_json, total_max_marks, created_at, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                ("a_bad", "t1", "Bad", "", "[]", 4.0, T0.isoformat(), "invalid_status"),
            )


# ---------------------------------------------------------------------------
# 2. Assignment Repository CRUD, Filtering & Availability Transitions
# ---------------------------------------------------------------------------


def test_assignment_repository_crud_filtering_and_status_updates(tmp_path: Path) -> None:
    db = _init_db(tmp_path)
    repo = AssignmentRepository(db)

    a1 = _sample_assignment("assign_01", teacher_id="teacher_1", status=AssignmentStatus.DRAFT)
    a2 = _sample_assignment("assign_02", teacher_id="teacher_2", status=AssignmentStatus.OPEN)

    repo.create(a1)
    repo.create(a2)

    # Duplicate assignment ID rejected
    with pytest.raises(DuplicateRecordError):
        repo.create(a1)

    assert repo.get_by_id("assign_01") == a1
    assert repo.get_by_id("nonexistent") is None
    assert len(repo.list()) == 2
    assert [a.assignment_id for a in repo.list(teacher_id="teacher_1")] == ["assign_01"]
    assert [a.assignment_id for a in repo.list(status=AssignmentStatus.OPEN)] == ["assign_02"]

    # Allowed status transitions: DRAFT -> OPEN -> CLOSED -> ARCHIVED
    opened = repo.update_status("assign_01", AssignmentStatus.OPEN)
    assert opened.status == AssignmentStatus.OPEN
    closed = repo.update_status("assign_01", AssignmentStatus.CLOSED)
    assert closed.status == AssignmentStatus.CLOSED
    archived = repo.update_status("assign_01", AssignmentStatus.ARCHIVED)
    assert archived.status == AssignmentStatus.ARCHIVED

    # Terminal ARCHIVED cannot revert to OPEN
    with pytest.raises(DomainRuleViolationError) as exc:
        repo.update_status("assign_01", AssignmentStatus.OPEN)
    assert exc.value.code == "invalid_assignment_status_transition"

    with pytest.raises(RecordNotFoundError):
        repo.update_status("missing_assign", AssignmentStatus.OPEN)


# ---------------------------------------------------------------------------
# 3. Submission Repository, Duplicate Prevention & Lifecycle Persistence
# ---------------------------------------------------------------------------


def test_submission_create_list_duplicate_rejection_and_invalid_transitions(
    tmp_path: Path,
) -> None:
    db = _init_db(tmp_path)
    assign_repo = AssignmentRepository(db)
    sub_repo = SubmissionRepository(db)

    assign_repo.create(_sample_assignment("assign_01", status=AssignmentStatus.OPEN))
    assign_repo.create(_sample_assignment("assign_closed", status=AssignmentStatus.CLOSED))

    sub1 = sub_repo.create_submission(
        "assign_01",
        submission_id="sub_001",
        student_id="student_1",
        document_metadata=_sample_doc_metadata(),
        submitted_at=T_SUBMIT,
    )
    sub2 = sub_repo.create_submission(
        "assign_01",
        submission_id="sub_002",
        student_id="student_2",
        document_metadata=_sample_doc_metadata(),
        submitted_at=T_SUBMIT + timedelta(minutes=2),
    )

    assert sub_repo.get_by_id("sub_001") == sub1
    assert [s.submission_id for s in sub_repo.list_by_assignment("assign_01")] == [
        "sub_001",
        "sub_002",
    ]
    assert [s.submission_id for s in sub_repo.list_by_student("student_1")] == ["sub_001"]

    # Duplicate student submission rejected via Step 5.1 domain rules
    with pytest.raises(DomainRuleViolationError) as exc_dup:
        sub_repo.create_submission(
            "assign_01",
            submission_id="sub_003",
            student_id="student_1",
            document_metadata=_sample_doc_metadata(),
            submitted_at=T_SUBMIT + timedelta(minutes=5),
        )
    assert exc_dup.value.code == "duplicate_student_submission"

    # Closed assignment rejected
    with pytest.raises(DomainRuleViolationError) as exc_closed:
        sub_repo.create_submission(
            "assign_closed",
            submission_id="sub_004",
            student_id="student_1",
            document_metadata=_sample_doc_metadata(),
            submitted_at=T_SUBMIT,
        )
    assert exc_closed.value.code == "assignment_not_open"

    # Invalid lifecycle transition: cannot attach workflow result before `processing`
    wf = _make_workflow_result("sub_001")
    with pytest.raises(DomainRuleViolationError) as exc_tr:
        sub_repo.record_workflow_preparation("sub_001", wf, updated_at=T_PREP_DONE)
    assert exc_tr.value.code == "invalid_status_transition"
    # Verify state remained untouched in DB
    assert sub_repo.get_by_id("sub_001").status == SubmissionStatus.SUBMITTED  # type: ignore[union-attr]


# ---------------------------------------------------------------------------
# 4. Full Teacher Review, Approval, Release, Student Gating & Cross-Connection Persistence
# ---------------------------------------------------------------------------


def test_full_persisted_review_approval_release_and_cross_connection_durability(
    tmp_path: Path,
) -> None:
    db_file = tmp_path / "durable.sqlite3"
    db1 = DatabaseManager(db_file)
    db1.initialize_schema()

    assign_repo = AssignmentRepository(db1)
    sub_repo = SubmissionRepository(db1)
    review_repo = TeacherReviewRepository(db1)
    student_repo = StudentResultRepository(db1)

    assign_repo.create(_sample_assignment("assign_01", status=AssignmentStatus.OPEN))
    sub = sub_repo.create_submission(
        "assign_01",
        submission_id="sub_001",
        student_id="student_1",
        document_metadata=_sample_doc_metadata(),
        submitted_at=T_SUBMIT,
    )

    # Student blocked while unreleased
    with pytest.raises(DomainRuleViolationError) as exc_unrel:
        student_repo.get_released_result("sub_001", student_id="student_1")
    assert exc_unrel.value.code == "result_not_released"
    assert student_repo.list_released_for_student("student_1") == []

    # Process & record provisional workflow preparation (no raw image bytes in DB!)
    sub_repo.start_processing("sub_001", updated_at=T_PROCESS)
    wf = _make_workflow_result("sub_001")
    prepared = sub_repo.record_workflow_preparation("sub_001", wf, updated_at=T_PREP_DONE)
    assert prepared.status == SubmissionStatus.READY_FOR_TEACHER_REVIEW
    assert prepared.provisional_evaluation is not None
    assert prepared.provisional_evaluation.provisional_awarded_marks == 4.0
    assert prepared.review_package is None  # Raw bytes kept out of SQLite

    # Begin and complete teacher review
    sub_repo.begin_teacher_review("sub_001", teacher_id="teacher_1", started_at=T_REVIEW_START)
    decision = _sample_review("sub_001", q1_marks=3.5, q2_marks=1.5)
    reviewed = review_repo.save_review("sub_001", decision, updated_at=T_REVIEW_DONE)
    assert reviewed.status == SubmissionStatus.REVIEWED
    assert reviewed.teacher_review is not None
    assert len(reviewed.teacher_review.ocr_corrections) == 1
    assert len(reviewed.teacher_review.question_adjustments) == 2

    # Release without teacher approval must fail
    with pytest.raises(DomainRuleViolationError) as exc_unapp:
        review_repo.release_result("sub_001", teacher_id="teacher_1", released_at=T_RELEASE)
    assert exc_unapp.value.code == "review_not_approved"

    # Explicit teacher approval (still unreleased!)
    approved = review_repo.approve_review(
        "sub_001", teacher_id="teacher_1", approved_at=T_APPROVE
    )
    assert approved.status == SubmissionStatus.REVIEWED
    assert approved.teacher_review is not None
    assert approved.teacher_review.is_approved is True
    assert approved.teacher_review.is_released is False

    # Student STILL blocked after approval until explicit release
    with pytest.raises(DomainRuleViolationError):
        student_repo.get_released_result("sub_001", student_id="student_1")

    # Explicit approved release
    released_sub, released_view = review_repo.release_result(
        "sub_001", teacher_id="teacher_1", released_at=T_RELEASE
    )
    assert released_sub.status == SubmissionStatus.RELEASED
    assert released_view.confirmed_total_marks == 5.0

    # Duplicate release rejected
    with pytest.raises(DuplicateRecordError):
        review_repo.release_result(
            "sub_001", teacher_id="teacher_1", released_at=T_RELEASE + timedelta(minutes=1)
        )

    # Verify persistence across a brand-new DatabaseManager connection
    db2 = DatabaseManager(db_file)
    sub_repo_2 = SubmissionRepository(db2)
    review_repo_2 = TeacherReviewRepository(db2)
    student_repo_2 = StudentResultRepository(db2)

    reloaded_sub = sub_repo_2.get_by_id("sub_001")
    assert reloaded_sub is not None
    assert reloaded_sub.status == SubmissionStatus.RELEASED
    assert reloaded_sub.document_metadata == sub.document_metadata
    assert reloaded_sub.provisional_evaluation == prepared.provisional_evaluation

    reloaded_review = review_repo_2.get_by_submission_id("sub_001")
    assert reloaded_review is not None
    assert reloaded_review.ocr_corrections[0].corrected_text == "2x = 6"
    assert reloaded_review.confirmed_total_marks == 5.0
    assert reloaded_review.is_approved is True
    assert reloaded_review.is_released is True

    reloaded_student_view = student_repo_2.get_released_result("sub_001", student_id="student_1")
    assert reloaded_student_view == released_view
    assert len(student_repo_2.list_released_for_student("student_1")) == 1
    # Different student cannot fetch another student's result
    with pytest.raises(RecordNotFoundError):
        student_repo_2.get_released_result("sub_001", student_id="other_student")


# ---------------------------------------------------------------------------
# 5. Transaction Rollback Atomicity
# ---------------------------------------------------------------------------


def test_transaction_rolls_back_completely_on_mid_transaction_failure(
    tmp_path: Path,
) -> None:
    db = _init_db(tmp_path)
    assign_repo = AssignmentRepository(db)
    assign_repo.create(_sample_assignment("assign_01", status=AssignmentStatus.OPEN))

    # Simulate a multi-statement transaction that fails after the first write
    with pytest.raises(RuntimeError, match="Simulated crash"):
        with db.transaction() as conn:
            conn.execute(
                "UPDATE assignments SET status = ? WHERE assignment_id = ?",
                (AssignmentStatus.CLOSED.value, "assign_01"),
            )
            raise RuntimeError("Simulated crash mid-transaction")

    # Verify the first write was completely rolled back
    reloaded = assign_repo.get_by_id("assign_01")
    assert reloaded is not None
    assert reloaded.status == AssignmentStatus.OPEN
