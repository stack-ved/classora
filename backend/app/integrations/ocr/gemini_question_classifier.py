"""Gemini-powered teacher-level semantic question understanding and classification.

Uses the existing configured Gemini REST API (`GEMINI_API_KEY`, `GEMINI_OCR_MODEL`,
`GEMINI_API_BASE_URL`, `GEMINI_TIMEOUT_SECONDS`) via `httpx` — zero new dependencies.

Design guarantees:
- Acts as an experienced mathematics teacher reading the entire examination paper with
  full multi-page context, NOT as a line-by-line blind extractor.
- Returns strictly validated `DocumentUnderstandingResult` Pydantic models.
- Preserves original extracted text verbatim (never invents missing questions or math).
- Passes through deterministic `apply_safety_post_validation(...)` anti-false-positive
  safeguards.
- Never leaks API keys in logs or error messages; returns `None` cleanly on failure so
  the caller can fall back to the conservative deterministic classifier with a warning.
"""

from __future__ import annotations

import json
from typing import Any, Literal

import httpx

from app.core.config import settings
from app.document_processing.question_classifier import (
    ClassifiedContentBlock,
    DocumentBlockClassification,
    DocumentUnderstandingResult,
    apply_safety_post_validation,
    confidence_tier_from_score,
    extract_math_snippets,
)

TEACHER_CLASSIFICATION_SYSTEM_INSTRUCTION = (
    "You are an experienced school mathematics teacher examining a real mathematics "
    "assignment or examination paper (grades 8-12). Your job is to read the ENTIRE "
    "document in context and classify every content block accurately.\n\n"
    "Classify each block into EXACTLY one of these categories:\n"
    "- QUESTION: A genuine mathematical problem or task the student must solve or answer "
    "(even if it has no question mark or no question number, e.g., 'Solve 2x + 5 = 15.'). "
    "Keep multi-line questions and MCQ options (A)-(D) together as ONE question.\n"
    "- SUBQUESTION: A subpart such as (a), (b), (c), (i), (ii) belonging to a parent QUESTION. "
    "Set parent_question_ref to the parent QUESTION's block_id.\n"
    "- INSTRUCTION: General instructions or guidance (e.g., 'Show all steps clearly.', "
    "'Take pi = 22/7 unless stated otherwise.', 'General Instructions:'). NEVER classify "
    "instructions containing math symbols (like pi = 22/7) as a QUESTION.\n"
    "- EXAM_RULE: Examination policies or attempt rules (e.g., 'All questions are compulsory.', "
    "'Attempt any five questions.', 'Use of calculators is prohibited.', even when numbered!).\n"
    "- SECTION_HEADING: Section/part headings (e.g., 'Section A: Short Answer Questions').\n"
    "- DOCUMENT_METADATA: School/board name, exam title, class, subject, time allowed, date, "
    "or repeated page headers.\n"
    "- MARKS_INFORMATION: Standalone marks notices (e.g., 'Maximum Marks: 80', 'Each question carries 2 marks').\n"
    "- EXAMPLE: Worked examples, solved examples, or sample problems/solutions.\n"
    "- DIAGRAM_OR_TABLE_CONTEXT: Standalone figure captions, diagram labels, or table context.\n"
    "- PAGE_NUMBER: Page numbers (e.g., 'Page 2 of 5', '- 3 -').\n"
    "- FOOTNOTE: Footnotes, 'P.T.O.', 'Turn Over', 'End of Paper', repeated page footers.\n"
    "- OTHER: Ambiguous or incomplete content that does not fit above.\n\n"
    "STRICT RULES:\n"
    "1. Preserve original_text VERBATIM from the document. NEVER invent missing questions, "
    "NEVER rewrite or simplify mathematical expressions, and NEVER solve any question.\n"
    "2. If a document contains ONLY instructions/rules and NO actual questions, return zero QUESTION blocks.\n"
    "3. If a question continues onto the next page, set continuation_of_block_id to the parent QUESTION's block_id.\n"
    "4. Extract associated_marks (positive number) when marks are explicitly stated for a question or its section.\n"
    "5. Provide an honest confidence_score in [0.0, 1.0] and a concise teacher-level reason.\n"
    "6. When uncertain or ambiguous, assign a lower confidence_score (< 0.80) and set requires_teacher_review=true."
)

_CLASSIFICATION_ENUM = [member.value for member in DocumentBlockClassification]

_GEMINI_CLASSIFICATION_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "blocks": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "block_id": {"type": "STRING"},
                    "original_text": {"type": "STRING"},
                    "page_number": {"type": "INTEGER"},
                    "classification": {
                        "type": "STRING",
                        "enum": _CLASSIFICATION_ENUM,
                    },
                    "confidence_score": {"type": "NUMBER"},
                    "reason": {"type": "STRING"},
                    "question_label": {"type": "STRING", "nullable": True},
                    "parent_question_ref": {"type": "STRING", "nullable": True},
                    "associated_marks": {"type": "NUMBER", "nullable": True},
                    "mathematical_content": {
                        "type": "ARRAY",
                        "items": {"type": "STRING"},
                    },
                    "requires_teacher_review": {"type": "BOOLEAN"},
                    "continuation_of_block_id": {"type": "STRING", "nullable": True},
                },
                "required": [
                    "block_id",
                    "original_text",
                    "page_number",
                    "classification",
                    "confidence_score",
                    "reason",
                    "requires_teacher_review",
                ],
            },
        },
        "warnings": {
            "type": "ARRAY",
            "items": {"type": "STRING"},
        },
    },
    "required": ["blocks", "warnings"],
}


class GeminiQuestionClassifier:
    """Document-level semantic question classifier backed by the configured Gemini API."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str | None = None,
        base_url: str | None = None,
        timeout_seconds: float | None = None,
        http_client: httpx.Client | None = None,
    ) -> None:
        self._explicit_api_key = api_key
        self._model = model
        self._base_url = base_url
        self._timeout_seconds = timeout_seconds
        self._http_client = http_client

    def _resolve_api_key(self) -> str | None:
        if self._explicit_api_key is not None:
            cleaned = self._explicit_api_key.strip()
            return cleaned if cleaned else None
        if settings.GEMINI_API_KEY is not None:
            cleaned = settings.GEMINI_API_KEY.get_secret_value().strip()
            return cleaned if cleaned else None
        return None

    def _resolve_model(self) -> str:
        return (self._model or settings.GEMINI_OCR_MODEL).strip()

    def _resolve_endpoint(self, model: str) -> str:
        base = (self._base_url or str(settings.GEMINI_API_BASE_URL)).rstrip("/")
        return f"{base}/models/{model}:generateContent"

    def _resolve_timeout(self) -> float:
        return (
            self._timeout_seconds
            if self._timeout_seconds is not None
            else settings.GEMINI_TIMEOUT_SECONDS
        )

    def _build_payload(
        self,
        page_entries: list[tuple[int, Literal["pdf_text", "ocr"], str]],
    ) -> dict[str, Any]:
        doc_parts: list[str] = []
        for page_num, source, text in page_entries:
            doc_parts.append(
                f"=== PAGE {page_num} (source: {source}) ===\n{text.strip()}"
            )
        joined_doc = "\n\n".join(doc_parts)[:24000]
        user_prompt = (
            "Read the complete examination/assignment document below and classify every "
            "content block in reading order. Return strict JSON matching the schema. "
            "Do not invent text or convert examination rules/instructions into questions.\n\n"
            f"{joined_doc}"
        )
        return {
            "systemInstruction": {
                "parts": [{"text": TEACHER_CLASSIFICATION_SYSTEM_INSTRUCTION}],
            },
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": user_prompt}],
                }
            ],
            "generationConfig": {
                "temperature": 0.0,
                "responseMimeType": "application/json",
                "responseSchema": _GEMINI_CLASSIFICATION_SCHEMA,
            },
        }

    def classify(
        self,
        page_entries: list[tuple[int, Literal["pdf_text", "ocr"], str]],
    ) -> DocumentUnderstandingResult | None:
        """Classify extracted document pages via Gemini; returns None on unavailability/error."""
        if not page_entries:
            return None

        api_key = self._resolve_api_key()
        if not api_key:
            return None

        source_by_page: dict[int, Literal["pdf_text", "ocr"]] = {
            page_num: source for page_num, source, _ in page_entries
        }
        valid_pages = set(source_by_page.keys())
        default_page = min(valid_pages)

        endpoint = self._resolve_endpoint(self._resolve_model())
        payload = self._build_payload(page_entries)
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        }

        try:
            if self._http_client is not None:
                resp = self._http_client.post(endpoint, json=payload, headers=headers)
            else:
                with httpx.Client(timeout=self._resolve_timeout()) as client:
                    resp = client.post(endpoint, json=payload, headers=headers)
            if resp.status_code != 200:
                return None
            data = resp.json()
            candidates = data.get("candidates") or []
            if not candidates:
                return None
            parts = (candidates[0].get("content") or {}).get("parts") or []
            raw_text = "".join(
                str(p.get("text", "")) for p in parts if isinstance(p, dict)
            ).strip()
            if not raw_text:
                return None
            parsed = json.loads(raw_text)
        except Exception:
            return None

        raw_blocks = parsed.get("blocks")
        if not isinstance(raw_blocks, list):
            return None

        validated_blocks: list[ClassifiedContentBlock] = []
        for idx, item in enumerate(raw_blocks, start=1):
            if not isinstance(item, dict):
                continue
            orig_text = str(item.get("original_text") or "").strip()
            if not orig_text:
                continue

            raw_cls = str(item.get("classification") or "OTHER").strip().upper()
            try:
                cls_enum = DocumentBlockClassification(raw_cls)
            except ValueError:
                cls_enum = DocumentBlockClassification.OTHER

            raw_page = item.get("page_number")
            page_num = (
                int(raw_page)
                if isinstance(raw_page, int) and raw_page in valid_pages
                else default_page
            )
            page_source = source_by_page.get(page_num, "pdf_text")

            raw_conf = item.get("confidence_score")
            if isinstance(raw_conf, (int, float)) and not isinstance(raw_conf, bool):
                conf = max(0.0, min(1.0, float(raw_conf)))
            else:
                conf = 0.50

            raw_marks = item.get("associated_marks")
            marks: float | None = None
            if (
                isinstance(raw_marks, (int, float))
                and not isinstance(raw_marks, bool)
                and 0.0 < float(raw_marks) <= 1000.0
            ):
                marks = float(raw_marks)

            raw_math = item.get("mathematical_content")
            math_items = (
                [str(m).strip()[:160] for m in raw_math if str(m).strip()][:6]
                if isinstance(raw_math, list)
                else extract_math_snippets(orig_text)
            )
            if not math_items:
                math_items = extract_math_snippets(orig_text)

            reason = str(item.get("reason") or "Classified by Gemini semantic understanding.").strip()[:500]
            block_id = str(item.get("block_id") or f"blk_{idx}").strip()[:64]
            tier = confidence_tier_from_score(conf)
            req_review = bool(item.get("requires_teacher_review", False)) or (
                page_source == "ocr"
            ) or (
                cls_enum in (DocumentBlockClassification.QUESTION, DocumentBlockClassification.SUBQUESTION)
                and tier != confidence_tier_from_score(0.85)
            )

            validated_blocks.append(
                ClassifiedContentBlock(
                    block_id=block_id,
                    original_text=orig_text[:4000],
                    page_number=page_num,
                    extraction_source=page_source,
                    classification=cls_enum,
                    confidence_score=round(conf, 2),
                    confidence_tier=tier,
                    reason=reason,
                    question_label=(
                        str(item["question_label"]).strip()[:32]
                        if item.get("question_label")
                        else None
                    ),
                    parent_question_ref=(
                        str(item["parent_question_ref"]).strip()[:64]
                        if item.get("parent_question_ref")
                        else None
                    ),
                    associated_marks=marks,
                    mathematical_content=math_items,
                    requires_teacher_review=req_review,
                    continuation_of_block_id=(
                        str(item["continuation_of_block_id"]).strip()[:64]
                        if item.get("continuation_of_block_id")
                        else None
                    ),
                )
            )

        raw_warnings = parsed.get("warnings")
        warnings_list = (
            [str(w).strip() for w in raw_warnings if str(w).strip()]
            if isinstance(raw_warnings, list)
            else []
        )

        result = DocumentUnderstandingResult(
            blocks=validated_blocks,
            classifier_used="gemini_semantic",
            warnings=warnings_list,
        )
        return apply_safety_post_validation(result)
