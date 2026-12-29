"""Deterministic, Pillow-only visual document-quality assessment.

IMPORTANT:
All measurements and status flags produced here are heuristic image-quality
signals intended to warn about potential visual problems before future OCR.
They are NOT proof that handwriting is readable or unreadable, NOT OCR
confidence scores, and NEVER automatically reject a student's submission.
"""

import io

from PIL import Image, ImageFilter, ImageStat

from app.core.config import settings
from app.document_processing.models import (
    DocumentQualityAssessmentResult,
    DocumentQualityStatus,
    PageExtractionResult,
    PageExtractionStatus,
    PageQualityAssessment,
    PageQualityMetrics,
    PreprocessingResult,
    PreprocessingStatus,
    QualityIssue,
    QualityIssueCode,
)

_NEAR_WHITE_MIN = 240
_NEAR_BLACK_MAX = 40
_CONTENT_DELTA_FROM_BG = 25


def _fail(error_code: str, message: str) -> DocumentQualityAssessmentResult:
    return DocumentQualityAssessmentResult(
        status=DocumentQualityStatus.FAILED,
        page_count=0,
        pages=[],
        error_code=error_code,
        message=message,
    )


def _compute_metrics(gray_img: Image.Image) -> PageQualityMetrics:
    stat = ImageStat.Stat(gray_img)
    mean_brightness = round(float(stat.mean[0]), 4)
    contrast_std = round(float(stat.stddev[0]), 4)

    hist = gray_img.histogram()
    total_pixels = sum(hist)
    if total_pixels <= 0:
        near_white_ratio = 0.0
        near_black_ratio = 0.0
        content_signal_ratio = 0.0
    else:
        near_white_ratio = round(sum(hist[_NEAR_WHITE_MIN:]) / total_pixels, 4)
        near_black_ratio = round(sum(hist[: _NEAR_BLACK_MAX + 1]) / total_pixels, 4)
        bg_level = max(range(len(hist)), key=lambda idx: hist[idx])
        content_pixels = sum(
            count for level, count in enumerate(hist) if abs(level - bg_level) >= _CONTENT_DELTA_FROM_BG
        )
        content_signal_ratio = round(content_pixels / total_pixels, 4)

    edge_img = gray_img.filter(ImageFilter.FIND_EDGES)
    try:
        edge_intensity = round(float(ImageStat.Stat(edge_img).mean[0]), 4)
    finally:
        edge_img.close()

    return PageQualityMetrics(
        mean_brightness=mean_brightness,
        contrast_std=contrast_std,
        edge_intensity=edge_intensity,
        near_white_ratio=near_white_ratio,
        near_black_ratio=near_black_ratio,
        content_signal_ratio=content_signal_ratio,
    )


def _classify_page_issues(
    metrics: PageQualityMetrics,
    page_number: int,
) -> tuple[DocumentQualityStatus, list[QualityIssue]]:
    issues: list[QualityIssue] = []

    is_blank = metrics.content_signal_ratio < settings.QUALITY_MIN_CONTENT_RATIO
    if is_blank:
        issues.append(
            QualityIssue(
                code=QualityIssueCode.BLANK_OR_NEARLY_BLANK,
                explanation=(
                    f"Page {page_number} appears blank or nearly blank "
                    f"(content signal ratio {metrics.content_signal_ratio:.4f})."
                ),
                recommendation=(
                    "Confirm whether this page was intentionally left blank; if it contains "
                    "faint pencil writing, rescan with darker contrast."
                ),
            )
        )

    if metrics.mean_brightness < settings.QUALITY_MIN_BRIGHTNESS:
        issues.append(
            QualityIssue(
                code=QualityIssueCode.TOO_DARK,
                explanation=(
                    f"Page {page_number} is very dark "
                    f"(mean brightness {metrics.mean_brightness:.1f}/255)."
                ),
                recommendation="Retake the photo or rescan under brighter, even lighting.",
            )
        )
    elif metrics.mean_brightness > settings.QUALITY_MAX_BRIGHTNESS and not is_blank:
        issues.append(
            QualityIssue(
                code=QualityIssueCode.TOO_BRIGHT,
                explanation=(
                    f"Page {page_number} appears overexposed or very bright "
                    f"(mean brightness {metrics.mean_brightness:.1f}/255)."
                ),
                recommendation="Reduce glare or exposure so faint handwriting remains visible.",
            )
        )

    if metrics.contrast_std < settings.QUALITY_MIN_CONTRAST_STD and not is_blank:
        issues.append(
            QualityIssue(
                code=QualityIssueCode.LOW_CONTRAST,
                explanation=(
                    f"Page {page_number} has low visual contrast "
                    f"(grayscale std dev {metrics.contrast_std:.1f})."
                ),
                recommendation="Use darker ink or scan with improved lighting and contrast.",
            )
        )

    if not is_blank and metrics.edge_intensity < settings.QUALITY_MIN_EDGE_INTENSITY:
        issues.append(
            QualityIssue(
                code=QualityIssueCode.POTENTIALLY_BLURRY,
                explanation=(
                    f"Page {page_number} has weak edge definition and may be blurred "
                    f"(edge intensity {metrics.edge_intensity:.1f})."
                ),
                recommendation="Hold the camera steady and ensure the page is in sharp focus.",
            )
        )

    if not issues:
        return DocumentQualityStatus.GOOD, issues

    severe_codes = {
        QualityIssueCode.BLANK_OR_NEARLY_BLANK,
        QualityIssueCode.TOO_DARK,
        QualityIssueCode.LOW_CONTRAST,
    }
    if len(issues) >= 2 or any(issue.code in severe_codes for issue in issues):
        return DocumentQualityStatus.POOR, issues
    return DocumentQualityStatus.ACCEPTABLE, issues


def _assess_single_page_bytes(
    image_bytes: bytes,
    page_index: int,
    page_number: int,
    *,
    max_width: int,
    max_height: int,
    max_pixels: int,
) -> PageQualityAssessment | tuple[str, str]:
    gray_img: Image.Image | None = None
    try:
        with Image.open(io.BytesIO(image_bytes)) as src_img:
            width, height = src_img.size
            if width <= 0 or height <= 0:
                return ("corrupt_image", f"Page {page_number} has invalid image dimensions.")
            if width > max_width or height > max_height or (width * height) > max_pixels:
                return (
                    "image_limit_exceeded",
                    f"Page {page_number} ({width}x{height}) exceeds configured image limits.",
                )
            gray_img = src_img.convert("L") if src_img.mode != "L" else src_img.copy()
            metrics = _compute_metrics(gray_img)
    except Image.DecompressionBombError:
        return (
            "image_limit_exceeded",
            f"Page {page_number} exceeds safe pixel decompression limits.",
        )
    except Exception:
        return ("corrupt_image", f"Page {page_number} image bytes could not be read.")
    finally:
        if gray_img is not None:
            gray_img.close()

    status, issues = _classify_page_issues(metrics, page_number)
    return PageQualityAssessment(
        page_index=page_index,
        page_number=page_number,
        status=status,
        metrics=metrics,
        issues=issues,
        warnings=[issue.explanation for issue in issues],
        recommendations=[issue.recommendation for issue in issues],
    )


def assess_document_quality(
    document: PreprocessingResult | PageExtractionResult,
    *,
    max_image_width: int | None = None,
    max_image_height: int | None = None,
    max_image_pixels: int | None = None,
) -> DocumentQualityAssessmentResult:
    """Assess heuristic visual quality for a PreprocessingResult or PageExtractionResult."""
    page_inputs: list[tuple[int, int, bytes]] = []

    if isinstance(document, PreprocessingResult):
        if document.status != PreprocessingStatus.SUCCESS or not document.pages:
            return _fail(
                "invalid_input",
                "Document preprocessing must succeed with at least one page before quality assessment.",
            )
        for p in document.pages:
            # Prefer already-computed grayscale bytes without modifying original or preprocessed bytes
            page_inputs.append((p.page_index, p.page_number, p.grayscale_bytes))
    elif isinstance(document, PageExtractionResult):
        if document.status != PageExtractionStatus.SUCCESS or not document.pages:
            return _fail(
                "invalid_input",
                "Document page extraction must succeed with at least one page before quality assessment.",
            )
        for p in document.pages:
            page_inputs.append((p.page_index, p.page_number, p.image_bytes))
    else:
        return _fail(
            "invalid_input",
            "document must be a PreprocessingResult or PageExtractionResult instance.",
        )

    width_limit = max_image_width if max_image_width is not None else settings.MAX_IMAGE_WIDTH
    height_limit = max_image_height if max_image_height is not None else settings.MAX_IMAGE_HEIGHT
    pixel_limit = max_image_pixels if max_image_pixels is not None else settings.MAX_IMAGE_PIXELS

    assessments: list[PageQualityAssessment] = []
    for page_index, page_number, img_bytes in page_inputs:
        outcome = _assess_single_page_bytes(
            img_bytes,
            page_index,
            page_number,
            max_width=width_limit,
            max_height=height_limit,
            max_pixels=pixel_limit,
        )
        if isinstance(outcome, tuple):
            err_code, err_msg = outcome
            return _fail(err_code, err_msg)
        assessments.append(outcome)

    problematic_pages = [
        a.page_number for a in assessments if a.status != DocumentQualityStatus.GOOD
    ]
    all_warnings = [w for a in assessments for w in a.warnings]
    all_recommendations = list(dict.fromkeys(r for a in assessments for r in a.recommendations))

    if any(a.status == DocumentQualityStatus.POOR for a in assessments):
        overall = DocumentQualityStatus.POOR
        msg = (
            f"Heuristic visual quality assessment flagged {len(problematic_pages)} "
            "page(s) with potential visual issues; upload is not automatically rejected."
        )
    elif any(a.status == DocumentQualityStatus.ACCEPTABLE for a in assessments):
        overall = DocumentQualityStatus.ACCEPTABLE
        msg = (
            f"Heuristic visual quality is acceptable with minor warning(s) on "
            f"{len(problematic_pages)} page(s)."
        )
    else:
        overall = DocumentQualityStatus.GOOD
        msg = f"All {len(assessments)} page(s) passed heuristic visual quality checks."

    return DocumentQualityAssessmentResult(
        status=overall,
        page_count=len(assessments),
        pages=assessments,
        problematic_page_numbers=problematic_pages,
        warnings=all_warnings,
        recommendations=all_recommendations,
        is_heuristic=True,
        message=msg,
    )
