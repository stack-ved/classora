"""Real Gemini Vision OCR provider using the official Gemini REST API via httpx.

Verified against official Google Gemini API REST documentation (ai.google.dev):
- Endpoint: POST {base_url}/models/{model}:generateContent
- Auth header: x-goog-api-key: <GEMINI_API_KEY> (never placed in URL query params)
- Image payload: contents[].parts[].inlineData = {"mimeType": "image/png", "data": "<base64>"}
- Structured output: generationConfig.responseMimeType = "application/json" + responseSchema

Strict OCR boundary:
- Transcribes visible handwritten/printed mathematics only.
- Never corrects student math, never simplifies/solves, never invents missing steps,
  and never awards marks or grades.
- Never fabricates confidence scores or bounding boxes when not genuinely returned.
- Never falls back silently to MockOCRProvider.
"""

import base64
import json
from typing import Any

import httpx
from pydantic import ValidationError

from app.core.config import settings
from app.document_processing.models import OCRReadyPage, PreferredOCRVariant
from app.integrations.ocr.models import (
    MAX_BLOCK_TEXT_LEN,
    MAX_BLOCKS_PER_PAGE,
    MAX_PAGE_TEXT_LEN,
    OCRBlockType,
    OCRPageResult,
    OCRProviderType,
    OCRRecognitionRequest,
    OCRRecognitionResult,
    OCRStatus,
    OCRTextBlock,
)
from app.integrations.ocr.provider import validate_provider_response
from app.schemas.evidence import BoundingBox

OCR_SYSTEM_INSTRUCTION = (
    "You are a strict mathematical OCR transcription engine for school grades 8-10 algebra. "
    "Transcribe ONLY what is visibly written or printed on the page in reading order. "
    "Preserve exact mathematical notation, operation order, equation signs (=), fractions, "
    "exponents, square roots, parentheses/brackets, variable names, and the student's original "
    "step sequence. Distinguish handwritten text from printed text when helpful in warnings. "
    "If any symbol or step is illegible or ambiguous, set is_uncertain=true and explain the "
    "ambiguity in warnings. NEVER guess missing symbols, NEVER correct student mistakes, "
    "NEVER simplify or solve equations, NEVER invent missing solution steps, and NEVER "
    "award marks or provide grades."
)

_GEMINI_OCR_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "extracted_text": {"type": "STRING"},
        "blocks": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "text": {"type": "STRING"},
                    "block_type": {
                        "type": "STRING",
                        "enum": [
                            "equation",
                            "math_expression",
                            "text",
                            "mixed",
                            "unknown",
                        ],
                    },
                },
                "required": ["text", "block_type"],
            },
        },
        "warnings": {
            "type": "ARRAY",
            "items": {"type": "STRING"},
        },
        "is_uncertain": {"type": "BOOLEAN"},
    },
    "required": ["extracted_text", "blocks", "warnings", "is_uncertain"],
}


def _select_page_image_bytes(
    page: OCRReadyPage,
    preferred_variant: PreferredOCRVariant,
) -> tuple[bytes, str]:
    """Select preferred RGB/grayscale variant with safe fallback (never auto-uses threshold)."""
    if preferred_variant == PreferredOCRVariant.RGB:
        if page.rgb_image_bytes:
            return page.rgb_image_bytes, "image/png"
        return page.grayscale_image_bytes, "image/png"

    if page.grayscale_image_bytes:
        return page.grayscale_image_bytes, "image/png"
    return page.rgb_image_bytes, "image/png"


def _parse_block_type(raw_type: Any) -> OCRBlockType:
    if isinstance(raw_type, str):
        normalized = raw_type.strip().lower()
        for member in OCRBlockType:
            if member.value == normalized:
                return member
    return OCRBlockType.UNKNOWN


def _parse_optional_bbox(raw_bbox: Any) -> BoundingBox | None:
    if not isinstance(raw_bbox, dict):
        return None
    try:
        return BoundingBox.model_validate(raw_bbox)
    except ValidationError:
        return None


def _parse_optional_confidence(raw_conf: Any) -> float | None:
    if isinstance(raw_conf, bool) or not isinstance(raw_conf, (int, float)):
        return None
    val = float(raw_conf)
    if 0.0 <= val <= 1.0:
        return val
    return None


class GeminiVisionOCRProvider:
    """Real Gemini Vision OCR adapter conforming to the OCRProvider protocol."""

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

    @property
    def provider_type(self) -> OCRProviderType:
        return OCRProviderType.GEMINI_VISION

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

    def _failed_result(
        self,
        request: OCRRecognitionRequest,
        error_code: str,
        error_message: str,
        *,
        model: str | None = None,
    ) -> OCRRecognitionResult:
        metadata: dict[str, str | int | float | bool] = {}
        if model:
            metadata["model"] = model
        res = OCRRecognitionResult(
            submission_id=request.submission_id,
            status=OCRStatus.FAILED,
            provider=OCRProviderType.GEMINI_VISION,
            is_mock=False,
            page_count=0,
            pages=[],
            requires_human_review=True,
            error_code=error_code,
            error_message=error_message,
            processing_metadata=metadata,
        )
        return validate_provider_response(res, request)

    def _build_request_payload(
        self,
        page: OCRReadyPage,
        request: OCRRecognitionRequest,
    ) -> dict[str, Any]:
        image_bytes, mime_type = _select_page_image_bytes(page, request.preferred_variant)
        encoded_image = base64.b64encode(image_bytes).decode("ascii")
        user_prompt = (
            f"Transcribe page {page.page_number} (language hint: {request.language_hint}). "
            "Return JSON matching the required schema with extracted_text, ordered blocks, "
            "warnings, and is_uncertain. Do not solve, correct, or grade the mathematics."
        )
        return {
            "systemInstruction": {
                "parts": [{"text": OCR_SYSTEM_INSTRUCTION}],
            },
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {"text": user_prompt},
                        {
                            "inlineData": {
                                "mimeType": mime_type,
                                "data": encoded_image,
                            }
                        },
                    ],
                }
            ],
            "generationConfig": {
                "temperature": 0.0,
                "responseMimeType": "application/json",
                "responseSchema": _GEMINI_OCR_RESPONSE_SCHEMA,
            },
        }

    def _parse_page_response(
        self,
        raw_response_json: Any,
        page: OCRReadyPage,
        low_confidence_threshold: float,
    ) -> OCRPageResult | tuple[str, str]:
        if not isinstance(raw_response_json, dict):
            return ("malformed_provider_response", "Gemini response root must be a JSON object.")

        candidates = raw_response_json.get("candidates")
        if not isinstance(candidates, list) or not candidates:
            return ("malformed_provider_response", "Gemini response contained no candidates.")

        first = candidates[0]
        if not isinstance(first, dict):
            return ("malformed_provider_response", "Gemini candidate entry is malformed.")

        content = first.get("content")
        parts = content.get("parts") if isinstance(content, dict) else None
        if not isinstance(parts, list) or not parts:
            return ("malformed_provider_response", "Gemini response contained no content parts.")

        text_payload = None
        for part in parts:
            if isinstance(part, dict) and isinstance(part.get("text"), str):
                text_payload = part["text"]
                break

        if text_payload is None:
            return ("malformed_provider_response", "Gemini response did not include text output.")

        try:
            structured = json.loads(text_payload)
        except json.JSONDecodeError:
            return (
                "malformed_provider_response",
                "Gemini OCR output was not valid JSON.",
            )

        if not isinstance(structured, dict):
            return (
                "malformed_provider_response",
                "Gemini OCR JSON output must be an object.",
            )

        raw_extracted = structured.get("extracted_text", "")
        if not isinstance(raw_extracted, str):
            return (
                "malformed_provider_response",
                "Gemini OCR extracted_text field must be a string.",
            )
        extracted_text = raw_extracted.strip()[:MAX_PAGE_TEXT_LEN]

        raw_blocks = structured.get("blocks", [])
        if not isinstance(raw_blocks, list):
            return ("malformed_provider_response", "Gemini OCR blocks field must be a list.")

        blocks: list[OCRTextBlock] = []
        for raw_block in raw_blocks[:MAX_BLOCKS_PER_PAGE]:
            if not isinstance(raw_block, dict):
                return ("malformed_provider_response", "Gemini OCR block entry must be an object.")
            b_text = raw_block.get("text")
            if not isinstance(b_text, str) or not b_text.strip():
                continue
            blocks.append(
                OCRTextBlock(
                    reading_order=len(blocks),
                    text=b_text.strip()[:MAX_BLOCK_TEXT_LEN],
                    block_type=_parse_block_type(raw_block.get("block_type")),
                    bounding_box=_parse_optional_bbox(raw_block.get("bounding_box")),
                    confidence=_parse_optional_confidence(raw_block.get("confidence")),
                )
            )

        raw_warnings = structured.get("warnings", [])
        if not isinstance(raw_warnings, list):
            return ("malformed_provider_response", "Gemini OCR warnings field must be a list.")
        warnings = [str(w).strip() for w in raw_warnings if isinstance(w, str) and w.strip()]

        is_uncertain = bool(structured.get("is_uncertain", False))
        if is_uncertain and not warnings:
            warnings.append(
                f"Page {page.page_number} transcription was flagged as uncertain; teacher review required."
            )

        page_confidence = _parse_optional_confidence(structured.get("confidence"))
        needs_review = (
            is_uncertain
            or bool(warnings)
            or (page_confidence is not None and page_confidence < low_confidence_threshold)
            or (not extracted_text and not blocks)
        )

        return OCRPageResult(
            page_index=page.page_index,
            page_number=page.page_number,
            extracted_text=extracted_text,
            blocks=blocks,
            confidence=page_confidence,
            warnings=warnings,
            requires_human_review=needs_review,
        )

    def recognize(self, request: OCRRecognitionRequest) -> OCRRecognitionResult:
        """Send each OCRReadyPage sequentially to Gemini Vision and return validated results."""
        api_key = self._resolve_api_key()
        model = self._resolve_model()
        if not api_key:
            return self._failed_result(
                request,
                "missing_api_key",
                "Gemini API key is not configured.",
                model=model,
            )

        endpoint = self._resolve_endpoint(model)
        timeout_sec = self._resolve_timeout()
        headers = {
            "x-goog-api-key": api_key,
            "Content-Type": "application/json",
        }

        page_results: list[OCRPageResult] = []
        owns_client = self._http_client is None
        client = (
            self._http_client
            if self._http_client is not None
            else httpx.Client(
                timeout=httpx.Timeout(timeout_sec, connect=min(10.0, timeout_sec))
            )
        )

        try:
            for page in request.document.pages:
                payload = self._build_request_payload(page, request)
                try:
                    resp = client.post(endpoint, headers=headers, json=payload)
                except httpx.TimeoutException:
                    return self._failed_result(
                        request,
                        "provider_timeout",
                        f"Gemini Vision OCR request timed out on page {page.page_number}.",
                        model=model,
                    )
                except httpx.HTTPError:
                    return self._failed_result(
                        request,
                        "provider_connection_error",
                        f"Could not connect to Gemini Vision OCR service on page {page.page_number}.",
                        model=model,
                    )

                if resp.status_code in (401, 403):
                    return self._failed_result(
                        request,
                        "provider_auth_error",
                        "Gemini Vision OCR authentication failed.",
                        model=model,
                    )
                if resp.status_code == 429:
                    return self._failed_result(
                        request,
                        "provider_rate_limited",
                        "Gemini Vision OCR rate limit exceeded; please retry later.",
                        model=model,
                    )
                if resp.status_code != 200:
                    return self._failed_result(
                        request,
                        "provider_http_error",
                        f"Gemini Vision OCR returned HTTP {resp.status_code} on page {page.page_number}.",
                        model=model,
                    )

                try:
                    raw_json = resp.json()
                except ValueError:
                    return self._failed_result(
                        request,
                        "malformed_provider_response",
                        f"Gemini Vision OCR returned invalid JSON on page {page.page_number}.",
                        model=model,
                    )

                parsed_page = self._parse_page_response(
                    raw_json, page, request.low_confidence_threshold
                )
                if isinstance(parsed_page, tuple):
                    err_code, err_msg = parsed_page
                    return self._failed_result(request, err_code, err_msg, model=model)
                page_results.append(parsed_page)
        finally:
            if owns_client:
                client.close()

        # Check if every page produced empty transcription
        if all(not p.extracted_text and not p.blocks for p in page_results):
            empty_res = OCRRecognitionResult(
                submission_id=request.submission_id,
                status=OCRStatus.EMPTY,
                provider=OCRProviderType.GEMINI_VISION,
                is_mock=False,
                page_count=0,
                pages=[],
                warnings=[
                    "Gemini Vision OCR recognized no readable text; teacher review is required."
                ],
                requires_human_review=True,
                processing_metadata={"model": model, "pages_processed": len(page_results)},
            )
            return validate_provider_response(empty_res, request)

        all_warnings = [w for p in page_results for w in p.warnings]
        needs_review = bool(all_warnings) or any(p.requires_human_review for p in page_results)
        status = (
            OCRStatus.COMPLETED_WITH_WARNINGS if needs_review else OCRStatus.COMPLETED
        )

        result = OCRRecognitionResult(
            submission_id=request.submission_id,
            status=status,
            provider=OCRProviderType.GEMINI_VISION,
            is_mock=False,
            page_count=len(page_results),
            pages=page_results,
            warnings=all_warnings,
            requires_human_review=needs_review,
            processing_metadata={"model": model, "pages_processed": len(page_results)},
        )
        return validate_provider_response(result, request)
