"""Unified backend workflow preparing a student assignment for teacher review.

Orchestrates existing verified components without duplicating logic:
    1. Input & rubric validation
    2. prepare_document_for_ocr(...)          [Phase 3]
    3. OCRRecognitionRequest -> OCRProvider   [Step 4.1–4.2]
    4. validate_provider_response(...)        [Step 4.1]
    5. evaluate_ocr_recognition(...)          [Step 4.3 -> Phase 2 evaluate_submission]
    6. TeacherReviewPackage assembly          [Step 4.4]

Product safeguard:
- Every result is strictly provisional (`is_provisional=True`), requires teacher review
  (`requires_teacher_review=True`), is never teacher-approved (`is_teacher_approved=False`),
  and is never published (`is_published=False`).
- Never silently substitutes MockOCRProvider when a real OCR provider fails.
"""

from enum import Enum
from typing import Literal

from pydantic import Field, ValidationError, model_validator

from app.document_processing import (
    DocumentFormat,
    DocumentPreparationStatus,
    DocumentValidationResult,
    OCRReadyDocument,
    PreferredOCRVariant,
    PreprocessingOptions,
    prepare_document_for_ocr,
)
from app.evaluation.models import MarkingRubric
from app.evaluation.ocr_bridge import (
    OCREvaluationResult,
    OCREvaluationStatus,
    evaluate_ocr_recognition,
)
from app.integrations.ocr import (
    OCRProvider,
    OCRProviderType,
    OCRRecognitionRequest,
    OCRRecognitionResult,
    OCRStatus,
    validate_provider_response,
)
from app.schemas.common import (
    IdentifierStr,
    MarksValue,
    MaxMarksValue,
    NyayaBaseSchema,
)


class AssignmentWorkflowStatus(str, Enum):
    """Explicit outcome states for the unified assignment preparation workflow."""

    EVALUATION_READY_FOR_REVIEW = "evaluation_ready_for_review"
    NEEDS_MANUAL_TRANSCRIPTION = "needs_manual_transcription"
    EVALUATION_UNAVAILABLE = "evaluation_unavailable"
    OCR_FAILED = "ocr_failed"
    DOCUMENT_PREPARATION_FAILED = "document_preparation_failed"
    INVALID_INPUT = "invalid_input"


class TeacherReviewPackage(NyayaBaseSchema):
    """Complete in-memory review package preserving original work, OCR, and provisional evaluation.

    Reuses `OCRReadyDocument` and `OCREvaluationResult` directly to avoid duplicating
    image byte buffers or evaluation structures.
    """

    submission_id: IdentifierStr | None = None
    question_id: IdentifierStr
    rubric_version_id: IdentifierStr
    source_format: DocumentFormat
    page_count: int = Field(ge=1)
    prepared_document: OCRReadyDocument
    ocr_result: OCRRecognitionResult
    ocr_evaluation: OCREvaluationResult
    provisional_awarded_marks: MarksValue | None = None
    provisional_confirmed_marks: MarksValue = 0.0
    max_marks: MaxMarksValue
    document_warnings: list[str] = Field(default_factory=list)
    ocr_warnings: list[str] = Field(default_factory=list)
    review_reasons: list[str] = Field(default_factory=list)
    is_provisional: Literal[True] = True
    requires_teacher_review: Literal[True] = True
    is_teacher_approved: Literal[False] = False
    is_published: Literal[False] = False


class AssignmentWorkflowResult(NyayaBaseSchema):
    """Unified output of preparing a student assignment for teacher review."""

    submission_id: IdentifierStr | None = None
    status: AssignmentWorkflowStatus
    review_package: TeacherReviewPackage | None = None
    is_provisional: Literal[True] = True
    requires_teacher_review: Literal[True] = True
    is_teacher_approved: Literal[False] = False
    is_published: Literal[False] = False
    error_code: str | None = None
    explanation: str = Field(min_length=1, max_length=1000)

    @model_validator(mode="after")
    def _validate_workflow_invariants(self) -> "AssignmentWorkflowResult":
        if self.status in (
            AssignmentWorkflowStatus.DOCUMENT_PREPARATION_FAILED,
            AssignmentWorkflowStatus.INVALID_INPUT,
        ):
            if self.review_package is not None:
                raise ValueError(
                    f"review_package must be None when status is '{self.status.value}'."
                )
            if not self.error_code:
                raise ValueError(
                    f"error_code is required when status is '{self.status.value}'."
                )
        elif self.status == AssignmentWorkflowStatus.OCR_FAILED:
            if not self.error_code:
                raise ValueError("error_code is required when status is 'ocr_failed'.")
            if (
                self.review_package is not None
                and self.review_package.provisional_awarded_marks is not None
            ):
                raise ValueError("provisional_awarded_marks must be None when OCR fails.")
        else:
            if self.review_package is None:
                raise ValueError(
                    f"review_package is required when status is '{self.status.value}'."
                )
            if self.error_code is not None:
                raise ValueError(
                    f"error_code must be None when status is '{self.status.value}'."
                )
        return self


def _safe_invalid_result(
    status: AssignmentWorkflowStatus,
    error_code: str,
    explanation: str,
    *,
    submission_id: str | None = None,
) -> AssignmentWorkflowResult:
    try:
        return AssignmentWorkflowResult(
            submission_id=submission_id,
            status=status,
            review_package=None,
            error_code=error_code,
            explanation=explanation,
        )
    except ValidationError:
        return AssignmentWorkflowResult(
            submission_id=None,
            status=status,
            review_package=None,
            error_code=error_code,
            explanation=explanation,
        )


def prepare_assignment_for_teacher_review(
    content: bytes,
    validation: DocumentValidationResult,
    rubric: MarkingRubric,
    ocr_provider: OCRProvider,
    *,
    submission_id: str | None = None,
    preferred_ocr_variant: PreferredOCRVariant = PreferredOCRVariant.GRAYSCALE,
    language_hint: str = "en",
    render_dpi: int | None = None,
    preprocessing_options: PreprocessingOptions | None = None,
    max_pdf_pages: int | None = None,
    max_image_width: int | None = None,
    max_image_height: int | None = None,
    max_image_pixels: int | None = None,
) -> AssignmentWorkflowResult:
    """Orchestrate document preparation, OCR, and provisional evaluation for teacher review."""
    # 1. Validate inputs safely
    if not isinstance(rubric, MarkingRubric):
        return _safe_invalid_result(
            AssignmentWorkflowStatus.INVALID_INPUT,
            "invalid_rubric",
            "A valid MarkingRubric instance is required.",
            submission_id=submission_id,
        )

    if not isinstance(ocr_provider, OCRProvider):
        return _safe_invalid_result(
            AssignmentWorkflowStatus.INVALID_INPUT,
            "invalid_ocr_provider",
            "A valid OCRProvider implementation is required.",
            submission_id=submission_id,
        )

    if not isinstance(validation, DocumentValidationResult) or not validation.is_valid:
        return _safe_invalid_result(
            AssignmentWorkflowStatus.DOCUMENT_PREPARATION_FAILED,
            "invalid_document",
            "Document must pass upload validation before assignment preparation.",
            submission_id=submission_id,
        )

    # 2. Prepare OCR-ready document (Phase 3)
    prep_result = prepare_document_for_ocr(
        content,
        validation,
        render_dpi=render_dpi,
        preprocessing_options=preprocessing_options,
        max_pdf_pages=max_pdf_pages,
        max_image_width=max_image_width,
        max_image_height=max_image_height,
        max_image_pixels=max_image_pixels,
    )
    if prep_result.status == DocumentPreparationStatus.FAILED or prep_result.document is None:
        return _safe_invalid_result(
            AssignmentWorkflowStatus.DOCUMENT_PREPARATION_FAILED,
            prep_result.error_code or "document_preparation_failed",
            prep_result.message,
            submission_id=submission_id,
        )

    prepared_doc = prep_result.document

    # 3. Build OCRRecognitionRequest (validates submission_id, language_hint, variant)
    try:
        ocr_request = OCRRecognitionRequest(
            document=prepared_doc,
            submission_id=submission_id,
            preferred_variant=preferred_ocr_variant,
            language_hint=language_hint,
        )
    except ValidationError:
        return _safe_invalid_result(
            AssignmentWorkflowStatus.INVALID_INPUT,
            "invalid_ocr_request",
            "Invalid OCR request parameters (check submission_id or language_hint).",
            submission_id=None,
        )

    # 4. Invoke supplied OCR provider (never silently fall back to MockOCRProvider)
    try:
        raw_ocr_result = ocr_provider.recognize(ocr_request)
    except Exception:
        provider_type = getattr(ocr_provider, "provider_type", OCRProviderType.UNSPECIFIED)
        raw_ocr_result = OCRRecognitionResult(
            submission_id=submission_id,
            status=OCRStatus.FAILED,
            provider=provider_type,
            is_mock=(provider_type == OCRProviderType.MOCK),
            page_count=0,
            pages=[],
            requires_human_review=True,
            error_code="provider_unexpected_error",
            error_message="OCR provider failed unexpectedly; teacher must review original pages.",
        )

    # 5. Validate provider response
    validated_ocr = validate_provider_response(raw_ocr_result, ocr_request)

    # 6. Bridge OCR result into frozen Phase 2 evaluation pipeline
    ocr_eval = evaluate_ocr_recognition(validated_ocr, rubric)

    # 7. Assemble TeacherReviewPackage (preserving original work even if OCR failed)
    review_reasons = list(ocr_eval.review_reasons)
    if prep_result.warnings:
        review_reasons.extend(prep_result.warnings)

    review_package = TeacherReviewPackage(
        submission_id=submission_id,
        question_id=rubric.question_id,
        rubric_version_id=rubric.rubric_version_id,
        source_format=prepared_doc.source_format,
        page_count=prepared_doc.page_count,
        prepared_document=prepared_doc,
        ocr_result=validated_ocr,
        ocr_evaluation=ocr_eval,
        provisional_awarded_marks=ocr_eval.provisional_awarded_marks,
        provisional_confirmed_marks=ocr_eval.provisional_confirmed_marks,
        max_marks=rubric.max_marks,
        document_warnings=list(prep_result.warnings),
        ocr_warnings=list(validated_ocr.warnings),
        review_reasons=review_reasons,
    )

    if validated_ocr.status == OCRStatus.FAILED:
        return AssignmentWorkflowResult(
            submission_id=submission_id,
            status=AssignmentWorkflowStatus.OCR_FAILED,
            review_package=review_package,
            error_code=validated_ocr.error_code or "ocr_failed",
            explanation=(
                "OCR recognition failed, but the original assignment pages are preserved "
                "for manual teacher review. No marks were assigned."
            ),
        )

    if ocr_eval.status == OCREvaluationStatus.READY_FOR_TEACHER_REVIEW:
        return AssignmentWorkflowResult(
            submission_id=submission_id,
            status=AssignmentWorkflowStatus.EVALUATION_READY_FOR_REVIEW,
            review_package=review_package,
            explanation=(
                "Assignment prepared with OCR transcription and provisional evaluation; "
                "awaiting teacher review, mark confirmation, and feedback."
            ),
        )

    if ocr_eval.status == OCREvaluationStatus.NEEDS_MANUAL_TRANSCRIPTION:
        return AssignmentWorkflowResult(
            submission_id=submission_id,
            status=AssignmentWorkflowStatus.NEEDS_MANUAL_TRANSCRIPTION,
            review_package=review_package,
            explanation=(
                "Assignment prepared, but OCR output requires manual teacher transcription "
                "or verification before scoring."
            ),
        )

    return AssignmentWorkflowResult(
        submission_id=submission_id,
        status=AssignmentWorkflowStatus.EVALUATION_UNAVAILABLE,
        review_package=review_package,
        explanation=(
            "Assignment prepared, but automated mathematical evaluation is unavailable; "
            "awaiting teacher review."
        ),
    )
