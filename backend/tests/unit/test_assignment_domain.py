"""Unit tests for Phase 5 Step 5.1: Assignment and Submission Domain Models & Lifecycle."""

from datetime import datetime, timedelta, timezone
from io import BytesIO

import pytest
from PIL import Image, ImageDraw
from pydantic import ValidationError

from app.document_processing import DocumentFormat, validate_document
from app.domain import (
    Assignment,
    AssignmentQuestion,
    AssignmentStatus,
    DomainRuleViolationError,
    OCRCorrection,
    QuestionMarkAdjustment,
    StudentReleasedResult,
    StudentSubmission,
    SubmissionDocumentMetadata,
    SubmissionStatus,
    TeacherReviewDecision,
    VALID_SUBMISSION_TRANSITIONS,
    approve_teacher_review,
    assert_valid_transition,
    begin_teacher_review,
    build_student_result_view,
    complete_teacher_review,
    create_student_submission,
    is_valid_transition,
    record_workflow_preparation,
    release_submission_result,
    start_submission_processing,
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
    OCRProviderType,
    OCRRecognitionResult,
    OCRStatus,
    OCRTextBlock,
)

# Deterministic UTC timestamps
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
    *,
    status: AssignmentStatus = AssignmentStatus.OPEN,
    due_at: datetime | None = T_DUE,
) -> Assignment:
    rubric_q1 = _sample_rubric("q1", 4.0)
    return Assignment(
        assignment_id="assign_algebra_01",
        teacher_id="teacher_1",
        title="Linear Equations Practice",
        description="Solve linear equations showing all intermediate steps.",
        questions=[
            AssignmentQuestion(
                question_id="q1",
                prompt="Solve 2x + 4 = 10",
                max_marks=4.0,
                rubric=rubric_q1,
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
        due_at=due_at,
        status=status,
    )


def _sample_doc_metadata() -> SubmissionDocumentMetadata:
    return SubmissionDocumentMetadata(
        filename="student_algebra_page1.png",
        source_format=DocumentFormat.PNG,
        mime_type="image/png",
        file_size_bytes=4096,
        page_count=1,
        document_sha256="a" * 64,
    )


def _make_png_bytes() -> bytes:
    img = Image.new("RGB", (320, 160), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.rectangle([20, 20, 300, 140], outline=(0, 0, 0), width=3)
    draw.line([40, 80, 280, 80], fill=(0, 0, 0), width=3)
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


class _FailingOCRProvider:
    @property
    def provider_type(self) -> OCRProviderType:
        return OCRProviderType.MOCK

    def recognize(self, request) -> OCRRecognitionResult:
        return OCRRecognitionResult(
            submission_id=request.submission_id,
            status=OCRStatus.FAILED,
            provider=OCRProviderType.MOCK,
            is_mock=True,
            page_count=0,
            pages=[],
            error_code="ocr_provider_unavailable",
            error_message="Provider temporarily unavailable.",
            requires_human_review=True,
        )


def _make_workflow_result(
    submission_id: str,
    *,
    ocr_status: OCRStatus = OCRStatus.COMPLETED,
    blocks: list[OCRTextBlock] | None = None,
):
    png_bytes = _make_png_bytes()
    validation = validate_document(
        png_bytes,
        filename="student_algebra_page1.png",
        content_type="image/png",
    )
    assert validation.is_valid
    rubric = _sample_rubric("q1", 4.0)

    if ocr_status == OCRStatus.COMPLETED:
        page_blocks = blocks if blocks is not None else [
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
                    extracted_text="\n".join(b.text for b in page_blocks),
                    blocks=page_blocks,
                    confidence=0.95,
                )
            ]
        )
    elif ocr_status == OCRStatus.EMPTY:
        provider = MockOCRProvider(canned_pages=None)
    else:
        provider = _FailingOCRProvider()

    return prepare_assignment_for_teacher_review(
        png_bytes,
        validation,
        rubric,
        provider,
        submission_id=submission_id,
    )


def _sample_review_decision(
    submission_id: str = "sub_001",
    *,
    teacher_id: str = "teacher_1",
    q1_marks: float = 4.0,
    q2_marks: float = 1.5,
) -> TeacherReviewDecision:
    return TeacherReviewDecision(
        review_id="rev_001",
        submission_id=submission_id,
        teacher_id=teacher_id,
        ocr_corrections=[
            OCRCorrection(
                page_index=0,
                page_number=1,
                block_reading_order=1,
                original_ocr_text="2x = b",
                corrected_text="2x = 6",
                note="Handwritten 6 misread as b",
            )
        ],
        question_adjustments=[
            QuestionMarkAdjustment(
                question_id="q1",
                max_marks=4.0,
                provisional_marks=4.0,
                confirmed_marks=q1_marks,
                adjustment_reason="Verified all algebraic transitions.",
            ),
            QuestionMarkAdjustment(
                question_id="q2",
                max_marks=2.0,
                provisional_marks=None,
                confirmed_marks=q2_marks,
                adjustment_reason="Minor arithmetic slip on constant term.",
            ),
        ],
        confirmed_total_marks=q1_marks + q2_marks,
        max_marks=6.0,
        teacher_feedback="Clear linear equation steps; review binomial expansion constant term.",
        reviewed_at=T_REVIEW_DONE,
    )


# ---------------------------------------------------------------------------
# 1 & 2. Assignment Domain Validation
# ---------------------------------------------------------------------------


def test_valid_assignment_creation_and_json_roundtrip() -> None:
    assignment = _sample_assignment()
    assert assignment.assignment_id == "assign_algebra_01"
    assert assignment.total_max_marks == 6.0
    assert assignment.questions[0].rubric_version_id == "rubric_v1"
    assert assignment.can_accept_submission(T_SUBMIT) is True
    assert assignment.can_accept_submission(T_DUE) is True
    assert assignment.can_accept_submission(T_DUE + timedelta(seconds=1)) is False
    assert assignment.get_question("q1") is not None
    assert assignment.get_question("missing") is None

    # JSON round-trip
    dumped = assignment.model_dump_json()
    restored = Assignment.model_validate_json(dumped)
    assert restored == assignment


def test_invalid_assignment_rejected() -> None:
    # Empty title
    with pytest.raises(ValidationError):
        Assignment(
            assignment_id="a1",
            teacher_id="t1",
            title="   ",
            questions=[AssignmentQuestion(question_id="q1", prompt="Solve x=1", max_marks=2.0)],
            total_max_marks=2.0,
            created_at=T0,
        )

    # Duplicate question IDs
    with pytest.raises(ValidationError, match="Duplicate question_id"):
        Assignment(
            assignment_id="a1",
            teacher_id="t1",
            title="Test",
            questions=[
                AssignmentQuestion(question_id="q1", prompt="Q1", max_marks=2.0),
                AssignmentQuestion(question_id="q1", prompt="Q1 dup", max_marks=2.0),
            ],
            total_max_marks=4.0,
            created_at=T0,
        )

    # Total max marks mismatch
    with pytest.raises(ValidationError, match="total_max_marks"):
        Assignment(
            assignment_id="a1",
            teacher_id="t1",
            title="Test",
            questions=[AssignmentQuestion(question_id="q1", prompt="Q1", max_marks=2.0)],
            total_max_marks=5.0,
            created_at=T0,
        )

    # Invalid deadline (due_at <= created_at) and naive datetime
    with pytest.raises(ValidationError, match="strictly after"):
        _sample_assignment(due_at=T0)
    with pytest.raises(ValidationError, match="timezone-aware"):
        _sample_assignment(due_at=datetime(2026, 5, 10, 12, 0))

    # Attached rubric question_id mismatch
    with pytest.raises(ValidationError, match="does not match"):
        AssignmentQuestion(
            question_id="q9",
            prompt="Solve",
            max_marks=4.0,
            rubric=_sample_rubric("q1", 4.0),
        )

    # Extra fields forbidden
    with pytest.raises(ValidationError):
        AssignmentQuestion(
            question_id="q1",
            prompt="Solve",
            max_marks=2.0,
            unexpected_field="nope",  # type: ignore[call-arg]
        )


# ---------------------------------------------------------------------------
# 3, 4 & 5. Student Submission Creation & Eligibility
# ---------------------------------------------------------------------------


def test_student_submission_creation_and_rejection_rules() -> None:
    open_assignment = _sample_assignment(status=AssignmentStatus.OPEN)
    meta = _sample_doc_metadata()

    # Valid submission
    sub = create_student_submission(
        open_assignment,
        submission_id="sub_001",
        student_id="student_42",
        document_metadata=meta,
        submitted_at=T_SUBMIT,
    )
    assert sub.status == SubmissionStatus.SUBMITTED
    assert sub.teacher_review is None
    assert sub.review_package is None
    # Verify SubmissionDocumentMetadata carries no raw bytes field
    assert "image_bytes" not in SubmissionDocumentMetadata.model_fields
    assert "content" not in SubmissionDocumentMetadata.model_fields

    # Duplicate student submission rejected
    with pytest.raises(DomainRuleViolationError) as exc_dup:
        create_student_submission(
            open_assignment,
            submission_id="sub_002",
            student_id="student_42",
            document_metadata=meta,
            submitted_at=T_SUBMIT + timedelta(minutes=5),
            existing_submissions=[sub],
        )
    assert exc_dup.value.code == "duplicate_student_submission"

    # Closed / draft / archived assignment rejected
    for closed_status in (
        AssignmentStatus.DRAFT,
        AssignmentStatus.CLOSED,
        AssignmentStatus.ARCHIVED,
    ):
        unavailable = _sample_assignment(status=closed_status)
        with pytest.raises(DomainRuleViolationError) as exc_status:
            create_student_submission(
                unavailable,
                submission_id="sub_003",
                student_id="student_99",
                document_metadata=meta,
                submitted_at=T_SUBMIT,
            )
        assert exc_status.value.code == "assignment_not_open"

    # Past deadline rejected
    with pytest.raises(DomainRuleViolationError) as exc_late:
        create_student_submission(
            open_assignment,
            submission_id="sub_004",
            student_id="student_99",
            document_metadata=meta,
            submitted_at=T_DUE + timedelta(minutes=1),
        )
    assert exc_late.value.code == "submission_past_deadline"

    # Path traversal in filename rejected
    with pytest.raises(ValidationError, match="safe basename"):
        SubmissionDocumentMetadata(
            filename="../secret.pdf",
            source_format=DocumentFormat.PDF,
            mime_type="application/pdf",
            file_size_bytes=1024,
            page_count=1,
        )


# ---------------------------------------------------------------------------
# 6 & 7. Explicit Submission Lifecycle State Machine
# ---------------------------------------------------------------------------


def test_valid_and_invalid_lifecycle_transitions() -> None:
    assert is_valid_transition(SubmissionStatus.SUBMITTED, SubmissionStatus.PROCESSING)
    assert is_valid_transition(
        SubmissionStatus.PROCESSING, SubmissionStatus.READY_FOR_TEACHER_REVIEW
    )
    assert is_valid_transition(
        SubmissionStatus.NEEDS_MANUAL_TRANSCRIPTION, SubmissionStatus.REVIEW_IN_PROGRESS
    )
    assert is_valid_transition(
        SubmissionStatus.EVALUATION_UNAVAILABLE, SubmissionStatus.REVIEW_IN_PROGRESS
    )
    assert is_valid_transition(SubmissionStatus.REVIEW_IN_PROGRESS, SubmissionStatus.REVIEWED)
    assert is_valid_transition(SubmissionStatus.REVIEWED, SubmissionStatus.RELEASED)
    assert is_valid_transition(SubmissionStatus.REVIEWED, SubmissionStatus.REVIEW_IN_PROGRESS)

    # Disallowed shortcuts and terminal state violations
    disallowed = [
        (SubmissionStatus.SUBMITTED, SubmissionStatus.REVIEWED),
        (SubmissionStatus.SUBMITTED, SubmissionStatus.RELEASED),
        (SubmissionStatus.PROCESSING, SubmissionStatus.REVIEWED),
        (SubmissionStatus.PROCESSING, SubmissionStatus.RELEASED),
        (SubmissionStatus.READY_FOR_TEACHER_REVIEW, SubmissionStatus.REVIEWED),
        (SubmissionStatus.READY_FOR_TEACHER_REVIEW, SubmissionStatus.RELEASED),
        (SubmissionStatus.REVIEW_IN_PROGRESS, SubmissionStatus.RELEASED),
        (SubmissionStatus.RELEASED, SubmissionStatus.REVIEW_IN_PROGRESS),
        (SubmissionStatus.RELEASED, SubmissionStatus.REVIEWED),
    ]
    for src, dst in disallowed:
        assert not is_valid_transition(src, dst)
        with pytest.raises(DomainRuleViolationError) as exc:
            assert_valid_transition(src, dst)
        assert exc.value.code == "invalid_status_transition"

    # Every SubmissionStatus is represented in VALID_SUBMISSION_TRANSITIONS
    assert set(VALID_SUBMISSION_TRANSITIONS.keys()) == set(SubmissionStatus)


# ---------------------------------------------------------------------------
# 8, 9, 10, 11, 12, 13, 14 & 15. End-to-End Lifecycle, Teacher Authority & Evidence Preservation
# ---------------------------------------------------------------------------


def test_full_teacher_assisted_lifecycle_preserves_evidence_and_blocks_premature_student_access() -> None:
    assignment = _sample_assignment()
    sub = create_student_submission(
        assignment,
        submission_id="sub_001",
        student_id="student_42",
        document_metadata=_sample_doc_metadata(),
        submitted_at=T_SUBMIT,
    )

    # Student cannot view unreleased submission
    with pytest.raises(DomainRuleViolationError) as exc_unreleased:
        build_student_result_view(sub)
    assert exc_unreleased.value.code == "result_not_released"

    # Start processing and attach OCR/evaluation workflow result
    processing_sub = start_submission_processing(sub, updated_at=T_PROCESS)
    workflow_res = _make_workflow_result("sub_001", ocr_status=OCRStatus.COMPLETED)
    ready_sub = record_workflow_preparation(
        processing_sub,
        workflow_res,
        updated_at=T_PREP_DONE,
    )

    # OCR/evaluation completion NEVER marks submission reviewed or released
    assert ready_sub.status == SubmissionStatus.READY_FOR_TEACHER_REVIEW
    assert ready_sub.teacher_review is None
    assert ready_sub.review_package is not None
    assert ready_sub.provisional_evaluation is not None
    assert ready_sub.provisional_evaluation.is_provisional is True
    assert ready_sub.provisional_evaluation.is_teacher_approved is False
    assert ready_sub.provisional_evaluation.is_published is False
    assert ready_sub.provisional_evaluation.provisional_awarded_marks == 4.0

    # Student still blocked while ready for teacher review
    with pytest.raises(DomainRuleViolationError):
        build_student_result_view(ready_sub)

    # Teacher begins and completes review
    in_review_sub = begin_teacher_review(
        ready_sub,
        teacher_id="teacher_1",
        started_at=T_REVIEW_START,
    )
    assert in_review_sub.status == SubmissionStatus.REVIEW_IN_PROGRESS
    assert in_review_sub.active_reviewer_id == "teacher_1"

    decision = _sample_review_decision("sub_001", q1_marks=3.5, q2_marks=1.5)
    reviewed_sub = complete_teacher_review(
        in_review_sub,
        decision,
        assignment=assignment,
        updated_at=T_REVIEW_DONE,
    )
    assert reviewed_sub.status == SubmissionStatus.REVIEWED
    assert reviewed_sub.teacher_review is not None
    assert reviewed_sub.teacher_review.confirmed_total_marks == 5.0
    assert reviewed_sub.teacher_review.is_approved is False
    assert reviewed_sub.teacher_review.is_released is False

    # Cannot release before explicit approval
    with pytest.raises(DomainRuleViolationError) as exc_not_approved:
        release_submission_result(
            reviewed_sub,
            teacher_id="teacher_1",
            released_at=T_RELEASE,
        )
    assert exc_not_approved.value.code == "review_not_approved"

    # Explicit teacher approval (still not released!)
    approved_sub = approve_teacher_review(
        reviewed_sub,
        teacher_id="teacher_1",
        approved_at=T_APPROVE,
    )
    assert approved_sub.status == SubmissionStatus.REVIEWED
    assert approved_sub.teacher_review is not None
    assert approved_sub.teacher_review.is_approved is True
    assert approved_sub.teacher_review.is_released is False

    # Student STILL blocked after approval until explicit release
    with pytest.raises(DomainRuleViolationError):
        build_student_result_view(approved_sub)

    # Explicit teacher release
    released_sub = release_submission_result(
        approved_sub,
        teacher_id="teacher_1",
        released_at=T_RELEASE,
    )
    assert released_sub.status == SubmissionStatus.RELEASED
    assert released_sub.teacher_review is not None
    assert released_sub.teacher_review.is_approved is True
    assert released_sub.teacher_review.is_released is True

    # Original submission metadata & provisional evaluation evidence remain untouched!
    assert released_sub.document_metadata == sub.document_metadata
    assert released_sub.provisional_evaluation == ready_sub.provisional_evaluation
    assert released_sub.review_package is not None
    assert (
        released_sub.review_package.provisional_awarded_marks
        == ready_sub.review_package.provisional_awarded_marks
    )
    # Original input objects were never mutated in place
    assert sub.status == SubmissionStatus.SUBMITTED
    assert ready_sub.status == SubmissionStatus.READY_FOR_TEACHER_REVIEW
    assert reviewed_sub.teacher_review.is_approved is False

    # Student result view now succeeds and exposes ONLY teacher-confirmed marks & feedback
    student_view = build_student_result_view(released_sub)
    assert isinstance(student_view, StudentReleasedResult)
    assert student_view.confirmed_total_marks == 5.0
    assert student_view.max_marks == 6.0
    assert student_view.is_teacher_approved is True
    assert student_view.is_released is True
    assert student_view.reviewed_by_teacher_id == "teacher_1"
    assert len(student_view.question_results) == 2

    # JSON round-trip for full released submission & student view
    restored_sub = StudentSubmission.model_validate_json(released_sub.model_dump_json())
    assert restored_sub.status == SubmissionStatus.RELEASED
    assert restored_sub.teacher_review == released_sub.teacher_review
    restored_view = StudentReleasedResult.model_validate_json(student_view.model_dump_json())
    assert restored_view == student_view


def test_failed_and_empty_ocr_remain_eligible_for_manual_teacher_review() -> None:
    assignment = _sample_assignment()
    for idx, (ocr_status, expected_sub_status) in enumerate(
        [
            (OCRStatus.EMPTY, SubmissionStatus.NEEDS_MANUAL_TRANSCRIPTION),
            (OCRStatus.FAILED, SubmissionStatus.EVALUATION_UNAVAILABLE),
        ],
        start=1,
    ):
        sub_id = f"sub_manual_{idx}"
        sub = create_student_submission(
            assignment,
            submission_id=sub_id,
            student_id=f"student_{idx}",
            document_metadata=_sample_doc_metadata(),
            submitted_at=T_SUBMIT,
        )
        proc = start_submission_processing(sub, updated_at=T_PROCESS)
        wf = _make_workflow_result(sub_id, ocr_status=ocr_status)
        prepared = record_workflow_preparation(proc, wf, updated_at=T_PREP_DONE)
        assert prepared.status == expected_sub_status
        assert prepared.teacher_review is None

        # Teacher can manually review, approve, and release despite OCR empty/failure
        in_review = begin_teacher_review(
            prepared,
            teacher_id="teacher_1",
            started_at=T_REVIEW_START,
        )
        reviewed = complete_teacher_review(
            in_review,
            _sample_review_decision(sub_id, q1_marks=3.0, q2_marks=2.0),
            assignment=assignment,
            updated_at=T_REVIEW_DONE,
        )
        approved = approve_teacher_review(
            reviewed,
            teacher_id="teacher_1",
            approved_at=T_APPROVE,
        )
        released = release_submission_result(
            approved,
            teacher_id="teacher_1",
            released_at=T_RELEASE,
        )
        view = build_student_result_view(released)
        assert view.confirmed_total_marks == 5.0


def test_teacher_review_decision_and_correction_validation() -> None:
    # OCR correction page_number mismatch rejected
    with pytest.raises(ValidationError, match="page_number"):
        OCRCorrection(
            page_index=0,
            page_number=2,
            original_ocr_text="2x = 6",
            corrected_text="2x = 8",
        )

    # Question confirmed_marks > max_marks rejected
    with pytest.raises(ValidationError, match="cannot exceed max_marks"):
        QuestionMarkAdjustment(
            question_id="q1",
            max_marks=4.0,
            confirmed_marks=4.5,
        )

    # Released without approval rejected at model level
    with pytest.raises(ValidationError, match="explicitly approved"):
        TeacherReviewDecision(
            review_id="rev_bad",
            submission_id="sub_001",
            teacher_id="teacher_1",
            question_adjustments=[
                QuestionMarkAdjustment(question_id="q1", max_marks=4.0, confirmed_marks=4.0)
            ],
            confirmed_total_marks=4.0,
            max_marks=4.0,
            teacher_feedback="Good work",
            reviewed_at=T_REVIEW_DONE,
            is_approved=False,
            is_released=True,
            released_at=T_RELEASE,
        )

    # Submission cannot be constructed as REVIEWED without teacher_review
    with pytest.raises(ValidationError, match="teacher_review is required"):
        StudentSubmission(
            submission_id="sub_bad",
            assignment_id="assign_algebra_01",
            student_id="student_1",
            submitted_at=T_SUBMIT,
            updated_at=T_REVIEW_DONE,
            document_metadata=_sample_doc_metadata(),
            status=SubmissionStatus.REVIEWED,
        )
