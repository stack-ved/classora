"""Official Meta WhatsApp Business Platform Cloud API provider adapter.

Security & Compliance Guarantees:
- Uses ONLY official Meta WhatsApp Business Cloud API (`graph.facebook.com`).
- No unofficial automation, browser scraping, or personal WhatsApp accounts.
- Normalizes Nepal mobile numbers to E.164 (`+977XXXXXXXXXX`) and validates international E.164.
- Never logs access tokens or full phone numbers.
- Marks accepted API calls as `ACCEPTED` (never claims `DELIVERED` until confirmed via webhook).
- Returns `NOT_CONFIGURED` cleanly when `WHATSAPP_ACCESS_TOKEN` or `WHATSAPP_PHONE_NUMBER_ID` is unset.
"""

from __future__ import annotations

from dataclasses import dataclass
import logging
import re
from typing import Literal, Protocol

import httpx

from app.core.config import Settings
from app.domain.models import DomainRuleViolationError

logger = logging.getLogger("classora.whatsapp")

_E164_RE = re.compile(r"^\+[1-9]\d{7,14}$")
_NEPAL_LOCAL_MOBILE_RE = re.compile(r"^9[6-9]\d{8}$")
# Official Nepal Telecommunications Authority (NTA) mobile numbering plan prefixes:
# NTC: 984, 985, 986, 974, 975, 976 | Ncell: 980, 981, 982, 970 | Smart/Other: 961, 962, 988
_NEPAL_STRICT_MOBILE_RE = re.compile(r"^(?:98[0124568]|97[0456]|96[12])\d{7}$")


def normalize_nepal_whatsapp_phone(raw_phone: str | None) -> str:
    """Strictly validate and normalize a Nepal-only mobile number into E.164 (+977XXXXXXXXXX).

    Accepts:
    - 10-digit local Nepal mobile (e.g. 9841234567)
    - 0-prefixed local Nepal mobile (e.g. 09841234567)
    - 977-prefixed or +977 / 00977 international Nepal mobile (e.g. +9779841234567)

    Rejects:
    - Empty/whitespace input
    - International numbers outside Nepal (+1, +91, +44, etc.)
    - Non-mobile Nepal landlines or unassigned 10-digit prefixes
    """
    if raw_phone is None or not isinstance(raw_phone, str):
        raise DomainRuleViolationError(
            "guardian_whatsapp_required",
            "Guardian WhatsApp mobile number is required.",
        )
    cleaned = re.sub(r"[\s\-().]+", "", raw_phone.strip())
    if not cleaned:
        raise DomainRuleViolationError(
            "guardian_whatsapp_required",
            "Guardian WhatsApp mobile number cannot be empty.",
        )

    if cleaned.startswith("00"):
        cleaned = "+" + cleaned[2:]

    if cleaned.startswith("+"):
        if not cleaned.startswith("+977"):
            raise DomainRuleViolationError(
                "nepal_phone_only",
                "Classora currently supports Nepal (+977) mobile numbers only.",
            )
        local = cleaned[4:]
        if local.startswith("0"):
            local = local[1:]
    elif cleaned.startswith("977") and len(cleaned) >= 12:
        local = cleaned[3:]
        if local.startswith("0"):
            local = local[1:]
    elif cleaned.startswith("0") and len(cleaned) == 11:
        local = cleaned[1:]
    else:
        local = cleaned

    if not local.isdigit() or len(local) != 10 or not _NEPAL_STRICT_MOBILE_RE.fullmatch(local):
        raise DomainRuleViolationError(
            "invalid_nepal_mobile_number",
            "Enter a valid Nepal mobile number (e.g. 98XXXXXXXX or +97798XXXXXXXX).",
        )

    return f"+977{local}"


def normalize_e164_phone(raw_phone: str | None, *, default_country_code: str = "+977") -> str:
    """Normalize Nepal or international mobile numbers to strict E.164 format (+977...)."""
    if raw_phone is None or not isinstance(raw_phone, str):
        raise DomainRuleViolationError("invalid_phone_number", "Guardian WhatsApp number is required.")
    cleaned = re.sub(r"[\s\-().]+", "", raw_phone.strip())
    if not cleaned:
        raise DomainRuleViolationError("invalid_phone_number", "Guardian WhatsApp number cannot be empty.")

    if cleaned.startswith("00"):
        cleaned = "+" + cleaned[2:]

    if cleaned.startswith("+"):
        candidate = cleaned
    elif cleaned.startswith("977") and len(cleaned) == 13:
        candidate = "+" + cleaned
    elif cleaned.startswith("0") and _NEPAL_LOCAL_MOBILE_RE.fullmatch(cleaned[1:]):
        candidate = f"{default_country_code}{cleaned[1:]}"
    elif _NEPAL_LOCAL_MOBILE_RE.fullmatch(cleaned):
        candidate = f"{default_country_code}{cleaned}"
    else:
        raise DomainRuleViolationError(
            "invalid_phone_number",
            "Enter a valid Nepal mobile number (e.g. +97798XXXXXXXX) or international E.164 number.",
        )

    if not _E164_RE.fullmatch(candidate):
        raise DomainRuleViolationError(
            "invalid_phone_number",
            "Phone number must be in valid international E.164 format (e.g. +9779841234567).",
        )
    return candidate


def mask_phone(phone_e164: str | None) -> str | None:
    if not phone_e164 or len(phone_e164) < 7:
        return None
    return f"{phone_e164[:4]}****{phone_e164[-3:]}"


@dataclass(frozen=True)
class WhatsAppConfigValidationResult:
    enabled: bool
    is_valid: bool
    missing_fields: tuple[str, ...]
    errors: tuple[str, ...]
    api_version: str
    has_business_account_id: bool
    has_test_recipient: bool
    masked_test_recipient: str | None = None

    def to_safe_dict(self) -> dict[str, object]:
        return {
            "enabled": self.enabled,
            "is_valid": self.is_valid,
            "missing_fields": list(self.missing_fields),
            "errors": list(self.errors),
            "api_version": self.api_version,
            "has_business_account_id": self.has_business_account_id,
            "has_test_recipient": self.has_test_recipient,
            "masked_test_recipient": self.masked_test_recipient,
        }


def validate_whatsapp_config(settings: Settings) -> WhatsAppConfigValidationResult:
    """Validate Meta WhatsApp Cloud API configuration without exposing secrets."""
    missing: list[str] = []
    errors: list[str] = []

    if settings.WHATSAPP_ACCESS_TOKEN is None:
        missing.append("WHATSAPP_ACCESS_TOKEN")
    if not settings.WHATSAPP_PHONE_NUMBER_ID:
        missing.append("WHATSAPP_PHONE_NUMBER_ID")
    elif not settings.WHATSAPP_PHONE_NUMBER_ID.strip().isdigit():
        errors.append("WHATSAPP_PHONE_NUMBER_ID must be a numeric Meta phone number ID.")

    api_ver = (settings.WHATSAPP_API_VERSION or "").strip()
    if not re.fullmatch(r"v\d+\.\d+", api_ver):
        errors.append("WHATSAPP_API_VERSION must match Meta Graph API format (e.g. v21.0).")

    masked_test: str | None = None
    has_test_recipient = bool(settings.WHATSAPP_TEST_RECIPIENT)
    if settings.WHATSAPP_TEST_RECIPIENT:
        try:
            norm_test = normalize_e164_phone(settings.WHATSAPP_TEST_RECIPIENT)
            masked_test = mask_phone(norm_test)
        except DomainRuleViolationError as exc:
            errors.append(f"WHATSAPP_TEST_RECIPIENT is invalid: {exc.message}")

    is_valid = bool(settings.WHATSAPP_ENABLED and not missing and not errors)
    return WhatsAppConfigValidationResult(
        enabled=settings.WHATSAPP_ENABLED,
        is_valid=is_valid,
        missing_fields=tuple(missing),
        errors=tuple(errors),
        api_version=api_ver,
        has_business_account_id=bool(settings.WHATSAPP_BUSINESS_ACCOUNT_ID),
        has_test_recipient=has_test_recipient,
        masked_test_recipient=masked_test,
    )


@dataclass(frozen=True)
class WhatsAppDeliveryResult:
    status: Literal["ACCEPTED", "FAILED", "NOT_CONFIGURED"]
    provider: str  # "whatsapp_cloud_api" | "not_configured" | "mock"
    message: str
    provider_message_id: str | None = None
    is_permanent_error: bool = False
    error_code: str | None = None


class WhatsAppDeliveryProvider(Protocol):
    @property
    def is_configured(self) -> bool: ...

    def validate_configuration(self) -> WhatsAppConfigValidationResult: ...

    def send_test_hello_world(
        self,
        *,
        to_phone_e164: str | None = None,
    ) -> WhatsAppDeliveryResult: ...

    def send_assignment_notification(
        self,
        *,
        to_phone_e164: str,
        guardian_name: str,
        student_name: str,
        subject_name: str,
        assignment_title: str,
        classroom_name: str,
        deadline_display: str,
        assignment_url: str,
        is_deadline_update: bool = False,
    ) -> WhatsAppDeliveryResult: ...


class WhatsAppCloudAPIService:
    """Official Meta WhatsApp Business Platform Cloud API adapter."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def validate_configuration(self) -> WhatsAppConfigValidationResult:
        return validate_whatsapp_config(self._settings)

    @property
    def is_configured(self) -> bool:
        return bool(
            self._settings.WHATSAPP_ENABLED
            and self._settings.WHATSAPP_ACCESS_TOKEN is not None
            and self._settings.WHATSAPP_PHONE_NUMBER_ID
        )

    def _post_graph_message(self, payload: dict[str, object]) -> WhatsAppDeliveryResult:
        """Send a payload to Meta Graph API `/messages` with structured error handling."""
        assert self._settings.WHATSAPP_ACCESS_TOKEN is not None
        assert self._settings.WHATSAPP_PHONE_NUMBER_ID is not None

        url = (
            f"https://graph.facebook.com/{self._settings.WHATSAPP_API_VERSION}/"
            f"{self._settings.WHATSAPP_PHONE_NUMBER_ID}/messages"
        )
        headers = {
            "Authorization": f"Bearer {self._settings.WHATSAPP_ACCESS_TOKEN.get_secret_value()}",
            "Content-Type": "application/json",
            "User-Agent": "Classora/1.0",
        }
        try:
            resp = httpx.post(
                url,
                json=payload,
                headers=headers,
                timeout=self._settings.WHATSAPP_TIMEOUT_SECONDS,
            )
        except httpx.TimeoutException:
            logger.error("Meta WhatsApp Cloud API request timed out.")
            return WhatsAppDeliveryResult(
                status="FAILED",
                provider="whatsapp_cloud_api",
                message="Meta WhatsApp Cloud API request timed out.",
                is_permanent_error=False,
                error_code="timeout",
            )
        except httpx.HTTPError:
            logger.error("Network error calling Meta WhatsApp Cloud API.")
            return WhatsAppDeliveryResult(
                status="FAILED",
                provider="whatsapp_cloud_api",
                message="Network error communicating with Meta WhatsApp Cloud API.",
                is_permanent_error=False,
                error_code="network_error",
            )
        except Exception:
            logger.error("Unexpected error calling Meta WhatsApp Cloud API.")
            return WhatsAppDeliveryResult(
                status="FAILED",
                provider="whatsapp_cloud_api",
                message="Unexpected error communicating with Meta WhatsApp Cloud API.",
                is_permanent_error=False,
                error_code="unexpected_error",
            )

        if 200 <= resp.status_code < 300:
            msg_id: str | None = None
            try:
                msgs = resp.json().get("messages") or []
                if msgs and isinstance(msgs[0], dict):
                    raw_id = msgs[0].get("id")
                    if isinstance(raw_id, str) and raw_id.strip():
                        msg_id = raw_id.strip()
            except Exception:
                msg_id = None
            logger.info("WhatsApp message accepted by Cloud API (wamid=%s).", msg_id)
            return WhatsAppDeliveryResult(
                status="ACCEPTED",
                provider="whatsapp_cloud_api",
                message="WhatsApp message accepted by Meta Cloud API.",
                provider_message_id=msg_id,
            )

        meta_code: int | None = None
        meta_type: str = ""
        meta_msg: str = ""
        try:
            err_obj = resp.json().get("error") or {}
            if isinstance(err_obj, dict):
                if isinstance(err_obj.get("code"), int):
                    meta_code = err_obj["code"]
                meta_type = str(err_obj.get("type") or "")
                meta_msg = str(err_obj.get("message") or "")[:200]
        except Exception:
            pass

        if resp.status_code == 401 or meta_code == 190 or meta_type == "OAuthException":
            logger.error("Meta WhatsApp Cloud API authentication failed (HTTP %s, code=%s).", resp.status_code, meta_code)
            return WhatsAppDeliveryResult(
                status="FAILED",
                provider="whatsapp_cloud_api",
                message="Meta WhatsApp access token is expired or invalid. Generate a fresh token and update WHATSAPP_ACCESS_TOKEN.",
                is_permanent_error=True,
                error_code="token_expired_or_invalid",
            )

        if meta_code in (131030, 131026, 100):
            logger.error("Meta WhatsApp Cloud API rejected recipient (HTTP %s, code=%s).", resp.status_code, meta_code)
            return WhatsAppDeliveryResult(
                status="FAILED",
                provider="whatsapp_cloud_api",
                message=f"WhatsApp recipient rejected by Meta API (code {meta_code}): {meta_msg or 'invalid or unallowed recipient.'}",
                is_permanent_error=True,
                error_code="invalid_recipient",
            )

        if resp.status_code == 429 or meta_code in (130429, 80007):
            logger.warning("Meta WhatsApp Cloud API rate limit hit (HTTP %s).", resp.status_code)
            return WhatsAppDeliveryResult(
                status="FAILED",
                provider="whatsapp_cloud_api",
                message="Meta WhatsApp Cloud API rate limit exceeded. Retry shortly.",
                is_permanent_error=False,
                error_code="rate_limited",
            )

        is_perm = 400 <= resp.status_code < 500
        err_msg = f"WhatsApp Cloud API returned HTTP {resp.status_code}."
        if meta_msg:
            err_msg = f"WhatsApp HTTP {resp.status_code}: {meta_msg}"
        logger.error("Meta WhatsApp Cloud API rejected message with HTTP %s.", resp.status_code)
        return WhatsAppDeliveryResult(
            status="FAILED",
            provider="whatsapp_cloud_api",
            message=err_msg,
            is_permanent_error=is_perm,
            error_code=f"meta_http_{resp.status_code}",
        )

    def send_test_hello_world(
        self,
        *,
        to_phone_e164: str | None = None,
    ) -> WhatsAppDeliveryResult:
        """Send Meta's approved `hello_world` test template to WHATSAPP_TEST_RECIPIENT."""
        cfg = self.validate_configuration()
        if not cfg.enabled:
            return WhatsAppDeliveryResult(
                status="NOT_CONFIGURED",
                provider="not_configured",
                message="WhatsApp Cloud API is disabled (set WHATSAPP_ENABLED=true in backend/.env).",
                error_code="whatsapp_disabled",
            )
        if cfg.missing_fields:
            return WhatsAppDeliveryResult(
                status="NOT_CONFIGURED",
                provider="not_configured",
                message=f"WhatsApp Cloud API missing configuration: {', '.join(cfg.missing_fields)}.",
                error_code="missing_configuration",
            )

        target_raw = to_phone_e164 if to_phone_e164 is not None else self._settings.WHATSAPP_TEST_RECIPIENT
        if not target_raw:
            return WhatsAppDeliveryResult(
                status="NOT_CONFIGURED",
                provider="not_configured",
                message="WHATSAPP_TEST_RECIPIENT is not configured in backend/.env.",
                error_code="missing_test_recipient",
            )

        try:
            normalized = normalize_e164_phone(target_raw)
        except DomainRuleViolationError as exc:
            return WhatsAppDeliveryResult(
                status="FAILED",
                provider="whatsapp_cloud_api",
                message=exc.message,
                is_permanent_error=True,
                error_code="invalid_recipient",
            )

        payload: dict[str, object] = {
            "messaging_product": "whatsapp",
            "to": normalized.lstrip("+"),
            "type": "template",
            "template": {
                "name": "hello_world",
                "language": {"code": "en_US"},
            },
        }
        return self._post_graph_message(payload)

    def send_assignment_notification(
        self,
        *,
        to_phone_e164: str,
        guardian_name: str,
        student_name: str,
        subject_name: str,
        assignment_title: str,
        classroom_name: str,
        deadline_display: str,
        assignment_url: str,
        is_deadline_update: bool = False,
    ) -> WhatsAppDeliveryResult:
        if not self.is_configured:
            return WhatsAppDeliveryResult(
                status="NOT_CONFIGURED",
                provider="not_configured",
                message=(
                    "WhatsApp Business Cloud API is not configured. Set WHATSAPP_ACCESS_TOKEN "
                    "and WHATSAPP_PHONE_NUMBER_ID in backend/.env."
                ),
            )

        assert self._settings.WHATSAPP_ACCESS_TOKEN is not None
        assert self._settings.WHATSAPP_PHONE_NUMBER_ID is not None

        # Validate E.164 right before outbound send
        try:
            normalized = normalize_e164_phone(to_phone_e164)
        except DomainRuleViolationError as exc:
            return WhatsAppDeliveryResult(
                status="FAILED",
                provider="whatsapp_cloud_api",
                message=exc.message,
                is_permanent_error=True,
            )

        # Meta Cloud API expects digits without leading '+' in `to`
        wa_to = normalized.lstrip("+")

        if self._settings.WHATSAPP_ASSIGNMENT_TEMPLATE_NAME:
            # Approved WhatsApp template message with safe positional body parameters
            payload: dict[str, object] = {
                "messaging_product": "whatsapp",
                "recipient_type": "individual",
                "to": wa_to,
                "type": "template",
                "template": {
                    "name": self._settings.WHATSAPP_ASSIGNMENT_TEMPLATE_NAME,
                    "language": {"code": self._settings.WHATSAPP_TEMPLATE_LANGUAGE},
                    "components": [
                        {
                            "type": "body",
                            "parameters": [
                                {"type": "text", "text": guardian_name[:60]},
                                {"type": "text", "text": student_name[:60]},
                                {"type": "text", "text": subject_name[:60]},
                                {"type": "text", "text": assignment_title[:100]},
                                {"type": "text", "text": classroom_name[:60]},
                                {"type": "text", "text": deadline_display[:60]},
                                {"type": "text", "text": assignment_url[:200]},
                            ],
                        }
                    ],
                },
            }
        else:
            intro = (
                f"The submission deadline has been updated for your child, {student_name}."
                if is_deadline_update
                else f"A new assignment has been published for your child, {student_name}."
            )
            body_text = (
                f"Hello {guardian_name},\n\n"
                f"{intro}\n\n"
                f"Subject: {subject_name}\n"
                f"Assignment: {assignment_title}\n"
                f"Class: {classroom_name}\n"
                f"Deadline: {deadline_display}\n\n"
                f"Please remind your child to complete the assignment on time.\n\n"
                f"View assignment: {assignment_url}\n\n"
                f"— Classora"
            )
            payload = {
                "messaging_product": "whatsapp",
                "recipient_type": "individual",
                "to": wa_to,
                "type": "text",
                "text": {"preview_url": False, "body": body_text},
            }

        return self._post_graph_message(payload)
