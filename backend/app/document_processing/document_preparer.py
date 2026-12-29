"""Unified in-memory document preparation orchestrator for future OCR handoff.

Coordinates the completed Phase 3 stages without duplicating any stage logic:
    Validate (Step 3.1) -> Extract (Step 3.2) -> Preprocess (Step 3.3)
    -> Assess Quality (Step 3.4) -> Prepare OCR-Ready Document (Step 3.5)

Default OCR candidate: `grayscale` (`PreprocessedPage.grayscale_bytes`) because it
removes color background noise while preserving faint pencil/ink shading without
binary thresholding artifacts. Original, RGB, and optional threshold variants remain
preserved alongside it.

Note: OCR and handwriting recognition are NOT performed in this module.
"""

from app.document_processing.models import (
    DocumentFormat,
    DocumentPreparationResult,
    DocumentPreparationStatus,
    DocumentQualityStatus,
    DocumentValidationResult,
    OCRReadyDocument,
    OCRReadyPage,
    PageExtractionStatus,
    PreferredOCRVariant,
    PreprocessingOptions,
    PreprocessingStatus,
)
from app.document_processing.page_extractor import extract_document_pages
from app.document_processing.preprocessor import preprocess_document_pages
from app.document_processing.quality_assessor import assess_document_quality


def _fail(error_code: str, message: str) -> DocumentPreparationResult:
    return DocumentPreparationResult(
        status=DocumentPreparationStatus.FAILED,
        document=None,
        error_code=error_code,
        warnings=[],
        message=message,
    )


def prepare_document_for_ocr(
    content: bytes,
    validation: DocumentValidationResult,
    *,
    render_dpi: int | None = None,
    preprocessing_options: PreprocessingOptions | None = None,
    max_pdf_pages: int | None = None,
    max_image_width: int | None = None,
    max_image_height: int | None = None,
    max_image_pixels: int | None = None,
) -> DocumentPreparationResult:
    """Orchestrate extraction, preprocessing, and quality assessment into an OCRReadyDocument."""
    if not isinstance(validation, DocumentValidationResult) or not validation.is_valid:
        return _fail(
            "invalid_input",
            "Document must pass upload validation before OCR preparation.",
        )

    if validation.detected_format is None:
        return _fail(
            "invalid_input",
            "Validated document is missing a detected format.",
        )

    if not isinstance(content, (bytes, bytearray)) or len(content) == 0:
        return _fail(
            "invalid_input",
            "Document bytes must be non-empty.",
        )

    raw_bytes = bytes(content)

    # Stage 1: Extract ordered RGB pages (Step 3.2)
    extraction = extract_document_pages(
        raw_bytes,
        validation,
        render_dpi=render_dpi,
        max_pdf_pages=max_pdf_pages,
        max_image_width=max_image_width,
        max_image_height=max_image_height,
        max_image_pixels=max_image_pixels,
    )
    if extraction.status != PageExtractionStatus.SUCCESS:
        err_code = extraction.error_code.value if extraction.error_code else "extraction_failed"
        return _fail(err_code, extraction.message)

    # Stage 2: Preprocess pages while preserving originals (Step 3.3)
    preprocessing = preprocess_document_pages(
        extraction,
        options=preprocessing_options,
        max_image_width=max_image_width,
        max_image_height=max_image_height,
        max_image_pixels=max_image_pixels,
    )
    if preprocessing.status != PreprocessingStatus.SUCCESS:
        err_code = (
            preprocessing.error_code.value if preprocessing.error_code else "preprocessing_failed"
        )
        return _fail(err_code, preprocessing.message)

    # Stage 3: Heuristic visual quality assessment (Step 3.4)
    quality = assess_document_quality(
        preprocessing,
        max_image_width=max_image_width,
        max_image_height=max_image_height,
        max_image_pixels=max_image_pixels,
    )
    if quality.status == DocumentQualityStatus.FAILED:
        return _fail(quality.error_code or "quality_assessment_failed", quality.message)

    if len(preprocessing.pages) != len(quality.pages):
        return _fail(
            "preparation_mismatch",
            "Preprocessed page count did not match quality assessment page count.",
        )

    # Stage 4: Assemble unified OCR-ready handoff contract (Step 3.5)
    ready_pages: list[OCRReadyPage] = []
    for prep_page, qual_page in zip(preprocessing.pages, quality.pages, strict=True):
        ready_pages.append(
            OCRReadyPage(
                page_index=prep_page.page_index,
                page_number=prep_page.page_number,
                preprocessed_page=prep_page,
                quality_assessment=qual_page,
                warnings=list(qual_page.warnings),
                preferred_ocr_variant=PreferredOCRVariant.GRAYSCALE,
            )
        )

    effective_dpi = (
        extraction.pages[0].render_dpi
        if validation.detected_format == DocumentFormat.PDF and extraction.pages
        else None
    )

    ocr_document = OCRReadyDocument(
        source_format=validation.detected_format,
        file_size_bytes=len(raw_bytes),
        page_count=len(ready_pages),
        pages=ready_pages,
        quality_assessment=quality,
        problematic_page_numbers=list(quality.problematic_page_numbers),
        warnings=list(quality.warnings),
        recommendations=list(quality.recommendations),
        render_dpi=effective_dpi,
        preprocessing_options=preprocessing.options,
        ocr_completed=False,
    )

    if quality.status == DocumentQualityStatus.GOOD and not quality.warnings:
        return DocumentPreparationResult(
            status=DocumentPreparationStatus.READY,
            document=ocr_document,
            warnings=[],
            message=(
                f"Prepared {len(ready_pages)} page(s) for future OCR "
                "(no visual quality warnings; OCR not yet performed)."
            ),
        )

    return DocumentPreparationResult(
        status=DocumentPreparationStatus.READY_WITH_WARNINGS,
        document=ocr_document,
        warnings=list(quality.warnings),
        message=(
            f"Prepared {len(ready_pages)} page(s) for future OCR with "
            f"{len(quality.warnings)} visual quality warning(s) (OCR not yet performed)."
        ),
    )
