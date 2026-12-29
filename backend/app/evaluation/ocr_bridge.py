"""Conservative bridge connecting OCR recognition output to the Phase 2 evaluation pipeline.

Workflow boundary:
- Consumes validated `OCRRecognitionResult` (Step 4.1–4.2).
- Extracts ordered mathematical step candidates while preserving exact text,
  source page/block references, and provider-reported OCR confidence (never fabricated).
- Delegates all mathematical verification and partial-credit calculation exclusively
  to the frozen Phase 2 `evaluate_submission(...)` pipeline.
- Keeps every OCR-derived result strictly provisional, unapproved, unpublished,
  and mandatory for teacher review (`requires_teacher_review=True`).
"""

from enum import Enum
from typing import Literal

from pydantic import Field, ValidationError, model_validator

from app.evaluation.models import MarkingRubric, SubmissionEvaluationPipelineResult
from app.evaluation.pipeline import evaluate_submission
from app.integrations.ocr.models import (
    DEFAULT_LOW_CONFIDENCE_THRESHOLD,
    OCRBlockType,
    OCRRecognitionResult,
    OCRStatus,
)
from app.math_engine import (
    MAX_EXPRESSION_LENGTH,
    MAX_SOLUTION_STEPS,
    MathSolution,
    MathStep,
)
from app.schemas.common import (
    ConfidenceScore,
    IdentifierStr,
    MarksValue,
    MaxMarksValue,
    NyayaBaseSchema,
)


class OCREvaluationStatus(str, Enum):
    """Explicit outcome states for the OCR-to-evaluation bridge."""

    READY_FOR_TEACHER_REVIEW = "ready_for_teacher_review"
    NEEDS_MANUAL_TRANSCRIPTION = "needs_manual_transcription"
    EVALUATION_UNAVAILABLE = "evaluation_unavailable"
    FAILED = "failed"


class OCRSourceReference(NyayaBaseSchema):
    """Traceable pointer back to the originating OCR page and text block."""

    page_index: int = Field(ge=0)
    page_number: int = Field(ge=1)
    block_reading_order: int | None = Field(default=None, ge=0)
    block_type: OCRBlockType = OCRBlockType.UNKNOWN

    @model_validator(mode="after")
    def _validate_page_number(self) -> "OCRSourceReference":
        if self.page_number != self.page_index + 1:
            raise ValueError("page_number must equal page_index + 1.")
        return self


class OCRCandidateStep(NyayaBaseSchema):
    """Single mathematical step candidate derived conservatively from OCR output."""

    step_index: int = Field(ge=1)
    text: str = Field(min_length=1, max_length=4000)
    source: OCRSourceReference
    ocr_confidence: ConfidenceScore | None = None
    warnings: list[str] = Field(default_factory=list)
    requires_manual_verification: bool = False


class OCRSolutionCandidate(NyayaBaseSchema):
    """Ordered mathematical step candidates extracted from an OCRRecognitionResult."""

    submission_id: IdentifierStr | None = None
    steps: list[OCRCandidateStep] = Field(default_factory=list)
    excluded_explanatory_blocks: list[OCRSourceReference] = Field(default_factory=list)
    ambiguous_step_indices: list[int] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    is_suitable_for_evaluation: bool = False

    @model_validator(mode="after")
    def _validate_step_ordering(self) -> "OCRSolutionCandidate":
        if self.steps:
            expected = list(range(1, len(self.steps) + 1))
            actual = [s.step_index for s in self.steps]
            if actual != expected:
                raise ValueError("Candidate step indices must be strictly sequential starting at 1.")
        return self


class OCREvaluationResult(NyayaBaseSchema):
    """Provisional, teacher-review-required result bridging OCR and Phase 2 evaluation.

    Guarantees:
    - `based_on_ocr` is always True.
    - `is_provisional` is always True.
    - `is_teacher_approved` is always False.
    - `is_published` is always False.
    - `requires_teacher_review` is always True.
    - Never returns misleading zero marks when evaluation was not performed.
    """

    submission_id: IdentifierStr | None = None
    question_id: IdentifierStr | None = None
    rubric_version_id: IdentifierStr | None = None
    status: OCREvaluationStatus
    ocr_result: OCRRecognitionResult | None = None
    solution_candidate: OCRSolutionCandidate | None = None
    pipeline_result: SubmissionEvaluationPipelineResult | None = None
    provisional_awarded_marks: MarksValue | None = None
    provisional_confirmed_marks: MarksValue = 0.0
    max_marks: MaxMarksValue | None = None
    based_on_ocr: Literal[True] = True
    is_provisional: Literal[True] = True
    is_teacher_approved: Literal[False] = False
    is_published: Literal[False] = False
    requires_teacher_review: Literal[True] = True
    review_reasons: list[str] = Field(default_factory=list)
    error_code: str | None = None
    explanation: str = Field(min_length=1, max_length=1000)

    @model_validator(mode="after")
    def _validate_bridge_invariants(self) -> "OCREvaluationResult":
        if self.status == OCREvaluationStatus.READY_FOR_TEACHER_REVIEW:
            if self.pipeline_result is None or self.solution_candidate is None:
                raise ValueError(
                    "pipeline_result and solution_candidate are required when status is "
                    "'ready_for_teacher_review'."
                )
        else:
            if self.pipeline_result is not None:
                raise ValueError(
                    f"pipeline_result must be None when status is '{self.status.value}'."
                )
            if self.provisional_awarded_marks is not None:
                raise ValueError(
                    f"provisional_awarded_marks must be None when status is '{self.status.value}' "
                    "(No Silent Zero principle)."
                )
        if self.status == OCREvaluationStatus.FAILED and not self.error_code:
            raise ValueError("error_code is required when OCR evaluation bridge status is 'failed'.")
        return self


def extract_solution_candidate_from_ocr(
    ocr_result: OCRRecognitionResult,
) -> OCRSolutionCandidate:
    """Conservatively extract ordered mathematical step candidates from an OCRRecognitionResult.

    - Preserves exact page order, block reading order, and recognized text.
    - Excludes ordinary explanatory `TEXT` blocks while keeping their source references.
    - Preserves `MIXED` / `UNKNOWN` blocks as ambiguous candidates flagged for manual verification.
    - Never alters, simplifies, corrects, or invents mathematical steps or confidence scores.
    """
    steps: list[OCRCandidateStep] = []
    excluded_text: list[OCRSourceReference] = []
    ambiguous_indices: list[int] = []
    warnings: list[str] = list(ocr_result.warnings)

    for page in ocr_result.pages:
        if page.blocks:
            for block in page.blocks:
                ref = OCRSourceReference(
                    page_index=page.page_index,
                    page_number=page.page_number,
                    block_reading_order=block.reading_order,
                    block_type=block.block_type,
                )
                if block.block_type == OCRBlockType.TEXT:
                    excluded_text.append(ref)
                    continue

                is_ambiguous = block.block_type in (OCRBlockType.MIXED, OCRBlockType.UNKNOWN)
                low_conf = (
                    block.confidence is not None
                    and block.confidence < DEFAULT_LOW_CONFIDENCE_THRESHOLD
                )
                step_warnings = list(page.warnings)
                if is_ambiguous:
                    step_warnings.append(
                        f"Page {page.page_number} block {block.reading_order} has ambiguous type "
                        f"'{block.block_type.value}'; manual verification required."
                    )
                if low_conf:
                    step_warnings.append(
                        f"Page {page.page_number} block {block.reading_order} has low OCR confidence."
                    )

                needs_verify = is_ambiguous or low_conf or page.requires_human_review
                step_idx = len(steps) + 1
                steps.append(
                    OCRCandidateStep(
                        step_index=step_idx,
                        text=block.text,
                        source=ref,
                        ocr_confidence=block.confidence,
                        warnings=step_warnings,
                        requires_manual_verification=needs_verify,
                    )
                )
                if needs_verify:
                    ambiguous_indices.append(step_idx)
        elif page.extracted_text.strip():
            # Fallback when provider returned plain page text without structured blocks
            for raw_line in page.extracted_text.splitlines():
                line = raw_line.strip()
                if not line:
                    continue
                ref = OCRSourceReference(
                    page_index=page.page_index,
                    page_number=page.page_number,
                    block_reading_order=None,
                    block_type=OCRBlockType.UNKNOWN,
                )
                step_idx = len(steps) + 1
                steps.append(
                    OCRCandidateStep(
                        step_index=step_idx,
                        text=line,
                        source=ref,
                        ocr_confidence=page.confidence,
                        warnings=[
                            f"Page {page.page_number} had unstructured text without block types; "
                            "manual verification required."
                        ],
                        requires_manual_verification=True,
                    )
                )
                ambiguous_indices.append(step_idx)

    suitable = (
        ocr_result.status == OCRStatus.COMPLETED
        and 1 <= len(steps) <= MAX_SOLUTION_STEPS
        and not ambiguous_indices
        and all(len(s.text) <= MAX_EXPRESSION_LENGTH for s in steps)
    )

    return OCRSolutionCandidate(
        submission_id=ocr_result.submission_id,
        steps=steps,
        excluded_explanatory_blocks=excluded_text,
        ambiguous_step_indices=ambiguous_indices,
        warnings=warnings,
        is_suitable_for_evaluation=suitable,
    )


def evaluate_ocr_recognition(
    ocr_result: OCRRecognitionResult,
    rubric: MarkingRubric,
) -> OCREvaluationResult:
    """Bridge a validated OCRRecognitionResult into the frozen Phase 2 evaluation pipeline.

    Never auto-approves or publishes marks. Uncertain, empty, failed, or ambiguous OCR
    results are held for manual teacher transcription rather than misclassified as
    mathematically incorrect.
    """
    if not isinstance(ocr_result, OCRRecognitionResult):
        return OCREvaluationResult(
            status=OCREvaluationStatus.FAILED,
            error_code="invalid_ocr_result",
            review_reasons=["OCR recognition input is invalid."],
            explanation="A valid OCRRecognitionResult instance is required.",
        )

    if not isinstance(rubric, MarkingRubric):
        return OCREvaluationResult(
            submission_id=ocr_result.submission_id,
            status=OCREvaluationStatus.FAILED,
            ocr_result=ocr_result,
            error_code="invalid_rubric",
            review_reasons=["Marking rubric is invalid or missing."],
            explanation="A valid MarkingRubric instance is required for OCR evaluation.",
        )

    if ocr_result.status == OCRStatus.FAILED:
        return OCREvaluationResult(
            submission_id=ocr_result.submission_id,
            question_id=rubric.question_id,
            rubric_version_id=rubric.rubric_version_id,
            status=OCREvaluationStatus.FAILED,
            ocr_result=ocr_result,
            max_marks=rubric.max_marks,
            error_code=ocr_result.error_code or "ocr_failed",
            review_reasons=["OCR recognition failed; teacher must inspect original pages."],
            explanation=(
                "Mathematical evaluation could not run because OCR recognition failed. "
                "No marks were assigned."
            ),
        )

    if ocr_result.status == OCRStatus.EMPTY:
        return OCREvaluationResult(
            submission_id=ocr_result.submission_id,
            question_id=rubric.question_id,
            rubric_version_id=rubric.rubric_version_id,
            status=OCREvaluationStatus.NEEDS_MANUAL_TRANSCRIPTION,
            ocr_result=ocr_result,
            max_marks=rubric.max_marks,
            review_reasons=["OCR recognized no readable text; manual transcription required."],
            explanation=(
                "No readable mathematical content was recognized by OCR. "
                "Held for teacher review without assigning zero marks."
            ),
        )

    candidate = extract_solution_candidate_from_ocr(ocr_result)

    # Uncertain / incomplete OCR must not be treated as a reliable mathematical solution
    if ocr_result.status == OCRStatus.COMPLETED_WITH_WARNINGS or ocr_result.requires_human_review:
        reasons = list(ocr_result.warnings) or [
            "OCR transcription has warnings or low confidence; verify against original pages."
        ]
        return OCREvaluationResult(
            submission_id=ocr_result.submission_id,
            question_id=rubric.question_id,
            rubric_version_id=rubric.rubric_version_id,
            status=OCREvaluationStatus.NEEDS_MANUAL_TRANSCRIPTION,
            ocr_result=ocr_result,
            solution_candidate=candidate,
            max_marks=rubric.max_marks,
            review_reasons=reasons,
            explanation=(
                "OCR output contains uncertainty or warnings and cannot be evaluated reliably "
                "without teacher verification. OCR uncertainty is not treated as mathematical error."
            ),
        )

    if not candidate.steps:
        return OCREvaluationResult(
            submission_id=ocr_result.submission_id,
            question_id=rubric.question_id,
            rubric_version_id=rubric.rubric_version_id,
            status=OCREvaluationStatus.EVALUATION_UNAVAILABLE,
            ocr_result=ocr_result,
            solution_candidate=candidate,
            max_marks=rubric.max_marks,
            review_reasons=[
                "OCR output contained no recognized mathematical steps (only explanatory text)."
            ],
            explanation=(
                "No mathematical steps were extracted from OCR output; automated evaluation is "
                "unavailable and teacher review is required."
            ),
        )

    if candidate.ambiguous_step_indices:
        return OCREvaluationResult(
            submission_id=ocr_result.submission_id,
            question_id=rubric.question_id,
            rubric_version_id=rubric.rubric_version_id,
            status=OCREvaluationStatus.NEEDS_MANUAL_TRANSCRIPTION,
            ocr_result=ocr_result,
            solution_candidate=candidate,
            max_marks=rubric.max_marks,
            review_reasons=[
                f"Ambiguous or unstructured OCR blocks at candidate step(s) "
                f"{candidate.ambiguous_step_indices} require teacher verification."
            ],
            explanation=(
                "OCR output contains ambiguous blocks that cannot be safely assumed to be clean "
                "mathematical steps; held for teacher review."
            ),
        )

    if len(candidate.steps) > MAX_SOLUTION_STEPS or any(
        len(s.text) > MAX_EXPRESSION_LENGTH for s in candidate.steps
    ):
        return OCREvaluationResult(
            submission_id=ocr_result.submission_id,
            question_id=rubric.question_id,
            rubric_version_id=rubric.rubric_version_id,
            status=OCREvaluationStatus.EVALUATION_UNAVAILABLE,
            ocr_result=ocr_result,
            solution_candidate=candidate,
            max_marks=rubric.max_marks,
            review_reasons=["OCR candidate exceeds mathematical engine step or length limits."],
            explanation=(
                "Extracted OCR steps exceed configured evaluation limits; teacher review is required."
            ),
        )

    try:
        math_solution = MathSolution(
            steps=[MathStep(index=s.step_index, text=s.text) for s in candidate.steps]
        )
    except ValidationError:
        return OCREvaluationResult(
            submission_id=ocr_result.submission_id,
            question_id=rubric.question_id,
            rubric_version_id=rubric.rubric_version_id,
            status=OCREvaluationStatus.EVALUATION_UNAVAILABLE,
            ocr_result=ocr_result,
            solution_candidate=candidate,
            max_marks=rubric.max_marks,
            review_reasons=["Extracted OCR steps could not form a valid MathSolution."],
            explanation="Could not construct a valid mathematical solution from OCR output.",
        )

    # Delegate exclusively to the frozen Phase 2 evaluation pipeline
    pipeline_result = evaluate_submission(
        math_solution,
        rubric,
        submission_id=ocr_result.submission_id,
    )

    review_reasons = [
        "All OCR-derived evaluations are provisional and require teacher verification against the original pages."
    ]
    if pipeline_result.requires_human_review:
        review_reasons.append(pipeline_result.explanation)

    return OCREvaluationResult(
        submission_id=ocr_result.submission_id,
        question_id=rubric.question_id,
        rubric_version_id=rubric.rubric_version_id,
        status=OCREvaluationStatus.READY_FOR_TEACHER_REVIEW,
        ocr_result=ocr_result,
        solution_candidate=candidate,
        pipeline_result=pipeline_result,
        provisional_awarded_marks=pipeline_result.awarded_marks,
        provisional_confirmed_marks=pipeline_result.confirmed_earned_marks,
        max_marks=rubric.max_marks,
        review_reasons=review_reasons,
        explanation=(
            f"Provisional OCR-based evaluation completed ({pipeline_result.status.value}); "
            "teacher review and approval are required before finalizing marks."
        ),
    )
