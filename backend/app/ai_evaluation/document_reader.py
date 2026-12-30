"""Phase 2: Multimodal Document Understanding & Question-Answer Matching via Gemini Vision.

Reuses Classora's existing `app.document_processing` pipeline (`validate_document` +
`prepare_document_for_ocr`) and official Gemini REST API (`generateContent` with
`responseMimeType: "application/json"` + `responseSchema`).
"""

from __future__ import annotations

import base64
import json
import logging
from typing import Any

import httpx

from app.ai_evaluation.models import DocumentExtractionOutput, ExtractedAnswerItem
from app.core.config import Settings
from app.document_processing import (
    prepare_document_for_ocr,
    validate_document,
)
from app.domain import Assignment

logger = logging.getLogger("classora.ai_evaluation.reader")


class AIEvaluationProviderError(Exception):
    """Structured error from Gemini API distinguishing transient vs. permanent failures."""

    def __init__(self, message: str, *, is_permanent: bool = False) -> None:
        super().__init__(message)
        self.message = message
        self.is_permanent = is_permanent


_EXTRACTION_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "raw_pages_text": {
            "type": "ARRAY",
            "items": {"type": "STRING"},
        },
        "matched_answers": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "question_id": {"type": "STRING"},
                    "question_number": {"type": "STRING"},
                    "page_numbers": {"type": "ARRAY", "items": {"type": "INTEGER"}},
                    "extracted_answer": {"type": "STRING"},
                    "working_steps": {"type": "ARRAY", "items": {"type": "STRING"}},
                    "is_unanswered": {"type": "BOOLEAN"},
                    "is_unreadable": {"type": "BOOLEAN"},
                    "unreadable_notes": {"type": "STRING"},
                    "confidence": {"type": "NUMBER"},
                },
                "required": [
                    "question_id",
                    "question_number",
                    "extracted_answer",
                    "working_steps",
                    "is_unanswered",
                    "is_unreadable",
                ],
            },
        },
        "unmatched_notes": {"type": "ARRAY", "items": {"type": "STRING"}},
        "has_unreadable_sections": {"type": "BOOLEAN"},
    },
    "required": ["raw_pages_text", "matched_answers", "has_unreadable_sections"],
}


def call_gemini_structured_json(
    settings: Settings,
    *,
    system_instruction: str,
    parts: list[dict[str, Any]],
    response_schema: dict[str, Any],
    temperature: float = 0.1,
) -> dict[str, Any]:
    """Call official Gemini REST API with strict JSON schema output, timeouts, and safe error handling."""
    if settings.GEMINI_API_KEY is None:
        raise AIEvaluationProviderError(
            "GEMINI_API_KEY is not configured on the backend.", is_permanent=True
        )

    model = settings.AI_EVALUATION_MODEL or settings.GEMINI_OCR_MODEL
    base = str(settings.GEMINI_API_BASE_URL).rstrip("/")
    url = f"{base}/models/{model}:generateContent"
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": settings.GEMINI_API_KEY.get_secret_value(),
    }
    payload = {
        "system_instruction": {"parts": [{"text": system_instruction}]},
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {
            "temperature": temperature,
            "responseMimeType": "application/json",
            "responseSchema": response_schema,
        },
    }

    try:
        resp = httpx.post(
            url,
            json=payload,
            headers=headers,
            timeout=settings.AI_EVALUATION_TIMEOUT_SECONDS,
        )
    except httpx.TimeoutException as exc:
        logger.error("Gemini AI evaluation request timed out.")
        raise AIEvaluationProviderError(
            "Gemini API request timed out.", is_permanent=False
        ) from exc
    except httpx.HTTPError as exc:
        logger.error("Gemini AI evaluation network error.")
        raise AIEvaluationProviderError(
            "Network error communicating with Gemini API.", is_permanent=False
        ) from exc

    if resp.status_code == 429:
        raise AIEvaluationProviderError(
            "Gemini API rate limit exceeded (HTTP 429).", is_permanent=False
        )
    if resp.status_code >= 500:
        raise AIEvaluationProviderError(
            f"Gemini API temporary server error (HTTP {resp.status_code}).",
            is_permanent=False,
        )
    if resp.status_code >= 400:
        logger.error("Gemini AI evaluation rejected with HTTP %s.", resp.status_code)
        raise AIEvaluationProviderError(
            f"Gemini API rejected request (HTTP {resp.status_code}).",
            is_permanent=True,
        )

    try:
        body = resp.json()
        candidates = body.get("candidates") or []
        text = candidates[0]["content"]["parts"][0]["text"]
        parsed = json.loads(text)
        if not isinstance(parsed, dict):
            raise ValueError("Expected JSON object from Gemini.")
        return parsed
    except Exception as exc:
        logger.error("Malformed structured JSON response from Gemini.")
        raise AIEvaluationProviderError(
            "Gemini returned a malformed JSON response.", is_permanent=False
        ) from exc


class GeminiDocumentReader:
    """Multimodal document reader preserving page order and matching student answers to questions."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def read_and_match(
        self,
        *,
        raw_bytes: bytes,
        filename: str,
        content_type: str | None,
        assignment: Assignment,
    ) -> DocumentExtractionOutput:
        validation = validate_document(
            raw_bytes,
            filename=filename,
            content_type=content_type,
            max_file_size_bytes=max(self._settings.MAX_UPLOAD_FILE_SIZE_BYTES * 2, len(raw_bytes)),
            max_pdf_pages=self._settings.MAX_PDF_PAGES,
            max_image_width=self._settings.MAX_IMAGE_WIDTH,
            max_image_height=self._settings.MAX_IMAGE_HEIGHT,
            max_image_pixels=self._settings.MAX_IMAGE_PIXELS,
        )
        if not validation.is_valid:
            raise AIEvaluationProviderError(
                f"Submitted document failed validation: {validation.message or 'invalid document'}",
                is_permanent=True,
            )

        prep = prepare_document_for_ocr(
            raw_bytes,
            validation,
            render_dpi=self._settings.PDF_RENDER_DPI,
        )
        ocr_doc = prep.document
        if ocr_doc is None or not ocr_doc.pages:
            raise AIEvaluationProviderError(
                "No pages could be extracted from the submitted document.",
                is_permanent=True,
            )

        q_prompt_lines = [
            f"- question_id={q.question_id}, number={idx + 1}, max_marks={q.max_marks}: {q.prompt}"
            for idx, q in enumerate(assignment.questions)
        ]
        prompt_text = (
            f"Assignment Title: {assignment.title}\n"
            f"Subject: {assignment.subject}\n"
            f"Total Pages Attached (in exact page order 1..{len(ocr_doc.pages)}): {len(ocr_doc.pages)}\n\n"
            "Assignment Questions:\n"
            + "\n".join(q_prompt_lines)
            + "\n\n"
            "Instructions:\n"
            "1. Read EVERY page in order (handwritten or printed text, equations, tables, diagrams, graphs).\n"
            "2. Preserve mathematical notation, signs, fractions, exponents, and step-by-step working.\n"
            "3. Match each student answer to the corresponding question_id above.\n"
            "4. If a question was not attempted, set is_unanswered=true and extracted_answer=''.\n"
            "5. If any part is illegible or ambiguous, set is_unreadable=true and explain in unreadable_notes. NEVER invent missing text or correct the student's math."
        )

        parts: list[dict[str, Any]] = [{"text": prompt_text}]
        for page in ocr_doc.pages:
            img_bytes = page.rgb_image_bytes or page.grayscale_image_bytes
            parts.append(
                {
                    "inlineData": {
                        "mimeType": "image/png",
                        "data": base64.b64encode(img_bytes).decode("ascii"),
                    }
                }
            )

        raw_json = call_gemini_structured_json(
            self._settings,
            system_instruction=(
                "You are an expert multimodal school assignment reader. Transcribe student work "
                "faithfully in page order, match answers to the provided question IDs, preserve "
                "exact mathematical expressions and working steps, and flag any unreadable or "
                "ambiguous sections without inventing text."
            ),
            parts=parts,
            response_schema=_EXTRACTION_SCHEMA,
            temperature=0.05,
        )

        matched_by_id: dict[str, ExtractedAnswerItem] = {}
        for item in raw_json.get("matched_answers") or []:
            try:
                parsed_item = ExtractedAnswerItem.model_validate(item)
                matched_by_id[parsed_item.question_id] = parsed_item
            except Exception:
                continue

        # Ensure every teacher-defined question is represented (unanswered if absent)
        ordered_answers: list[ExtractedAnswerItem] = []
        for idx, q in enumerate(assignment.questions):
            if q.question_id in matched_by_id:
                ordered_answers.append(matched_by_id[q.question_id])
            else:
                ordered_answers.append(
                    ExtractedAnswerItem(
                        question_id=q.question_id,
                        question_number=str(idx + 1),
                        page_numbers=[],
                        extracted_answer="",
                        working_steps=[],
                        is_unanswered=True,
                        is_unreadable=False,
                        confidence=1.0,
                    )
                )

        has_unreadable = bool(raw_json.get("has_unreadable_sections")) or any(
            a.is_unreadable for a in ordered_answers
        )
        return DocumentExtractionOutput(
            page_count=len(ocr_doc.pages),
            detected_subject=assignment.subject or "Mathematics",
            raw_pages_text=[str(t) for t in (raw_json.get("raw_pages_text") or [])],
            matched_answers=ordered_answers,
            unmatched_notes=[str(n) for n in (raw_json.get("unmatched_notes") or [])],
            has_unreadable_sections=has_unreadable,
        )
