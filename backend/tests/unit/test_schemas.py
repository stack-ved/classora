"""Unit tests for Pydantic data contracts, validation rules, No Silent Zero, and serialization."""

import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest
from pydantic import ValidationError

# Ensure backend root is on sys.path regardless of execution working directory
backend_dir = Path(__file__).resolve().parent.parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.schemas import (
    BoundingBox,
    ConfidenceInfo,
    ErrorResponse,
    EvaluationResult,
    EvaluationStatus,
    EvidenceReference,
    HealthResponse,
    MathematicalEvidence,
    MathSubmission,
    ReadinessResponse,
    RecognizedStep,
    ReviewReason,
    SubmissionMetadata,
    SubmissionSource,
    SystemInfoResponse,
    VerificationStatus,
)


def test_valid_submission_schemas_handwritten_and_text() -> None:
    """Verify valid handwritten, printed, and text submissions parse and serialize cleanly."""
    ts = datetime(2026, 10, 30, 10, 0, tzinfo=timezone.utc)
    handwritten = MathSubmission(
        submission_id="sub_001",
        question_id="q-1a",
        exam_id="exam:2026:alg1",
        student_answer=None,
        source=SubmissionSource.HANDWRITTEN_IMAGE,
        metadata=SubmissionMetadata(
            page_number=1,
            total_pages=3,
            submitted_at=ts,
            language="en",
            grade_level=9,
        ),
    )
    assert handwritten.student_answer is None
    assert handwritten.source == SubmissionSource.HANDWRITTEN_IMAGE
    assert handwritten.metadata.grade_level == 9

    text_sub = MathSubmission(
        submission_id="sub_002",
        question_id="q-2",
        student_answer="2x + 3 = 11 => x = 4",
        source=SubmissionSource.TEXT_INPUT,
    )
    assert text_sub.student_answer == "2x + 3 = 11 => x = 4"
    assert text_sub.metadata.language == "en"


def test_submission_validation_errors() -> None:
    """Verify missing required fields, bad IDs, extra fields, and invalid bounds are rejected."""
    # Missing required fields
    with pytest.raises(ValidationError):
        MathSubmission(submission_id="sub_1", source=SubmissionSource.TEXT_INPUT)  # type: ignore[call-arg]

    # Invalid identifier format
    with pytest.raises(ValidationError):
        MathSubmission(
            submission_id="invalid id with spaces!",
            question_id="q1",
            source=SubmissionSource.HANDWRITTEN_PDF,
        )

    # Extra unknown fields forbidden by NyayaBaseSchema
    with pytest.raises(ValidationError):
        MathSubmission(
            submission_id="sub_1",
            question_id="q1",
            source=SubmissionSource.HANDWRITTEN_PDF,
            unexpected_secret="should_fail",  # type: ignore[call-arg]
        )

    # TEXT_INPUT requires non-empty student_answer
    with pytest.raises(ValidationError, match="student_answer is required"):
        MathSubmission(
            submission_id="sub_1",
            question_id="q1",
            student_answer=None,
            source=SubmissionSource.TEXT_INPUT,
        )

    # Empty string answer rejected (use None for unreadable/untranscribed)
    with pytest.raises(ValidationError, match="student_answer must be non-empty"):
        MathSubmission(
            submission_id="sub_1",
            question_id="q1",
            student_answer="   ",
            source=SubmissionSource.HANDWRITTEN_IMAGE,
        )

    # Invalid page bounds and out-of-scope grade level
    with pytest.raises(ValidationError, match="page_number cannot exceed total_pages"):
        SubmissionMetadata(page_number=4, total_pages=2)

    with pytest.raises(ValidationError):
        SubmissionMetadata(grade_level=12)


def test_evidence_and_bounding_box_validation() -> None:
    """Verify valid evidence structures and rejection of out-of-bounds boxes or confidence."""
    box = BoundingBox(x=0.1, y=0.2, width=0.5, height=0.25)
    ref = EvidenceReference(
        reference_id="ref_1",
        page_number=1,
        bounding_box=box,
        excerpt="2x = 8",
    )
    step = RecognizedStep(
        step_id="step_1",
        step_number=1,
        raw_text="2x = 8",
        normalized_expression="Eq(2*x, 8)",
        recognition_confidence=0.94,
        reference=ref,
    )
    evidence = MathematicalEvidence(
        evidence_id="ev_1",
        criterion_id="crit_1",
        recognized_steps=[step],
        supporting_reasoning="Subtracted 3 from both sides accurately.",
        references=[ref],
        verification_status=VerificationStatus.VERIFIED,
    )
    assert evidence.verification_status == VerificationStatus.VERIFIED
    assert len(evidence.recognized_steps) == 1

    # Bounding box exceeding normalized page bounds
    with pytest.raises(ValidationError, match="x \\+ width"):
        BoundingBox(x=0.8, y=0.1, width=0.3, height=0.2)

    with pytest.raises(ValidationError, match="y \\+ height"):
        BoundingBox(x=0.1, y=0.9, width=0.2, height=0.2)

    # Confidence out of [0.0, 1.0] or NaN
    with pytest.raises(ValidationError):
        RecognizedStep(
            step_id="step_bad",
            step_number=1,
            raw_text="x = 4",
            recognition_confidence=1.2,
        )

    with pytest.raises(ValidationError):
        RecognizedStep(
            step_id="step_nan",
            step_number=1,
            raw_text="x = 4",
            recognition_confidence=math.nan,
        )


def test_no_silent_zero_for_unreadable_unsupported_and_pending() -> None:
    """Verify No Silent Zero: unreadable, unsupported, and pending cannot silently receive 0."""
    # Valid unreadable submission: awarded_marks=None, requires_human_review=True
    unreadable = EvaluationResult(
        submission_id="sub_10",
        question_id="q_1",
        rubric_version_id="rubric_v1",
        status=EvaluationStatus.UNREADABLE,
        awarded_marks=None,
        max_marks=5.0,
        requires_human_review=True,
        review_reasons=[ReviewReason.UNREADABLE_HANDWRITING],
        explanation="Handwriting on page 1 is illegible; held for teacher inspection.",
    )
    assert unreadable.awarded_marks is None
    assert unreadable.requires_human_review is True

    # Reject silent zero on UNREADABLE
    with pytest.raises(ValidationError, match="No Silent Zero"):
        EvaluationResult(
            submission_id="sub_10",
            question_id="q_1",
            rubric_version_id="rubric_v1",
            status=EvaluationStatus.UNREADABLE,
            awarded_marks=0.0,
            max_marks=5.0,
            requires_human_review=True,
            explanation="Attempting silent zero on unreadable script.",
        )

    # Reject UNREADABLE without human review
    with pytest.raises(ValidationError, match="requires_human_review must be True"):
        EvaluationResult(
            submission_id="sub_10",
            question_id="q_1",
            rubric_version_id="rubric_v1",
            status=EvaluationStatus.UNREADABLE,
            awarded_marks=None,
            max_marks=5.0,
            requires_human_review=False,
            explanation="Missing human review flag.",
        )

    # Valid UNSUPPORTED_MATH
    unsupported = EvaluationResult(
        submission_id="sub_11",
        question_id="q_2",
        rubric_version_id="rubric_v1",
        status=EvaluationStatus.UNSUPPORTED_MATH,
        awarded_marks=None,
        max_marks=4.0,
        requires_human_review=True,
        review_reasons=[ReviewReason.UNSUPPORTED_MATHEMATICS],
        explanation="Submission uses calculus notation outside grades 8-10 algebra scope.",
    )
    assert unsupported.awarded_marks is None
    assert unsupported.requires_human_review is True

    # Reject silent zero on UNSUPPORTED_MATH
    with pytest.raises(ValidationError, match="No Silent Zero"):
        EvaluationResult(
            submission_id="sub_11",
            question_id="q_2",
            rubric_version_id="rubric_v1",
            status=EvaluationStatus.UNSUPPORTED_MATH,
            awarded_marks=0.0,
            max_marks=4.0,
            requires_human_review=True,
            explanation="Attempting silent zero on unsupported math.",
        )

    # Valid PENDING evaluation (not yet evaluated -> marks must be None)
    pending = EvaluationResult(
        submission_id="sub_12",
        question_id="q_3",
        rubric_version_id="rubric_v1",
        status=EvaluationStatus.PENDING,
        awarded_marks=None,
        max_marks=5.0,
        explanation="Queued for evaluation against locked rubric version.",
    )
    assert pending.awarded_marks is None

    # Reject numeric marks on PENDING
    with pytest.raises(ValidationError, match="must be None when status is 'pending'"):
        EvaluationResult(
            submission_id="sub_12",
            question_id="q_3",
            rubric_version_id="rubric_v1",
            status=EvaluationStatus.PENDING,
            awarded_marks=0.0,
            max_marks=5.0,
            explanation="Pending cannot carry zero marks.",
        )


def test_legitimate_zero_and_needs_review_evaluations() -> None:
    """Verify legitimate 0.0 evaluated score is distinct from null-mark uncertain states."""
    legitimate_zero = EvaluationResult(
        submission_id="sub_20",
        question_id="q_1",
        rubric_version_id="rubric_v1",
        status=EvaluationStatus.EVALUATED,
        awarded_marks=0.0,
        max_marks=4.0,
        confidence=ConfidenceInfo(overall=0.98, recognition=0.99, verification=1.0),
        requires_human_review=False,
        explanation="Clearly transcribed equation is algebraically incorrect at all rubric criteria.",
    )
    assert legitimate_zero.awarded_marks == 0.0
    assert legitimate_zero.status == EvaluationStatus.EVALUATED

    uncertain_review = EvaluationResult(
        submission_id="sub_21",
        question_id="q_1",
        rubric_version_id="rubric_v1",
        status=EvaluationStatus.NEEDS_REVIEW,
        awarded_marks=None,
        max_marks=4.0,
        confidence=ConfidenceInfo(overall=0.45, recognition=0.45),
        requires_human_review=True,
        review_reasons=[ReviewReason.LOW_CONFIDENCE],
        explanation="Low transcription confidence; marks left null pending teacher review.",
    )
    assert uncertain_review.awarded_marks is None
    assert uncertain_review.requires_human_review is True


def test_invalid_evaluation_numeric_ranges_and_states() -> None:
    """Verify invalid mark ranges, confidence ranges, and inconsistent states fail validation."""
    # awarded_marks > max_marks
    with pytest.raises(ValidationError, match="awarded_marks cannot exceed max_marks"):
        EvaluationResult(
            submission_id="sub_30",
            question_id="q_1",
            rubric_version_id="rubric_v1",
            status=EvaluationStatus.EVALUATED,
            awarded_marks=6.0,
            max_marks=5.0,
            explanation="Exceeds max marks.",
        )

    # Negative awarded_marks
    with pytest.raises(ValidationError):
        EvaluationResult(
            submission_id="sub_30",
            question_id="q_1",
            rubric_version_id="rubric_v1",
            status=EvaluationStatus.EVALUATED,
            awarded_marks=-1.0,
            max_marks=5.0,
            explanation="Negative marks invalid.",
        )

    # Non-positive max_marks
    with pytest.raises(ValidationError):
        EvaluationResult(
            submission_id="sub_30",
            question_id="q_1",
            rubric_version_id="rubric_v1",
            status=EvaluationStatus.EVALUATED,
            awarded_marks=0.0,
            max_marks=0.0,
            explanation="Zero max marks invalid.",
        )

    # EVALUATED without awarded_marks
    with pytest.raises(ValidationError, match="awarded_marks is required"):
        EvaluationResult(
            submission_id="sub_30",
            question_id="q_1",
            rubric_version_id="rubric_v1",
            status=EvaluationStatus.EVALUATED,
            awarded_marks=None,
            max_marks=5.0,
            explanation="Missing awarded marks.",
        )

    # NEEDS_REVIEW without requires_human_review=True
    with pytest.raises(ValidationError, match="requires_human_review must be True"):
        EvaluationResult(
            submission_id="sub_30",
            question_id="q_1",
            rubric_version_id="rubric_v1",
            status=EvaluationStatus.NEEDS_REVIEW,
            awarded_marks=None,
            max_marks=5.0,
            requires_human_review=False,
            explanation="Needs review flag missing.",
        )

    # review_reasons provided while requires_human_review=False
    with pytest.raises(ValidationError, match="requires_human_review must be True"):
        EvaluationResult(
            submission_id="sub_30",
            question_id="q_1",
            rubric_version_id="rubric_v1",
            status=EvaluationStatus.EVALUATED,
            awarded_marks=3.0,
            max_marks=5.0,
            requires_human_review=False,
            review_reasons=[ReviewReason.ALTERNATIVE_METHOD],
            explanation="Inconsistent review flag.",
        )

    # Invalid confidence value
    with pytest.raises(ValidationError):
        ConfidenceInfo(overall=-0.1)


def test_json_serialization_roundtrip_and_existing_schema_compatibility() -> None:
    """Verify full JSON serialization roundtrip and backwards compatibility of existing schemas."""
    result = EvaluationResult(
        submission_id="sub_40",
        question_id="q_4",
        rubric_version_id="rubric_v2",
        status=EvaluationStatus.EVALUATED,
        awarded_marks=3.5,
        max_marks=5.0,
        confidence=ConfidenceInfo(overall=0.92, recognition=0.95, verification=0.9),
        explanation="Correct factorization and root extraction with minor arithmetic slip.",
        evidence=[
            MathematicalEvidence(
                evidence_id="ev_40",
                criterion_id="crit_2",
                recognized_steps=[
                    RecognizedStep(
                        step_id="s_1",
                        step_number=1,
                        raw_text="(x - 2)(x - 3) = 0",
                        normalized_expression="Eq((x - 2)*(x - 3), 0)",
                        recognition_confidence=0.95,
                    )
                ],
                supporting_reasoning="Factored quadratic expression accurately.",
                verification_status=VerificationStatus.VERIFIED,
            )
        ],
    )

    raw_json = result.model_dump_json()
    parsed = json.loads(raw_json)
    assert parsed["status"] == "evaluated"
    assert parsed["awarded_marks"] == 3.5
    assert parsed["max_marks"] == 5.0
    assert parsed["evidence"][0]["verification_status"] == "verified"

    restored = EvaluationResult.model_validate_json(raw_json)
    assert restored == result

    # Existing schemas remain intact and compatible
    health = HealthResponse(status="healthy", service="NyayaMath AI", version="0.1.0")
    info = SystemInfoResponse(
        application="NyayaMath AI",
        version="0.1.0",
        environment="development",
        api_prefix="/api/v1",
        debug=True,
    )
    readiness = ReadinessResponse(
        status="ready",
        application_ready=True,
        environment="development",
        version="0.1.0",
        checks={"application": "ok", "configuration": "ok"},
        external_integrations={
            "gemini": "not_implemented",
            "supabase": "not_implemented",
            "database": "not_implemented",
        },
    )
    err = ErrorResponse(error="http_error", detail="Not Found")

    assert health.status == "healthy"
    assert info.api_prefix == "/api/v1"
    assert readiness.application_ready is True
    assert err.error == "http_error"
