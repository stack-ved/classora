"""Document and image processing pipeline (PyMuPDF & Pillow).

Current capabilities (Phase 3, Steps 3.1–3.5):
- Secure in-memory PDF, PNG, and JPEG upload validation (`validate_document`)
- In-memory PDF page rendering & PNG/JPEG single-page preparation (`extract_document_pages`)
- Deterministic Pillow image preprocessing (`preprocess_document_pages`) preserving original pages
- Heuristic visual document-quality assessment (`assess_document_quality`)
- Unified OCR-ready document handoff orchestration (`prepare_document_for_ocr`)

Boundary: Document and image handling only. Must not contain rubric
evaluation, symbolic grading logic, OCR, Gemini, or Supabase calls.
"""

from app.document_processing.document_preparer import prepare_document_for_ocr
from app.document_processing.models import (
    DocumentFormat,
    DocumentPreparationResult,
    DocumentPreparationStatus,
    DocumentQualityAssessmentResult,
    DocumentQualityStatus,
    DocumentValidationErrorCode,
    DocumentValidationResult,
    ExtractedPage,
    OCRReadyDocument,
    OCRReadyPage,
    PageExtractionErrorCode,
    PageExtractionResult,
    PageExtractionStatus,
    PageQualityAssessment,
    PageQualityMetrics,
    PreferredOCRVariant,
    PreprocessedPage,
    PreprocessingErrorCode,
    PreprocessingOperation,
    PreprocessingOptions,
    PreprocessingResult,
    PreprocessingStatus,
    QualityIssue,
    QualityIssueCode,
)
from app.document_processing.page_extractor import extract_document_pages
from app.document_processing.preprocessor import preprocess_document_pages
from app.document_processing.quality_assessor import assess_document_quality
from app.document_processing.question_classifier import (
    ClassifiedContentBlock,
    DocumentBlockClassification,
    DocumentContextSummary,
    DocumentUnderstandingResult,
    QuestionConfidenceTier,
    apply_safety_post_validation,
    build_document_context_summary,
    classify_document_blocks_fallback,
    confidence_tier_from_score,
)
from app.document_processing.question_extractor import (
    DocumentQuestionClassifier,
    ExtractedAssignmentQuestion,
    PDFQuestionExtractionResult,
    PDFQuestionExtractionStatus,
    extract_questions_from_pdf,
)
from app.document_processing.validator import validate_document

__all__ = [
    "DocumentFormat",
    "DocumentPreparationResult",
    "DocumentPreparationStatus",
    "DocumentQualityAssessmentResult",
    "DocumentQualityStatus",
    "DocumentValidationErrorCode",
    "DocumentValidationResult",
    "ExtractedPage",
    "OCRReadyDocument",
    "OCRReadyPage",
    "PageExtractionErrorCode",
    "PageExtractionResult",
    "PageExtractionStatus",
    "PageQualityAssessment",
    "PageQualityMetrics",
    "PreferredOCRVariant",
    "PreprocessedPage",
    "PreprocessingErrorCode",
    "PreprocessingOperation",
    "PreprocessingOptions",
    "PreprocessingResult",
    "PreprocessingStatus",
    "QualityIssue",
    "QualityIssueCode",
    "assess_document_quality",
    "extract_document_pages",
    "prepare_document_for_ocr",
    "preprocess_document_pages",
    "validate_document",
]
