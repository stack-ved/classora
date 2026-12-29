"""Intelligent teacher-level PDF question extraction for assignment creation.

Pipeline:
1. Validate uploaded PDF bytes via Phase 3 `validate_document(...)`.
2. Extract embedded text per page via PyMuPDF (`pymupdf`) in original page order.
3. For scanned pages lacking usable embedded text, invoke the configured `OCRProvider`
   via `prepare_document_for_ocr(...)` + `validate_provider_response(...)` — never
   silently substituting `MockOCRProvider`.
4. Run intelligent document understanding & semantic classification (Gemini semantic
   classifier when configured, with conservative deterministic fallback + anti-false-
   positive safety guards) so ONLY genuine QUESTION and SUBQUESTION blocks become
   extracted questions while instructions, exam rules, headings, metadata, marks notices,
   examples, page numbers, and footnotes are preserved separately as document context.
5. Never publish or create an assignment automatically; teacher confirmation is mandatory.
"""

from enum import Enum
import re
from typing import TYPE_CHECKING, Literal, Protocol

from pydantic import Field
import pymupdf

from app.document_processing.document_preparer import prepare_document_for_ocr
from app.document_processing.models import (
    DocumentFormat,
    DocumentPreparationStatus,
    PreferredOCRVariant,
)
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
from app.document_processing.validator import validate_document
from app.schemas.common import NyayaBaseSchema

if TYPE_CHECKING:
    from app.integrations.ocr import OCRProvider


class DocumentQuestionClassifier(Protocol):
    """Protocol for semantic document-level question classifiers (e.g., Gemini)."""

    def classify(
        self,
        page_entries: list[tuple[int, Literal["pdf_text", "ocr"], str]],
    ) -> DocumentUnderstandingResult | None: ...


_LEADING_NUM_RE = re.compile(
    r"^\s*(?:(?:Q(?:uestion)?\.?\s*(\d+))|(\d+)\s*[.)])\s*[:.\-)]?\s*",
    re.IGNORECASE,
)

_LABEL_NUM_RE = re.compile(r"(\d+)")

_MIN_EMBEDDED_TEXT_CHARS = 3


class PDFQuestionExtractionStatus(str, Enum):
    """Explicit outcome states for teacher PDF question extraction."""

    EXTRACTED = "extracted"
    EXTRACTED_WITH_WARNINGS = "extracted_with_warnings"
    NEEDS_MANUAL_ENTRY = "needs_manual_entry"
    INVALID_DOCUMENT = "invalid_document"


class ExtractedAssignmentQuestion(NyayaBaseSchema):
    """Single verified candidate question extracted from a teacher's assignment PDF."""

    question_number: int = Field(ge=1)
    detected_label: str | None = Field(default=None, max_length=32)
    prompt: str = Field(min_length=1, max_length=2000)
    source_page_number: int = Field(ge=1)
    extraction_source: Literal["pdf_text", "ocr"]
    suggested_marks: float | None = Field(default=None, gt=0.0, allow_inf_nan=False)
    is_uncertain: bool = False
    warnings: list[str] = Field(default_factory=list)
    # Semantic understanding & teacher-review metadata
    classification: DocumentBlockClassification = DocumentBlockClassification.QUESTION
    confidence_score: float = Field(default=0.90, ge=0.0, le=1.0, allow_inf_nan=False)
    confidence_tier: QuestionConfidenceTier = QuestionConfidenceTier.HIGH
    classification_reason: str = Field(
        default="Identified as a mathematical question.", max_length=500
    )
    mathematical_content: list[str] = Field(default_factory=list)
    subquestions: list[str] = Field(default_factory=list)
    continuation_pages: list[int] = Field(default_factory=list)
    section_heading: str | None = Field(default=None, max_length=200)
    requires_teacher_review: bool = False


class PDFQuestionExtractionResult(NyayaBaseSchema):
    """Structured result of extracting and classifying content from an assignment PDF."""

    status: PDFQuestionExtractionStatus
    filename: str = Field(min_length=1, max_length=255)
    file_size_bytes: int = Field(ge=0)
    page_count: int = Field(ge=0)
    questions: list[ExtractedAssignmentQuestion] = Field(default_factory=list)
    classified_blocks: list[ClassifiedContentBlock] = Field(default_factory=list)
    document_context: DocumentContextSummary = Field(
        default_factory=DocumentContextSummary
    )
    classifier_used: Literal["gemini_semantic", "conservative_fallback"] = (
        "conservative_fallback"
    )
    warnings: list[str] = Field(default_factory=list)
    used_ocr_pages: list[int] = Field(default_factory=list)
    manual_fallback_required: bool = False
    requires_teacher_confirmation: Literal[True] = True
    is_published: Literal[False] = False
    error_code: str | None = None
    message: str = Field(min_length=1, max_length=1000)


def _strip_leading_question_number(text: str) -> tuple[str, int | None]:
    """Strip leading '1. ' / 'Q2: ' prefix from the first line while preserving math."""
    lines = text.splitlines()
    if not lines:
        return "", None
    first = lines[0]
    match = _LEADING_NUM_RE.match(first)
    if match:
        num_str = match.group(1) or match.group(2)
        cleaned_first = first[match.end() :].strip()
        rest = lines[1:]
        combined = "\n".join([ln for ln in [cleaned_first, *rest] if ln.strip()]).strip()
        return combined, int(num_str) if num_str else None
    return text.strip(), None


def _extract_label_number(label: str | None, fallback_num: int | None) -> int | None:
    if label:
        m = _LABEL_NUM_RE.search(label)
        if m:
            return int(m.group(1))
    return fallback_num


def _assemble_questions_from_understanding(
    understanding: DocumentUnderstandingResult,
) -> tuple[list[ExtractedAssignmentQuestion], list[str]]:
    """Convert classified blocks into validated ExtractedAssignmentQuestion items.

    Strictly admits only QUESTION and SUBQUESTION blocks (attaching subquestions and
    cross-page continuations to their parent question).
    """
    global_warnings: list[str] = list(understanding.warnings)

    # Track current section heading and build parent question map
    current_section: str | None = None
    question_records: list[dict] = []
    record_by_block_id: dict[str, dict] = {}

    for blk in understanding.blocks:
        if blk.classification == DocumentBlockClassification.SECTION_HEADING:
            current_section = blk.original_text.strip()[:200]
            continue

        if blk.classification == DocumentBlockClassification.QUESTION:
            # Handle cross-page continuation linked to an existing question
            if (
                blk.continuation_of_block_id
                and blk.continuation_of_block_id in record_by_block_id
            ):
                parent = record_by_block_id[blk.continuation_of_block_id]
                parent["prompt_parts"].append(blk.original_text.strip())
                if blk.page_number not in parent["continuation_pages"] and blk.page_number != parent["source_page_number"]:
                    parent["continuation_pages"].append(blk.page_number)
                if parent["suggested_marks"] is None and blk.associated_marks is not None:
                    parent["suggested_marks"] = blk.associated_marks
                for expr in blk.mathematical_content:
                    if expr not in parent["mathematical_content"]:
                        parent["mathematical_content"].append(expr)
                parent["is_uncertain"] = parent["is_uncertain"] or blk.requires_teacher_review
                parent["confidence_score"] = min(parent["confidence_score"], blk.confidence_score)
                parent["warnings"].append(
                    f"Question continues onto page {blk.page_number}; verify boundary."
                )
                continue

            cleaned_prompt, parsed_num = _strip_leading_question_number(blk.original_text)
            if not cleaned_prompt:
                continue
            detected_num = _extract_label_number(blk.question_label, parsed_num)
            q_warnings: list[str] = []
            if blk.extraction_source == "ocr":
                q_warnings.append("Extracted via OCR; verify mathematical symbols carefully.")
            if blk.confidence_tier != QuestionConfidenceTier.HIGH:
                q_warnings.append(
                    f"{blk.confidence_tier.value.title()} confidence classification: {blk.reason}"
                )

            rec = {
                "block_id": blk.block_id,
                "detected_num": detected_num,
                "detected_label": blk.question_label or (f"Q{detected_num}" if detected_num else None),
                "prompt_parts": [cleaned_prompt],
                "source_page_number": blk.page_number,
                "extraction_source": blk.extraction_source,
                "suggested_marks": blk.associated_marks,
                "is_uncertain": blk.requires_teacher_review
                or blk.extraction_source == "ocr"
                or blk.confidence_tier != QuestionConfidenceTier.HIGH,
                "warnings": q_warnings,
                "confidence_score": blk.confidence_score,
                "classification_reason": blk.reason,
                "mathematical_content": list(blk.mathematical_content),
                "subquestions": [],
                "continuation_pages": [],
                "section_heading": current_section,
            }
            question_records.append(rec)
            record_by_block_id[blk.block_id] = rec
            continue

        if blk.classification == DocumentBlockClassification.SUBQUESTION:
            parent_rec = (
                record_by_block_id.get(blk.parent_question_ref)
                if blk.parent_question_ref
                else (question_records[-1] if question_records else None)
            )
            if parent_rec is not None:
                sub_text = blk.original_text.strip()
                parent_rec["prompt_parts"].append(sub_text)
                parent_rec["subquestions"].append(sub_text)
                if (
                    blk.page_number != parent_rec["source_page_number"]
                    and blk.page_number not in parent_rec["continuation_pages"]
                ):
                    parent_rec["continuation_pages"].append(blk.page_number)
                for expr in blk.mathematical_content:
                    if expr not in parent_rec["mathematical_content"]:
                        parent_rec["mathematical_content"].append(expr)
                if blk.requires_teacher_review or blk.extraction_source == "ocr":
                    parent_rec["is_uncertain"] = True
            else:
                # Orphan subquestion with no parent -> include conservatively with review required
                rec = {
                    "block_id": blk.block_id,
                    "detected_num": None,
                    "detected_label": blk.question_label,
                    "prompt_parts": [blk.original_text.strip()],
                    "source_page_number": blk.page_number,
                    "extraction_source": blk.extraction_source,
                    "suggested_marks": blk.associated_marks,
                    "is_uncertain": True,
                    "warnings": [
                        "Subquestion detected without a clear parent question; verify grouping."
                    ],
                    "confidence_score": min(0.65, blk.confidence_score),
                    "classification_reason": blk.reason,
                    "mathematical_content": list(blk.mathematical_content),
                    "subquestions": [],
                    "continuation_pages": [],
                    "section_heading": current_section,
                }
                question_records.append(rec)
                record_by_block_id[blk.block_id] = rec

    questions: list[ExtractedAssignmentQuestion] = []
    seen_detected_nums: set[int] = set()
    prev_detected_num: int | None = None

    for rec in question_records:
        prompt = "\n".join(rec["prompt_parts"]).strip()[:2000]
        if not prompt:
            continue

        is_uncertain: bool = rec["is_uncertain"]
        q_warnings: list[str] = list(rec["warnings"])
        detected_num: int | None = rec["detected_num"]
        conf_score: float = rec["confidence_score"]

        if detected_num is not None:
            if detected_num in seen_detected_nums:
                is_uncertain = True
                conf_score = min(conf_score, 0.70)
                q_warnings.append(
                    f"Duplicate question number ({detected_num}) detected; verify boundaries."
                )
            if prev_detected_num is not None and detected_num != prev_detected_num + 1:
                is_uncertain = True
                conf_score = min(conf_score, 0.72)
                q_warnings.append(
                    f"Non-sequential question numbering ({prev_detected_num} -> {detected_num}); verify missing or merged questions."
                )
            seen_detected_nums.add(detected_num)
            prev_detected_num = detected_num

        tier = confidence_tier_from_score(conf_score)
        requires_review = is_uncertain or tier != QuestionConfidenceTier.HIGH

        questions.append(
            ExtractedAssignmentQuestion(
                question_number=len(questions) + 1,
                detected_label=rec["detected_label"],
                prompt=prompt,
                source_page_number=rec["source_page_number"],
                extraction_source=rec["extraction_source"],
                suggested_marks=rec["suggested_marks"],
                is_uncertain=is_uncertain,
                warnings=q_warnings,
                classification=DocumentBlockClassification.QUESTION,
                confidence_score=round(conf_score, 2),
                confidence_tier=tier,
                classification_reason=rec["classification_reason"],
                mathematical_content=rec["mathematical_content"][:8],
                subquestions=rec["subquestions"],
                continuation_pages=rec["continuation_pages"],
                section_heading=rec["section_heading"],
                requires_teacher_review=requires_review,
            )
        )

    if any(q.is_uncertain or q.requires_teacher_review for q in questions):
        global_warnings.append(
            "One or more extracted questions are flagged as uncertain and require teacher verification."
        )

    return questions, global_warnings


def extract_questions_from_pdf(
    content: bytes,
    *,
    filename: str = "assignment.pdf",
    content_type: str | None = "application/pdf",
    ocr_provider: "OCRProvider | None" = None,
    question_classifier: DocumentQuestionClassifier | None = None,
    max_file_size_bytes: int | None = None,
    max_pdf_pages: int | None = None,
    render_dpi: int | None = None,
) -> PDFQuestionExtractionResult:
    """Validate a PDF, classify all content blocks, and extract genuine questions for teacher review."""
    validation = validate_document(
        content,
        filename=filename,
        content_type=content_type,
        max_file_size_bytes=max_file_size_bytes,
        max_pdf_pages=max_pdf_pages,
    )
    if not validation.is_valid:
        return PDFQuestionExtractionResult(
            status=PDFQuestionExtractionStatus.INVALID_DOCUMENT,
            filename=filename,
            file_size_bytes=validation.file_size_bytes,
            page_count=0,
            error_code=validation.error_code.value if validation.error_code else "invalid_pdf",
            message=validation.message,
            manual_fallback_required=True,
        )

    if validation.detected_format != DocumentFormat.PDF:
        return PDFQuestionExtractionResult(
            status=PDFQuestionExtractionStatus.INVALID_DOCUMENT,
            filename=filename,
            file_size_bytes=validation.file_size_bytes,
            page_count=0,
            error_code="pdf_required",
            message="Only PDF documents are accepted for assignment question extraction.",
            manual_fallback_required=True,
        )

    page_texts: dict[int, tuple[Literal["pdf_text", "ocr"], str]] = {}
    scanned_pages: list[int] = []
    warnings: list[str] = []
    page_count = validation.page_count or 0

    doc = None
    try:
        doc = pymupdf.open(stream=content, filetype="pdf")
        page_count = len(doc)
        for idx in range(page_count):
            page_num = idx + 1
            raw_text = (doc.load_page(idx).get_text("text") or "").strip()
            non_ws = re.sub(r"\s+", "", raw_text)
            if len(non_ws) >= _MIN_EMBEDDED_TEXT_CHARS:
                page_texts[page_num] = ("pdf_text", raw_text)
            else:
                scanned_pages.append(page_num)
    except Exception:
        return PDFQuestionExtractionResult(
            status=PDFQuestionExtractionStatus.INVALID_DOCUMENT,
            filename=filename,
            file_size_bytes=validation.file_size_bytes,
            page_count=0,
            error_code="pdf_read_failed",
            message="Unable to read PDF pages for question extraction.",
            manual_fallback_required=True,
        )
    finally:
        if doc is not None:
            doc.close()

    used_ocr_pages: list[int] = []
    manual_fallback_required = False

    if scanned_pages:
        if ocr_provider is None:
            manual_fallback_required = True
            warnings.append(
                f"Page(s) {', '.join(str(p) for p in scanned_pages)} appear scanned without embedded text, "
                "and no OCR provider is configured. Enter questions manually or configure GEMINI_API_KEY."
            )
        else:
            prep = prepare_document_for_ocr(
                content,
                validation,
                render_dpi=render_dpi,
                max_pdf_pages=max_pdf_pages,
            )
            if prep.status == DocumentPreparationStatus.FAILED or prep.document is None:
                manual_fallback_required = True
                warnings.append(
                    "Could not prepare scanned PDF pages for OCR; manual question entry is required."
                )
            else:
                from app.integrations.ocr import (
                    OCRRecognitionRequest,
                    OCRStatus,
                    validate_provider_response,
                )

                ocr_req = OCRRecognitionRequest(
                    document=prep.document,
                    preferred_variant=PreferredOCRVariant.GRAYSCALE,
                )
                try:
                    raw_ocr = ocr_provider.recognize(ocr_req)
                    ocr_res = validate_provider_response(raw_ocr, ocr_req)
                except Exception:
                    ocr_res = None

                if ocr_res is None or ocr_res.status in (OCRStatus.FAILED, OCRStatus.EMPTY):
                    manual_fallback_required = True
                    warnings.append(
                        "OCR could not extract text from scanned PDF page(s); enter or correct questions manually."
                    )
                else:
                    for ocr_page in ocr_res.pages:
                        if ocr_page.page_number in scanned_pages:
                            text = (ocr_page.extracted_text or "").strip()
                            if not text and ocr_page.blocks:
                                text = "\n".join(b.text for b in ocr_page.blocks).strip()
                            if text:
                                page_texts[ocr_page.page_number] = ("ocr", text)
                                used_ocr_pages.append(ocr_page.page_number)
                            else:
                                manual_fallback_required = True
                                warnings.append(
                                    f"OCR returned no readable text for scanned page {ocr_page.page_number}."
                                )

    ordered_entries: list[tuple[int, Literal["pdf_text", "ocr"], str]] = [
        (page_num, page_texts[page_num][0], page_texts[page_num][1])
        for page_num in sorted(page_texts.keys())
    ]

    # Intelligent Document Understanding & Semantic Classification
    understanding: DocumentUnderstandingResult | None = None
    if ordered_entries and question_classifier is not None:
        try:
            understanding = question_classifier.classify(ordered_entries)
        except Exception:
            understanding = None
        if understanding is None:
            warnings.append(
                "Gemini semantic classifier was unavailable; applied conservative rule-based classification. Verify questions carefully."
            )

    if understanding is None:
        understanding = apply_safety_post_validation(
            classify_document_blocks_fallback(ordered_entries)
        )

    doc_context = build_document_context_summary(understanding.blocks)
    questions, parse_warnings = _assemble_questions_from_understanding(understanding)
    warnings.extend(parse_warnings)

    if not questions:
        filtered_note = (
            f" Filtered {doc_context.filtered_non_question_count} non-question block(s) "
            "(instructions, rules, headings, or metadata)."
            if doc_context.filtered_non_question_count > 0
            else ""
        )
        return PDFQuestionExtractionResult(
            status=PDFQuestionExtractionStatus.NEEDS_MANUAL_ENTRY,
            filename=filename,
            file_size_bytes=validation.file_size_bytes,
            page_count=page_count,
            questions=[],
            classified_blocks=understanding.blocks,
            document_context=doc_context,
            classifier_used=understanding.classifier_used,
            warnings=warnings
            or [
                f"No genuine mathematical questions were detected in the PDF.{filtered_note} "
                "You can promote any extracted block or enter questions manually."
            ],
            used_ocr_pages=used_ocr_pages,
            manual_fallback_required=True,
            message=(
                f"No genuine questions were detected ({doc_context.filtered_non_question_count} "
                "non-question block(s) preserved as context). Manual entry or promotion is available."
            ),
        )

    status = (
        PDFQuestionExtractionStatus.EXTRACTED_WITH_WARNINGS
        if (warnings or manual_fallback_required)
        else PDFQuestionExtractionStatus.EXTRACTED
    )
    return PDFQuestionExtractionResult(
        status=status,
        filename=filename,
        file_size_bytes=validation.file_size_bytes,
        page_count=page_count,
        questions=questions,
        classified_blocks=understanding.blocks,
        document_context=doc_context,
        classifier_used=understanding.classifier_used,
        warnings=warnings,
        used_ocr_pages=used_ocr_pages,
        manual_fallback_required=manual_fallback_required,
        message=(
            f"Extracted {len(questions)} mathematical question(s) across {page_count} page(s) "
            f"(filtered {doc_context.filtered_non_question_count} non-question block(s)). "
            "Teacher review and confirmation are required before publishing."
        ),
    )
