"""Unit tests for GeminiVisionOCRProvider using mocked httpx transport (zero network calls)."""

import base64
import io
import json
import sys
from pathlib import Path
from typing import Any

import httpx
import pymupdf
from PIL import Image, ImageDraw

# Ensure backend root is on sys.path regardless of execution working directory
backend_dir = Path(__file__).resolve().parent.parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.document_processing import (
    OCRReadyDocument,
    PreferredOCRVariant,
    prepare_document_for_ocr,
    validate_document,
)
from app.integrations.ocr import (
    OCR_SYSTEM_INSTRUCTION,
    GeminiVisionOCRProvider,
    MockOCRProvider,
    OCRBlockType,
    OCRProvider,
    OCRProviderType,
    OCRRecognitionRequest,
    OCRStatus,
)
from app.integrations.ocr.gemini_provider import _select_page_image_bytes


def _make_ready_doc(page_count: int = 1) -> OCRReadyDocument:
    if page_count == 1:
        img = Image.new("RGB", (200, 200), color=(248, 248, 248))
        draw = ImageDraw.Draw(img)
        for y in range(20, 180, 20):
            draw.line([(20, y), (180, y)], fill=(20, 20, 20), width=2)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        raw = buf.getvalue()
        val = validate_document(raw, filename="page.png", content_type="image/png")
    else:
        doc = pymupdf.open()
        for _ in range(page_count):
            page = doc.new_page(width=300, height=300)
            for y in range(30, 270, 25):
                page.draw_line((20, y), (280, y), color=(0, 0, 0), width=2)
        raw = doc.tobytes()
        doc.close()
        val = validate_document(raw, filename="multi.pdf", content_type="application/pdf")

    prep = prepare_document_for_ocr(raw, val)
    assert prep.document is not None
    return prep.document


def _gemini_json_response(payload: dict[str, Any], status_code: int = 200) -> httpx.Response:
    body = {
        "candidates": [
            {
                "content": {
                    "parts": [{"text": json.dumps(payload)}],
                }
            }
        ]
    }
    return httpx.Response(status_code=status_code, json=body)


def test_single_and_multi_page_recognition_ordering_variant_and_no_fabrication() -> None:
    """1–6, 17–20, 23, 24: Valid single/multi-page Gemini OCR, variant selection, no fabrication."""
    captured_requests: list[httpx.Request] = []
    responses = [
        _gemini_json_response(
            {
                "extracted_text": "2x + 4 = 10\n2x = 6",
                "blocks": [
                    {"text": "2x + 4 = 10", "block_type": "equation"},
                    {"text": "2x = 6", "block_type": "equation"},
                ],
                "warnings": [],
                "is_uncertain": False,
            }
        ),
        _gemini_json_response(
            {
                "extracted_text": "x = 3",
                "blocks": [{"text": "x = 3", "block_type": "equation"}],
                "warnings": [],
                "is_uncertain": False,
            }
        ),
    ]

    def _handler(request: httpx.Request) -> httpx.Response:
        captured_requests.append(request)
        return responses[len(captured_requests) - 1]

    client = httpx.Client(transport=httpx.MockTransport(_handler))
    secret_key = "test-only-fake-gemini-key-xyz"
    provider = GeminiVisionOCRProvider(
        api_key=secret_key,
        model="gemini-2.5-flash-lite",
        http_client=client,
    )
    assert isinstance(provider, OCRProvider)
    assert provider.provider_type == OCRProviderType.GEMINI_VISION

    doc = _make_ready_doc(page_count=2)
    req = OCRRecognitionRequest(
        document=doc,
        submission_id="sub_gem_01",
        preferred_variant=PreferredOCRVariant.RGB,
    )
    res = provider.recognize(req)

    assert res.status == OCRStatus.COMPLETED
    assert res.provider == OCRProviderType.GEMINI_VISION
    assert res.is_mock is False
    assert res.submission_id == "sub_gem_01"
    assert res.page_count == 2
    assert [p.page_index for p in res.pages] == [0, 1]
    assert [p.page_number for p in res.pages] == [1, 2]
    assert res.pages[0].extracted_text == "2x + 4 = 10\n2x = 6"
    assert res.pages[0].blocks[0].block_type == OCRBlockType.EQUATION
    assert res.pages[1].extracted_text == "x = 3"
    # 17, 18: Missing confidence & bounding boxes remain None (never fabricated)
    assert res.pages[0].confidence is None
    assert res.pages[0].blocks[0].confidence is None
    assert res.pages[0].blocks[0].bounding_box is None

    # Verify auth header (never in URL) and selected RGB image variant sent
    assert len(captured_requests) == 2
    assert captured_requests[0].headers["x-goog-api-key"] == secret_key
    assert secret_key not in str(captured_requests[0].url)
    assert str(captured_requests[0].url).endswith("/models/gemini-2.5-flash-lite:generateContent")

    sent_body = json.loads(captured_requests[0].content.decode("utf-8"))
    sent_b64 = sent_body["contents"][0]["parts"][1]["inlineData"]["data"]
    assert base64.b64decode(sent_b64) == doc.pages[0].rgb_image_bytes

    # 19, 20: System prompt strictly forbids solving, correcting, or grading
    assert "NEVER correct student mistakes" in OCR_SYSTEM_INSTRUCTION
    assert "NEVER award marks" in OCR_SYSTEM_INSTRUCTION
    assert secret_key not in res.model_dump_json()


def test_variant_fallback_when_preferred_empty() -> None:
    """7: Safe fallback from preferred variant to available RGB/grayscale variant."""
    doc = _make_ready_doc(page_count=1)
    page = doc.pages[0]

    # Normal grayscale selection
    chosen, mime = _select_page_image_bytes(page, PreferredOCRVariant.GRAYSCALE)
    assert chosen == page.grayscale_image_bytes
    assert mime == "image/png"

    # Simulate empty grayscale via lightweight proxy -> falls back safely to RGB
    class _FallbackProxy:
        grayscale_image_bytes = b""
        rgb_image_bytes = page.rgb_image_bytes

    fallback_bytes, _ = _select_page_image_bytes(_FallbackProxy(), PreferredOCRVariant.GRAYSCALE)  # type: ignore[arg-type]
    assert fallback_bytes == page.rgb_image_bytes


def test_missing_api_key_and_http_errors_and_redaction() -> None:
    """8, 9, 10, 11, 12, 21, 22: Missing key, auth, rate limit, timeout, connection, key redaction."""
    doc = _make_ready_doc(page_count=1)
    req = OCRRecognitionRequest(document=doc, submission_id="sub_err_1")
    secret_key = "SUPER-SECRET-GEMINI-KEY-DO-NOT-LEAK"

    # 8: Missing API key (never falls back to MockOCRProvider)
    no_key_provider = GeminiVisionOCRProvider(api_key="")
    res_missing = no_key_provider.recognize(req)
    assert res_missing.status == OCRStatus.FAILED
    assert res_missing.is_mock is False
    assert res_missing.error_code == "missing_api_key"
    assert res_missing.requires_human_review is True

    # 9: Auth failure (401)
    c_auth = httpx.Client(
        transport=httpx.MockTransport(
            lambda r: httpx.Response(401, text=f"Invalid key {secret_key}")
        )
    )
    res_auth = GeminiVisionOCRProvider(api_key=secret_key, http_client=c_auth).recognize(req)
    assert res_auth.status == OCRStatus.FAILED
    assert res_auth.error_code == "provider_auth_error"
    assert secret_key not in res_auth.model_dump_json()

    # 10: Rate limit (429)
    c_rl = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(429, text="quota")))
    res_rl = GeminiVisionOCRProvider(api_key=secret_key, http_client=c_rl).recognize(req)
    assert res_rl.status == OCRStatus.FAILED
    assert res_rl.error_code == "provider_rate_limited"

    # 11: Timeout
    def _timeout(_r: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out")

    c_to = httpx.Client(transport=httpx.MockTransport(_timeout))
    res_to = GeminiVisionOCRProvider(api_key=secret_key, http_client=c_to).recognize(req)
    assert res_to.status == OCRStatus.FAILED
    assert res_to.error_code == "provider_timeout"

    # 12: Connection failure
    def _conn_err(_r: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"failed connecting with {secret_key}")

    c_ce = httpx.Client(transport=httpx.MockTransport(_conn_err))
    res_ce = GeminiVisionOCRProvider(api_key=secret_key, http_client=c_ce).recognize(req)
    assert res_ce.status == OCRStatus.FAILED
    assert res_ce.error_code == "provider_connection_error"
    assert secret_key not in res_ce.model_dump_json()


def test_malformed_json_unexpected_structure_empty_and_uncertain() -> None:
    """13, 14, 15, 16: Malformed JSON, unexpected structure, empty text, and uncertain output."""
    doc = _make_ready_doc(page_count=1)
    req = OCRRecognitionRequest(document=doc, submission_id="sub_parse_1")

    # 13: Non-JSON HTTP body
    c_bad_json = httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, text="<html>error</html>"))
    )
    r_bad = GeminiVisionOCRProvider(api_key="k", http_client=c_bad_json).recognize(req)
    assert r_bad.status == OCRStatus.FAILED
    assert r_bad.error_code == "malformed_provider_response"

    # 14: Unexpected structure (missing candidates)
    c_no_cand = httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"unexpected": True}))
    )
    r_no_cand = GeminiVisionOCRProvider(api_key="k", http_client=c_no_cand).recognize(req)
    assert r_no_cand.status == OCRStatus.FAILED
    assert r_no_cand.error_code == "malformed_provider_response"

    # 15: Empty transcription -> EMPTY + human review
    c_empty = httpx.Client(
        transport=httpx.MockTransport(
            lambda r: _gemini_json_response(
                {"extracted_text": "", "blocks": [], "warnings": [], "is_uncertain": False}
            )
        )
    )
    r_empty = GeminiVisionOCRProvider(api_key="k", http_client=c_empty).recognize(req)
    assert r_empty.status == OCRStatus.EMPTY
    assert r_empty.requires_human_review is True
    assert r_empty.is_mock is False

    # 16: Ambiguous/uncertain transcription -> COMPLETED_WITH_WARNINGS + human review
    c_unc = httpx.Client(
        transport=httpx.MockTransport(
            lambda r: _gemini_json_response(
                {
                    "extracted_text": "2x + ? = 10",
                    "blocks": [{"text": "2x + ? = 10", "block_type": "equation"}],
                    "warnings": ["Digit after '+' is smudged and ambiguous."],
                    "is_uncertain": True,
                }
            )
        )
    )
    r_unc = GeminiVisionOCRProvider(api_key="k", http_client=c_unc).recognize(req)
    assert r_unc.status == OCRStatus.COMPLETED_WITH_WARNINGS
    assert r_unc.requires_human_review is True
    assert r_unc.pages[0].requires_human_review is True
    assert len(r_unc.warnings) == 1

    # MockOCRProvider remains compatible
    mock_res = MockOCRProvider().recognize(req)
    assert mock_res.is_mock is True
    assert mock_res.status == OCRStatus.EMPTY


def test_get_ocr_provider_dependency_initialization() -> None:
    """Verify FastAPI get_ocr_provider initializes GeminiVisionOCRProvider cleanly."""
    from types import SimpleNamespace

    from app.api.dependencies import get_ocr_provider
    from app.core.config import Settings

    unconfigured_req = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(settings=Settings(_env_file=None, GEMINI_API_KEY=None)))
    )
    assert get_ocr_provider(unconfigured_req) is None  # type: ignore[arg-type]

    configured_settings = Settings(
        _env_file=None,
        GEMINI_API_KEY="test-key-value",
        GEMINI_OCR_MODEL="gemini-3.1-flash-lite",
        GEMINI_TIMEOUT_SECONDS=45.0,
    )
    configured_req = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(settings=configured_settings))
    )
    provider = get_ocr_provider(configured_req)  # type: ignore[arg-type]
    assert isinstance(provider, GeminiVisionOCRProvider)
    assert provider._resolve_model() == "gemini-3.1-flash-lite"
    assert provider._resolve_timeout() == 45.0
