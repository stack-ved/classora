"""Intelligent teacher-level document understanding and question classification.

Separates genuine mathematical questions and subquestions from examination instructions,
rules, section headings, institutional metadata, marks notices, worked examples,
diagram/table captions, page numbers, and footnotes.

Design guarantees:
- Original extracted text is always preserved verbatim for teacher verification.
- Only QUESTION and SUBQUESTION blocks enter the mathematical question list.
- Ambiguous blocks are flagged with LOW/MEDIUM confidence and `requires_teacher_review=True`
  rather than silently promoted to high-confidence questions.
- Works both as a conservative deterministic fallback when Gemini is unavailable and as
  a post-validation safety layer over Gemini semantic classification.
"""

from __future__ import annotations

from collections import Counter
from enum import Enum
import re
from typing import Literal

from pydantic import Field

from app.schemas.common import NyayaBaseSchema


class DocumentBlockClassification(str, Enum):
    """Explicit semantic categories for extracted examination-paper blocks."""

    QUESTION = "QUESTION"
    SUBQUESTION = "SUBQUESTION"
    INSTRUCTION = "INSTRUCTION"
    EXAM_RULE = "EXAM_RULE"
    SECTION_HEADING = "SECTION_HEADING"
    DOCUMENT_METADATA = "DOCUMENT_METADATA"
    MARKS_INFORMATION = "MARKS_INFORMATION"
    EXAMPLE = "EXAMPLE"
    DIAGRAM_OR_TABLE_CONTEXT = "DIAGRAM_OR_TABLE_CONTEXT"
    PAGE_NUMBER = "PAGE_NUMBER"
    FOOTNOTE = "FOOTNOTE"
    OTHER = "OTHER"


class QuestionConfidenceTier(str, Enum):
    """Three teacher-facing confidence tiers for question classification."""

    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


def confidence_tier_from_score(score: float) -> QuestionConfidenceTier:
    """Map a normalized [0.0, 1.0] confidence score to high/medium/low tier."""
    if score >= 0.80:
        return QuestionConfidenceTier.HIGH
    if score >= 0.55:
        return QuestionConfidenceTier.MEDIUM
    return QuestionConfidenceTier.LOW


class ClassifiedContentBlock(NyayaBaseSchema):
    """Single semantically classified content block preserving verbatim source text."""

    block_id: str = Field(min_length=1, max_length=64)
    original_text: str = Field(min_length=1, max_length=4000)
    page_number: int = Field(ge=1)
    extraction_source: Literal["pdf_text", "ocr"] = "pdf_text"
    classification: DocumentBlockClassification
    confidence_score: float = Field(ge=0.0, le=1.0, allow_inf_nan=False)
    confidence_tier: QuestionConfidenceTier
    reason: str = Field(min_length=1, max_length=500)
    question_label: str | None = Field(default=None, max_length=32)
    parent_question_ref: str | None = Field(default=None, max_length=64)
    associated_marks: float | None = Field(default=None, gt=0.0, allow_inf_nan=False)
    mathematical_content: list[str] = Field(default_factory=list)
    requires_teacher_review: bool = False
    continuation_of_block_id: str | None = Field(default=None, max_length=64)


class DocumentContextSummary(NyayaBaseSchema):
    """Preserved non-question examination context kept separate from questions."""

    instructions: list[str] = Field(default_factory=list)
    exam_rules: list[str] = Field(default_factory=list)
    section_headings: list[str] = Field(default_factory=list)
    examples: list[str] = Field(default_factory=list)
    document_metadata: list[str] = Field(default_factory=list)
    marks_information: list[str] = Field(default_factory=list)
    diagrams_or_tables: list[str] = Field(default_factory=list)
    filtered_non_question_count: int = Field(default=0, ge=0)


class DocumentUnderstandingResult(NyayaBaseSchema):
    """Complete classified document representation produced before evaluation."""

    blocks: list[ClassifiedContentBlock] = Field(default_factory=list)
    classifier_used: Literal["gemini_semantic", "conservative_fallback"] = (
        "conservative_fallback"
    )
    warnings: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Pattern Library for Conservative Teacher-Level Classification
# ---------------------------------------------------------------------------

_PAGE_NUMBER_RE = re.compile(
    r"^(?:page\s+\d+(?:\s*(?:of|/)\s*\d+)?|p\.\s*\d+|-\s*\d+\s*-|\[\s*\d+\s*\]|\d{1,3})$",
    re.IGNORECASE,
)

_FOOTNOTE_RE = re.compile(
    r"^(?:\*+|†|‡|p\.t\.o\.?|turn\s+over|please\s+turn\s+over|"
    r"end\s+of\s+(?:the\s+)?(?:question\s+)?paper|---+\s*end\s*---+|\*{2,}.*)$",
    re.IGNORECASE,
)

_SECTION_HEADING_RE = re.compile(
    r"^(?:section|part|group|unit)\s+[a-z0-9ivx]+\b.*$",
    re.IGNORECASE,
)

_INSTRUCTION_HEADER_RE = re.compile(
    r"^(?:general\s+instructions?|instructions?(?:\s+to\s+(?:students|candidates))?|"
    r"important\s+instructions?|examination\s+rules?|directions?|note\s+to\s+candidates)\s*:?\s*$",
    re.IGNORECASE,
)

_EXAMPLE_START_RE = re.compile(
    r"^(?:(?:solved\s+|worked\s+)?example\s*\d*|illustration\s*\d*|sample\s+(?:problem|question|solution)\s*\d*)\s*[:.\-)]",
    re.IGNORECASE,
)

_EXAM_RULE_RE = re.compile(
    r"\b(?:"
    r"all\s+questions\s+are\s+compulsory|"
    r"attempt\s+(?:any|all)\s+(?:\w+\s+)?questions?|"
    r"answer\s+(?:any|all)\s+(?:\w+\s+)?questions?|"
    r"compulsory\s+to\s+attempt|"
    r"use\s+of\s+(?:calculators?|electronic\s+devices?|mobile\s+phones?)\s+is\s+(?:not\s+)?(?:permitted|allowed|prohibited)|"
    r"calculators?\s+are\s+not\s+(?:allowed|permitted)|"
    r"internal\s+choice\s+(?:has\s+been|is)\s+provided|"
    r"negative\s+marking|"
    r"this\s+question\s+paper\s+(?:contains|consists\s+of|has)\s+\d+|"
    r"question\s+paper\s+is\s+divided\s+into|"
    r"there\s+is\s+no\s+overall\s+choice|"
    r"reading\s+time\s+of\s+\d+|"
    r"strictly\s+prohibited"
    r")\b",
    re.IGNORECASE,
)

_INSTRUCTION_RE = re.compile(
    r"\b(?:"
    r"show\s+all\s+(?:necessary\s+)?(?:steps|working|calculations)|"
    r"write\s+(?:neatly|clearly|your\s+(?:name|roll))|"
    r"do\s+not\s+write\s+(?:anything\s+)?on\s+the\s+question\s+paper|"
    r"read\s+(?:the\s+)?(?:following\s+)?(?:instructions|questions)\s+carefully|"
    r"figures?\s+(?:are\s+)?not\s+(?:drawn\s+)?to\s+scale|"
    r"draw\s+neat\s+(?:and\s+labelled\s+)?diagrams?\s+wherever|"
    r"use\s+graph\s+paper\s+wherever|"
    r"take\s+(?:pi|π)\s*=\s*(?:22/7|3\.14)|"
    r"unless\s+stated\s+otherwise|"
    r"rough\s+work\s+(?:should|must)\s+be\s+done|"
    r"all\s+parts\s+of\s+a\s+question\s+must\s+be\s+attempted|"
    r"marks\s+are\s+indicated\s+against\s+each\s+question|"
    r"step\s+marking\s+will\s+be\s+awarded"
    r")\b",
    re.IGNORECASE,
)

_METADATA_RE = re.compile(
    r"^(?:"
    r"(?:school|academy|vidyalaya|college|university|board|cbse|icse|see|neb)\b|"
    r"(?:annual|mid[- ]?term|half[- ]?yearly|unit|sample|model|mock|practice|terminal)\s+(?:exam(?:ination)?|test|paper|assessment)\b|"
    r"(?:subject|class|grade|standard|course|date|day|roll\s*no\.?|student\s*name|name|set|code|series|time(?:\s+allowed)?|duration)\s*[:\-]|"
    r"(?:class|grade)\s+[0-9ivx]+\s*[-–—:]?\s*math"
    r")",
    re.IGNORECASE,
)

_MARKS_ONLY_RE = re.compile(
    r"^(?:"
    r"[\(\[]?\s*(?:max(?:imum)?\.?\s*|total\s+|full\s+)?marks?\s*[:=\-]?\s*\d+(?:\.\d+)?\s*[\)\]]?|"
    r"[\(\[]\s*\d+(?:\.\d+)?\s*(?:marks?|pts?|points?)\s*[\)\]]|"
    r"(?:each\s+question\s+carries|carries)\s+\d+(?:\.\d+)?\s*(?:marks?|pts?|points?)\.?|"
    r"questions?\s+\d+\s*(?:to|-|–)\s*\d+\s+carry\s+\d+(?:\.\d+)?\s+marks?(?:\s+each)?\.?"
    r")$",
    re.IGNORECASE,
)

_DIAGRAM_TABLE_RE = re.compile(
    r"^(?:"
    r"(?:fig(?:ure)?\.?|diagram|graph|chart|table)\s*\d*\s*[:.\-]|"
    r"\[(?:diagram|figure|graph|table|image)[^\]]*\]|"
    r"\|[^|]+\|"
    r")",
    re.IGNORECASE,
)

_QUESTION_START_RE = re.compile(
    r"^\s*(?:(?:Q(?:uestion)?\.?\s*(\d+))|(\d+)\s*[.)])\s*[:.\-)]?\s*(.+)$",
    re.IGNORECASE,
)

_SUBQUESTION_START_RE = re.compile(
    r"^\s*(?:\(([a-z]|[ivx]{1,4})\)|([a-z])\))\s+(.+)$",
    re.IGNORECASE,
)

_MCQ_OPTION_RE = re.compile(
    r"^\s*(?:\([A-D]\)|[A-D]\))\s+\S+",
)

_MARKS_INLINE_RE = re.compile(
    r"[\(\[]\s*(\d+(?:\.\d+)?)\s*(?:marks?|pts?|points?)\s*[\)\]]",
    re.IGNORECASE,
)

_SECTION_EACH_MARKS_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(?:marks?|pts?|points?)\s+each",
    re.IGNORECASE,
)

_MATH_QUESTION_VERB_RE = re.compile(
    r"\b(?:"
    r"solve|find|calculate|evaluate|simplify|factor|factorise|factorize|expand|"
    r"prove|show\s+that|verify|determine|compute|express|convert|construct|plot|graph|"
    r"check\s+whether|state\s+whether|choose\s+the\s+correct|which\s+of\s+the\s+following|"
    r"what\s+is|what\s+are|how\s+many|how\s+much|if\s+.+\bfind\b|divide|multiply|subtract|add|"
    r"reduce\s+to|write\s+(?:the\s+)?(?:equation|expression|polynomial|ratio|fraction)|"
    r"represent\s+.+\bon\s+the\s+number\s+line|differentiate|integrate|rationalize|rationalise"
    r")\b",
    re.IGNORECASE,
)

_MATH_EXPR_RE = re.compile(
    r"(?:"
    r"[a-zA-Z0-9)\]]\s*=\s*[a-zA-Z0-9(\-+√]|"
    r"\d+\s*[+\-×÷*/^]\s*\d+|"
    r"[a-zA-Z]\s*\^\s*\d+|"
    r"\d+[a-zA-Z]\s*[+\-=]|"
    r"√\s*\(?\s*[a-zA-Z0-9]|"
    r"\bsqrt\s*\("
    r")"
)


def extract_math_snippets(text: str) -> list[str]:
    """Extract notable mathematical expressions/equations from text without modifying it."""
    # Remove explicit marks annotations like "(3 marks)" before scanning for math expressions
    cleaned_for_math = _MARKS_INLINE_RE.sub("", text)
    snippets: list[str] = []
    # Capture equation-like clauses or symbolic expressions
    for match in re.finditer(
        r"(?:[0-9a-zA-Z()\[\]^√+\-*/×÷.,\s]*[=<>≤≥][0-9a-zA-Z()\[\]^√+\-*/×÷.,\s]+|"
        r"\([0-9a-zA-Z+\-*/^ ]+\)\s*\^?\s*\d*|"
        r"(?:\d+)?[a-zA-Z]\^\d+(?:\s*[+\-]\s*(?:\d+)?[a-zA-Z0-9^]+)*|"
        r"sqrt\([^)]+\))",
        cleaned_for_math,
    ):
        cand = match.group(0).strip(" .,;:")
        if len(cand) >= 3 and re.search(r"[0-9+\-*/=^√×÷]", cand):
            # Avoid capturing long plain English sentences that happen to contain '='
            words = re.findall(r"[A-Za-z]{4,}", cand)
            if len(words) <= 3 and cand not in snippets:
                snippets.append(cand[:160])
    return snippets[:6]


def _extract_marks_value(text: str) -> float | None:
    match = _MARKS_INLINE_RE.search(text)
    if not match:
        return None
    try:
        val = float(match.group(1))
        return val if 0.0 < val <= 1000.0 else None
    except ValueError:
        return None


def _is_obvious_non_question(text: str) -> tuple[DocumentBlockClassification, str] | None:
    """Return a non-question classification if the text is unmistakably NOT a question."""
    cleaned = text.strip()
    if not cleaned:
        return DocumentBlockClassification.OTHER, "Empty content."

    if _PAGE_NUMBER_RE.match(cleaned):
        return DocumentBlockClassification.PAGE_NUMBER, "Standalone page number marker."

    if _FOOTNOTE_RE.match(cleaned):
        return DocumentBlockClassification.FOOTNOTE, "Footer or end-of-paper marker."

    if _INSTRUCTION_HEADER_RE.match(cleaned):
        return DocumentBlockClassification.INSTRUCTION, "Examination instructions heading."

    if _MARKS_ONLY_RE.match(cleaned):
        return DocumentBlockClassification.MARKS_INFORMATION, "Standalone marks allocation notice."

    if _SECTION_HEADING_RE.match(cleaned) and not _MATH_EXPR_RE.search(cleaned) and "?" not in cleaned:
        return DocumentBlockClassification.SECTION_HEADING, "Section or part heading."

    if _EXAMPLE_START_RE.match(cleaned):
        return DocumentBlockClassification.EXAMPLE, "Worked example or sample illustration, not an exam question."

    # Strip leading numbering (e.g. "1. All questions are compulsory.") before checking exam rules
    body = re.sub(r"^\s*(?:Q(?:uestion)?\.?\s*\d+|\d+\s*[.)])\s*[:.\-)]?\s*", "", cleaned, flags=re.IGNORECASE)

    if _EXAM_RULE_RE.search(body):
        return DocumentBlockClassification.EXAM_RULE, "Examination policy or attempt rule, not a student question."

    if _INSTRUCTION_RE.search(body) and not _MATH_QUESTION_VERB_RE.search(body):
        return DocumentBlockClassification.INSTRUCTION, "General instruction or examination guidance, not a question."

    if _METADATA_RE.match(cleaned) and not _MATH_QUESTION_VERB_RE.search(cleaned) and "?" not in cleaned:
        return DocumentBlockClassification.DOCUMENT_METADATA, "Institutional header, exam title, or paper metadata."

    return None


def _looks_like_math_question(text: str) -> tuple[bool, float, str]:
    """Assess whether text is a genuine mathematical question (with or without '?' or numbering)."""
    cleaned = text.strip()
    has_qmark = "?" in cleaned
    has_verb = bool(_MATH_QUESTION_VERB_RE.search(cleaned))
    has_math = bool(_MATH_EXPR_RE.search(cleaned))
    has_num = bool(re.search(r"\d", cleaned))

    if has_verb and (has_math or has_num or has_qmark):
        return True, 0.90, "Contains mathematical task verb and mathematical/numeric content."
    if has_qmark and (has_math or has_num):
        return True, 0.86, "Interrogative mathematical problem."
    if has_verb:
        return True, 0.78, "Contains mathematical imperative task verb."
    if has_math and len(cleaned) >= 5:
        return True, 0.72, "Contains mathematical equation or expression; verify prompt completeness."
    if has_qmark and len(cleaned.split()) >= 4:
        return True, 0.68, "Interrogative prompt without explicit symbolic math; verify relevance."
    return False, 0.40, "No clear mathematical task or question intent detected."


def _detect_repeated_headers_footers(
    page_entries: list[tuple[int, Literal["pdf_text", "ocr"], str]],
) -> set[str]:
    """Detect lines repeated identically at the top or bottom of multiple pages."""
    if len(page_entries) < 2:
        return set()
    edge_counts: Counter[str] = Counter()
    for _, _, text in page_entries:
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        if not lines:
            continue
        edges = {lines[0]}
        if len(lines) > 1:
            edges.add(lines[-1])
        for edge in edges:
            if len(edge) <= 120:
                edge_counts[edge.lower()] += 1
    return {line for line, count in edge_counts.items() if count >= 2}


def classify_document_blocks_fallback(
    page_entries: list[tuple[int, Literal["pdf_text", "ocr"], str]],
) -> DocumentUnderstandingResult:
    """Conservative teacher-level semantic classifier when Gemini is unavailable."""
    repeated_edges = _detect_repeated_headers_footers(page_entries)
    blocks: list[ClassifiedContentBlock] = []
    warnings: list[str] = []

    in_instructions_zone = False
    in_example_zone = False
    active_section_marks: float | None = None
    active_question_idx: int | None = None  # index in `blocks` of the current QUESTION
    active_example_idx: int | None = None
    block_counter = 0

    def _next_id() -> str:
        nonlocal block_counter
        block_counter += 1
        return f"blk_{block_counter}"

    for page_num, source, text in page_entries:
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        if not lines:
            continue

        for line_idx, line in enumerate(lines):
            lower_line = line.lower()

            # 1. Repeated multi-page header/footer
            if lower_line in repeated_edges and (line_idx == 0 or line_idx == len(lines) - 1):
                cls = (
                    DocumentBlockClassification.FOOTNOTE
                    if line_idx == len(lines) - 1
                    else DocumentBlockClassification.DOCUMENT_METADATA
                )
                blocks.append(
                    ClassifiedContentBlock(
                        block_id=_next_id(),
                        original_text=line,
                        page_number=page_num,
                        extraction_source=source,
                        classification=cls,
                        confidence_score=0.92,
                        confidence_tier=QuestionConfidenceTier.HIGH,
                        reason="Repeated page header/footer across multiple pages.",
                        requires_teacher_review=False,
                    )
                )
                continue

            # 1b. Subquestion markers inside an active question (e.g. "(a) Show all steps")
            # Checked before general instruction heuristics so subparts stay attached to their parent.
            sub_early = _SUBQUESTION_START_RE.match(line)
            if sub_early and active_question_idx is not None and not in_example_zone and not _MCQ_OPTION_RE.match(line):
                sub_lbl = sub_early.group(1) or sub_early.group(2)
                sub_body = sub_early.group(3).strip()
                parent_blk = blocks[active_question_idx]
                marks = _extract_marks_value(line)
                score = 0.88 if source == "pdf_text" else 0.72
                blocks.append(
                    ClassifiedContentBlock(
                        block_id=_next_id(),
                        original_text=line,
                        page_number=page_num,
                        extraction_source=source,
                        classification=DocumentBlockClassification.SUBQUESTION,
                        confidence_score=score,
                        confidence_tier=confidence_tier_from_score(score),
                        reason=f"Subquestion '({sub_lbl})' associated with parent question {parent_blk.question_label or parent_blk.block_id}.",
                        question_label=f"({sub_lbl})",
                        parent_question_ref=parent_blk.block_id,
                        associated_marks=marks,
                        mathematical_content=extract_math_snippets(sub_body),
                        requires_teacher_review=(source == "ocr" or score < 0.80),
                    )
                )
                continue

            # 2. Obvious non-question rules, instructions, headings, examples, metadata, page numbers
            non_q = _is_obvious_non_question(line)
            if non_q is not None:
                cls, reason = non_q

                # Standalone marks line right after a question attaches marks to that question
                if cls == DocumentBlockClassification.MARKS_INFORMATION:
                    m_val = _extract_marks_value(line)
                    if m_val is not None and active_question_idx is not None:
                        prev_q = blocks[active_question_idx]
                        if prev_q.associated_marks is None and prev_q.page_number == page_num:
                            blocks[active_question_idx] = prev_q.model_copy(
                                update={"associated_marks": m_val}
                            )

                if cls == DocumentBlockClassification.INSTRUCTION and _INSTRUCTION_HEADER_RE.match(line):
                    in_instructions_zone = True
                    in_example_zone = False
                    active_question_idx = None
                    active_example_idx = None
                elif cls == DocumentBlockClassification.SECTION_HEADING:
                    in_instructions_zone = False
                    in_example_zone = False
                    active_question_idx = None
                    active_example_idx = None
                    sec_m = _SECTION_EACH_MARKS_RE.search(line)
                    active_section_marks = float(sec_m.group(1)) if sec_m else None
                elif cls == DocumentBlockClassification.EXAMPLE:
                    in_instructions_zone = False
                    in_example_zone = True
                    active_question_idx = None
                    active_example_idx = len(blocks)
                elif cls in (DocumentBlockClassification.EXAM_RULE, DocumentBlockClassification.INSTRUCTION):
                    active_question_idx = None

                blocks.append(
                    ClassifiedContentBlock(
                        block_id=_next_id(),
                        original_text=line,
                        page_number=page_num,
                        extraction_source=source,
                        classification=cls,
                        confidence_score=0.92,
                        confidence_tier=QuestionConfidenceTier.HIGH,
                        reason=reason,
                        associated_marks=_extract_marks_value(line),
                        mathematical_content=extract_math_snippets(line),
                        requires_teacher_review=False,
                    )
                )
                continue

            # 3. Diagram / Table context line
            if _DIAGRAM_TABLE_RE.match(line):
                blocks.append(
                    ClassifiedContentBlock(
                        block_id=_next_id(),
                        original_text=line,
                        page_number=page_num,
                        extraction_source=source,
                        classification=DocumentBlockClassification.DIAGRAM_OR_TABLE_CONTEXT,
                        confidence_score=0.88,
                        confidence_tier=QuestionConfidenceTier.HIGH,
                        reason="Diagram, figure, or table context.",
                        parent_question_ref=(
                            blocks[active_question_idx].block_id
                            if active_question_idx is not None
                            else None
                        ),
                        mathematical_content=extract_math_snippets(line),
                        requires_teacher_review=False,
                    )
                )
                continue

            # 4. Worked example continuation (keep solution steps inside the EXAMPLE block!)
            if in_example_zone and active_example_idx is not None:
                q_match = _QUESTION_START_RE.match(line)
                if q_match:
                    # A numbered question ends the example zone
                    in_example_zone = False
                    active_example_idx = None
                else:
                    ex_blk = blocks[active_example_idx]
                    merged_text = f"{ex_blk.original_text}\n{line}"
                    blocks[active_example_idx] = ex_blk.model_copy(
                        update={
                            "original_text": merged_text[:4000],
                            "mathematical_content": extract_math_snippets(merged_text),
                        }
                    )
                    continue

            # 5. MCQ options stay attached to the active QUESTION
            if _MCQ_OPTION_RE.match(line) and active_question_idx is not None:
                prev_q = blocks[active_question_idx]
                merged = f"{prev_q.original_text}\n{line}"
                blocks[active_question_idx] = prev_q.model_copy(
                    update={
                        "original_text": merged[:4000],
                        "mathematical_content": extract_math_snippets(merged),
                    }
                )
                continue

            # 6. Subquestion markers: (a), (b), (i), b)
            sub_match = _SUBQUESTION_START_RE.match(line)
            if sub_match and active_question_idx is not None:
                sub_lbl = sub_match.group(1) or sub_match.group(2)
                sub_body = sub_match.group(3).strip()
                parent_blk = blocks[active_question_idx]
                marks = _extract_marks_value(line)
                score = 0.88 if source == "pdf_text" else 0.72
                blocks.append(
                    ClassifiedContentBlock(
                        block_id=_next_id(),
                        original_text=line,
                        page_number=page_num,
                        extraction_source=source,
                        classification=DocumentBlockClassification.SUBQUESTION,
                        confidence_score=score,
                        confidence_tier=confidence_tier_from_score(score),
                        reason=f"Subquestion '({sub_lbl})' associated with parent question {parent_blk.question_label or parent_blk.block_id}.",
                        question_label=f"({sub_lbl})",
                        parent_question_ref=parent_blk.block_id,
                        associated_marks=marks,
                        mathematical_content=extract_math_snippets(sub_body),
                        requires_teacher_review=(source == "ocr" or score < 0.80),
                    )
                )
                continue

            # 7. Numbered candidate (e.g. "1. ...", "Q2: ...")
            q_match = _QUESTION_START_RE.match(line)
            if q_match:
                num_str = q_match.group(1) or q_match.group(2)
                body = q_match.group(3).strip()

                # Guard against numbered instructions inside an instructions zone
                is_math_q, q_score, q_reason = _looks_like_math_question(body)
                if in_instructions_zone and not is_math_q:
                    blocks.append(
                        ClassifiedContentBlock(
                            block_id=_next_id(),
                            original_text=line,
                            page_number=page_num,
                            extraction_source=source,
                            classification=DocumentBlockClassification.INSTRUCTION,
                            confidence_score=0.84,
                            confidence_tier=QuestionConfidenceTier.HIGH,
                            reason="Numbered item inside General Instructions section without mathematical problem intent.",
                            requires_teacher_review=False,
                        )
                    )
                    continue

                in_instructions_zone = False
                in_example_zone = False
                active_example_idx = None

                # Compute calibrated confidence
                if is_math_q:
                    score = min(0.95, q_score + 0.04) if source == "pdf_text" else min(0.76, q_score)
                    reason = f"Numbered mathematical question (Q{num_str}). {q_reason}"
                else:
                    # Numbered line without clear math cues -> medium/low confidence, flag for teacher review
                    score = 0.62 if source == "pdf_text" else 0.50
                    reason = "Numbered item without clear mathematical verbs or expressions; requires teacher verification."

                marks = _extract_marks_value(body) or active_section_marks
                active_question_idx = len(blocks)
                blocks.append(
                    ClassifiedContentBlock(
                        block_id=_next_id(),
                        original_text=line,
                        page_number=page_num,
                        extraction_source=source,
                        classification=DocumentBlockClassification.QUESTION,
                        confidence_score=round(score, 2),
                        confidence_tier=confidence_tier_from_score(score),
                        reason=reason,
                        question_label=f"Q{num_str}",
                        associated_marks=marks,
                        mathematical_content=extract_math_snippets(body),
                        requires_teacher_review=(source == "ocr" or score < 0.80),
                    )
                )
                continue

            # 8. Unnumbered line: either continuation of active question OR standalone unnumbered math question OR instruction/other
            if active_question_idx is not None:
                prev_q = blocks[active_question_idx]
                is_cross_page = prev_q.page_number != page_num
                if is_cross_page:
                    # Cross-page continuation of the active question
                    blocks.append(
                        ClassifiedContentBlock(
                            block_id=_next_id(),
                            original_text=line,
                            page_number=page_num,
                            extraction_source=source,
                            classification=DocumentBlockClassification.QUESTION,
                            confidence_score=0.75 if source == "pdf_text" else 0.62,
                            confidence_tier=QuestionConfidenceTier.MEDIUM,
                            reason=f"Continuation of question {prev_q.question_label or prev_q.block_id} from page {prev_q.page_number}.",
                            question_label=prev_q.question_label,
                            parent_question_ref=prev_q.block_id,
                            continuation_of_block_id=prev_q.block_id,
                            associated_marks=_extract_marks_value(line),
                            mathematical_content=extract_math_snippets(line),
                            requires_teacher_review=True,
                        )
                    )
                    continue
                else:
                    # Same-page multi-line continuation of the active question
                    merged = f"{prev_q.original_text}\n{line}"
                    marks = prev_q.associated_marks or _extract_marks_value(line)
                    blocks[active_question_idx] = prev_q.model_copy(
                        update={
                            "original_text": merged[:4000],
                            "associated_marks": marks,
                            "mathematical_content": extract_math_snippets(merged),
                        }
                    )
                    continue

            # No active question yet: check if this unnumbered line is itself a genuine mathematical question!
            is_math_q, q_score, q_reason = _looks_like_math_question(line)
            if is_math_q and not in_instructions_zone:
                score = min(0.84, q_score) if source == "pdf_text" else min(0.68, q_score)
                active_question_idx = len(blocks)
                blocks.append(
                    ClassifiedContentBlock(
                        block_id=_next_id(),
                        original_text=line,
                        page_number=page_num,
                        extraction_source=source,
                        classification=DocumentBlockClassification.QUESTION,
                        confidence_score=round(score, 2),
                        confidence_tier=confidence_tier_from_score(score),
                        reason=f"Unnumbered mathematical question detected by semantic cues. {q_reason}",
                        associated_marks=_extract_marks_value(line) or active_section_marks,
                        mathematical_content=extract_math_snippets(line),
                        requires_teacher_review=(source == "ocr" or score < 0.80),
                    )
                )
            elif in_instructions_zone:
                blocks.append(
                    ClassifiedContentBlock(
                        block_id=_next_id(),
                        original_text=line,
                        page_number=page_num,
                        extraction_source=source,
                        classification=DocumentBlockClassification.INSTRUCTION,
                        confidence_score=0.80,
                        confidence_tier=QuestionConfidenceTier.HIGH,
                        reason="Text within examination instructions section.",
                        requires_teacher_review=False,
                    )
                )
            else:
                # Conservative: do NOT silently treat unknown unnumbered text as a question!
                blocks.append(
                    ClassifiedContentBlock(
                        block_id=_next_id(),
                        original_text=line,
                        page_number=page_num,
                        extraction_source=source,
                        classification=DocumentBlockClassification.OTHER,
                        confidence_score=0.45,
                        confidence_tier=QuestionConfidenceTier.LOW,
                        reason="Ambiguous unnumbered content; excluded from automatic questions pending teacher review.",
                        mathematical_content=extract_math_snippets(line),
                        requires_teacher_review=True,
                    )
                )

    return DocumentUnderstandingResult(
        blocks=blocks,
        classifier_used="conservative_fallback",
        warnings=warnings,
    )


def apply_safety_post_validation(
    result: DocumentUnderstandingResult,
) -> DocumentUnderstandingResult:
    """Apply deterministic anti-false-positive safeguards over any classifier output."""
    sanitized_blocks: list[ClassifiedContentBlock] = []
    extra_warnings: list[str] = list(result.warnings)

    for blk in result.blocks:
        if blk.classification in (
            DocumentBlockClassification.QUESTION,
            DocumentBlockClassification.SUBQUESTION,
        ):
            obvious = _is_obvious_non_question(blk.original_text)
            # Do not strip valid subquestions like "(a) Show all steps" as general instructions
            if (
                obvious is not None
                and blk.classification == DocumentBlockClassification.SUBQUESTION
                and blk.parent_question_ref is not None
                and obvious[0] == DocumentBlockClassification.INSTRUCTION
            ):
                obvious = None
            if obvious is not None:
                safe_cls, safe_reason = obvious
                blk = blk.model_copy(
                    update={
                        "classification": safe_cls,
                        "confidence_score": 0.90,
                        "confidence_tier": QuestionConfidenceTier.HIGH,
                        "reason": f"Safety guard reclassified non-question content: {safe_reason}",
                        "requires_teacher_review": True,
                    }
                )
                extra_warnings.append(
                    f"Filtered non-question block on page {blk.page_number} ({safe_cls.value}) from questions."
                )
            else:
                # Enforce confidence-tier consistency & mandatory review for uncertain questions
                tier = confidence_tier_from_score(blk.confidence_score)
                needs_review = blk.requires_teacher_review or tier != QuestionConfidenceTier.HIGH
                blk = blk.model_copy(
                    update={
                        "confidence_tier": tier,
                        "requires_teacher_review": needs_review,
                    }
                )
        sanitized_blocks.append(blk)

    return DocumentUnderstandingResult(
        blocks=sanitized_blocks,
        classifier_used=result.classifier_used,
        warnings=extra_warnings,
    )


def build_document_context_summary(
    blocks: list[ClassifiedContentBlock],
) -> DocumentContextSummary:
    """Aggregate preserved non-question examination context for teacher reference."""
    instructions: list[str] = []
    exam_rules: list[str] = []
    section_headings: list[str] = []
    examples: list[str] = []
    document_metadata: list[str] = []
    marks_information: list[str] = []
    diagrams_or_tables: list[str] = []
    non_q_count = 0

    for blk in blocks:
        if blk.classification in (
            DocumentBlockClassification.QUESTION,
            DocumentBlockClassification.SUBQUESTION,
        ):
            continue
        non_q_count += 1
        txt = blk.original_text.strip()
        if blk.classification == DocumentBlockClassification.INSTRUCTION:
            instructions.append(txt)
        elif blk.classification == DocumentBlockClassification.EXAM_RULE:
            exam_rules.append(txt)
        elif blk.classification == DocumentBlockClassification.SECTION_HEADING:
            section_headings.append(txt)
        elif blk.classification == DocumentBlockClassification.EXAMPLE:
            examples.append(txt)
        elif blk.classification == DocumentBlockClassification.DOCUMENT_METADATA:
            document_metadata.append(txt)
        elif blk.classification == DocumentBlockClassification.MARKS_INFORMATION:
            marks_information.append(txt)
        elif blk.classification == DocumentBlockClassification.DIAGRAM_OR_TABLE_CONTEXT:
            diagrams_or_tables.append(txt)

    return DocumentContextSummary(
        instructions=instructions,
        exam_rules=exam_rules,
        section_headings=section_headings,
        examples=examples,
        document_metadata=document_metadata,
        marks_information=marks_information,
        diagrams_or_tables=diagrams_or_tables,
        filtered_non_question_count=non_q_count,
    )
