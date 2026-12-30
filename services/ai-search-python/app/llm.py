import asyncio
import logging
import math
import time
from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum
from typing import Any, Protocol

import httpx
from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import BaseModel

from app.config import Settings

logger = logging.getLogger(__name__)

MAX_ERROR_MESSAGE_LEN = 400

SYSTEM_INSTRUCTION = """
Act as an e-commerce catalog assistant.
Answer ONLY using the provided product records.
NEVER invent specifications, compatibility, prices, or SKUs not explicitly present in the context.
If the retrieved products do not answer the question, set has_sufficient_info=false and state what is missing.
Cite exact sku values from the context.
""".strip()

OPENAI_JSON_INSTRUCTION = (
    f"{SYSTEM_INSTRUCTION}\n\n"
    "Respond ONLY with a valid JSON object matching this exact schema:\n"
    '{"answer": "<string>", "cited_skus": [{"sku": "<string>", "reason": "<string>"}], '
    '"has_sufficient_info": <boolean>}'
)


class LLMErrorCode(str, Enum):
    LLM_QUOTA_EXCEEDED = "LLM_QUOTA_EXCEEDED"
    LLM_BILLING_EXHAUSTED = "LLM_BILLING_EXHAUSTED"
    LLM_AUTH_ERROR = "LLM_AUTH_ERROR"
    LLM_TIMEOUT = "LLM_TIMEOUT"
    LLM_UNAVAILABLE = "LLM_UNAVAILABLE"
    LLM_NOT_CONFIGURED = "LLM_NOT_CONFIGURED"


_ERROR_PRIORITY: dict[LLMErrorCode, int] = {
    LLMErrorCode.LLM_QUOTA_EXCEEDED: 0,
    LLMErrorCode.LLM_AUTH_ERROR: 1,
    LLMErrorCode.LLM_BILLING_EXHAUSTED: 2,
    LLMErrorCode.LLM_TIMEOUT: 3,
    LLMErrorCode.LLM_UNAVAILABLE: 4,
    LLMErrorCode.LLM_NOT_CONFIGURED: 5,
}


class LLMProviderError(Exception):
    def __init__(
        self,
        code: LLMErrorCode,
        provider: str,
        message: str,
        retry_after_seconds: int | None = None,
        is_daily_quota: bool = False,
        providers_tried: list[str] | None = None,
    ) -> None:
        self.code = code
        self.provider = provider
        self.message = message
        self.retry_after_seconds = retry_after_seconds
        self.is_daily_quota = is_daily_quota
        self.providers_tried = providers_tried
        super().__init__(f"[{provider}] {code.value}: {message}")


class LLMProductCitation(BaseModel):
    sku: str
    reason: str


class LLMGeneratedAnswer(BaseModel):
    answer: str
    cited_skus: list[LLMProductCitation]
    has_sufficient_info: bool


class LLMProvider(Protocol):
    model_name: str

    async def generate_answer(
        self,
        question: str,
        products: list[dict[str, Any]],
    ) -> LLMGeneratedAnswer: ...

    async def aclose(self) -> None: ...


def _sanitize_message(message: str, secrets: Iterable[str]) -> str:
    sanitized = str(message)
    for secret in secrets:
        if secret:
            sanitized = sanitized.replace(secret, "[REDACTED]")
    sanitized = " ".join(sanitized.split())
    if len(sanitized) > MAX_ERROR_MESSAGE_LEN:
        sanitized = sanitized[:MAX_ERROR_MESSAGE_LEN] + "..."
    return sanitized


def _parse_retry_after(value: str | None) -> int | None:
    if not value:
        return None
    stripped = value.strip()
    try:
        parsed = float(stripped)
    except ValueError:
        return None
    if not math.isfinite(parsed) or parsed <= 0:
        return None
    return max(1, math.ceil(parsed))


def _is_daily_quota_text(text: str) -> bool:
    lowered = text.lower()
    return "perday" in lowered or "per day" in lowered or "per_day" in lowered


def _build_user_prompt(question: str, products: list[dict[str, Any]]) -> str:
    return f"Question: {question}\n\nRetrieved product records:\n{products}"


def _collect_gemini_keys(settings: Settings) -> list[str]:
    candidates: list[str] = []
    if settings.gemini_api_key:
        candidates.append(settings.gemini_api_key)
    if settings.gemini_api_keys:
        candidates.extend(settings.gemini_api_keys.split(","))

    deduped: list[str] = []
    seen: set[str] = set()
    for raw in candidates:
        key = raw.strip()
        if key and key not in seen:
            seen.add(key)
            deduped.append(key)
    return deduped


class GeminiLLMProvider:
    def __init__(
        self,
        api_key: str,
        model_name: str,
        timeout_seconds: float,
        provider_name: str = "gemini",
    ) -> None:
        if not api_key or not api_key.strip():
            raise ValueError("Gemini API key is required")
        self._api_key = api_key.strip()
        self.model_name = model_name
        self.provider_name = provider_name
        self._timeout_seconds = timeout_seconds
        self._client = genai.Client(api_key=self._api_key)

    def _classify_api_error(self, exc: genai_errors.APIError) -> LLMProviderError:
        status_code = getattr(exc, "code", None)
        status_text = str(getattr(exc, "status", "") or "")
        message_text = str(getattr(exc, "message", "") or str(exc))
        details_text = str(getattr(exc, "details", "") or "")
        combined = f"{status_text} {message_text} {details_text}"
        combined_upper = combined.upper()
        safe_message = _sanitize_message(message_text or status_text, (self._api_key,))

        if status_code == 429 or "RESOURCE_EXHAUSTED" in combined_upper:
            retry_after: int | None = None
            response = getattr(exc, "response", None)
            headers = getattr(response, "headers", None)
            if headers:
                retry_after = _parse_retry_after(headers.get("retry-after"))
            return LLMProviderError(
                code=LLMErrorCode.LLM_QUOTA_EXCEEDED,
                provider=self.provider_name,
                message=safe_message or "Gemini quota exceeded",
                retry_after_seconds=retry_after,
                is_daily_quota=_is_daily_quota_text(combined),
            )
        if status_code == 402:
            return LLMProviderError(
                code=LLMErrorCode.LLM_BILLING_EXHAUSTED,
                provider=self.provider_name,
                message=safe_message or "Gemini billing exhausted",
            )
        if status_code in (401, 403) or "API_KEY_INVALID" in combined_upper:
            return LLMProviderError(
                code=LLMErrorCode.LLM_AUTH_ERROR,
                provider=self.provider_name,
                message=safe_message or "Gemini authentication failed",
            )
        return LLMProviderError(
            code=LLMErrorCode.LLM_UNAVAILABLE,
            provider=self.provider_name,
            message=safe_message or f"Gemini API error (code={status_code})",
        )

    async def generate_answer(
        self,
        question: str,
        products: list[dict[str, Any]],
    ) -> LLMGeneratedAnswer:
        config = types.GenerateContentConfig(
            system_instruction=SYSTEM_INSTRUCTION,
            response_mime_type="application/json",
            response_schema=LLMGeneratedAnswer,
            temperature=0.1,
            max_output_tokens=700,
        )
        try:
            response = await asyncio.wait_for(
                self._client.aio.models.generate_content(
                    model=self.model_name,
                    contents=[
                        {
                            "role": "user",
                            "parts": [{"text": _build_user_prompt(question, products)}],
                        }
                    ],
                    config=config,
                ),
                timeout=self._timeout_seconds,
            )
        except (asyncio.TimeoutError, TimeoutError) as exc:
            raise LLMProviderError(
                code=LLMErrorCode.LLM_TIMEOUT,
                provider=self.provider_name,
                message=f"Gemini request timed out after {self._timeout_seconds}s",
            ) from exc
        except genai_errors.APIError as exc:
            raise self._classify_api_error(exc) from exc
        except Exception as exc:
            raise LLMProviderError(
                code=LLMErrorCode.LLM_UNAVAILABLE,
                provider=self.provider_name,
                message=_sanitize_message(str(exc), (self._api_key,)),
            ) from exc

        parsed = getattr(response, "parsed", None)
        if isinstance(parsed, LLMGeneratedAnswer):
            return parsed
        text = getattr(response, "text", None)
        if text:
            try:
                return LLMGeneratedAnswer.model_validate_json(text)
            except Exception as exc:
                raise LLMProviderError(
                    code=LLMErrorCode.LLM_UNAVAILABLE,
                    provider=self.provider_name,
                    message=_sanitize_message(f"Invalid JSON from Gemini: {exc}", (self._api_key,)),
                ) from exc
        raise LLMProviderError(
            code=LLMErrorCode.LLM_UNAVAILABLE,
            provider=self.provider_name,
            message="Gemini returned no structured answer",
        )

    async def aclose(self) -> None:
        aio = getattr(self._client, "aio", None)
        close_fn = getattr(aio, "aclose", None)
        if callable(close_fn):
            try:
                await close_fn()
            except Exception:
                logger.debug("Ignoring error while closing Gemini client %s", self.provider_name)


class OpenAICompatibleLLMProvider:
    def __init__(
        self,
        base_url: str,
        model_name: str,
        api_key: str | None,
        timeout_seconds: float,
        provider_name: str = "openai-compat",
    ) -> None:
        self._endpoint = f"{base_url.rstrip('/')}/chat/completions"
        self.model_name = model_name
        self._api_key = api_key.strip() if api_key else ""
        self.provider_name = provider_name
        self._timeout_seconds = timeout_seconds
        self._client = httpx.AsyncClient(timeout=httpx.Timeout(timeout_seconds))

    def _classify_http_error(self, response: httpx.Response) -> LLMProviderError:
        status_code = response.status_code
        body = _sanitize_message(response.text, (self._api_key,))

        if status_code == 429:
            retry_after = _parse_retry_after(response.headers.get("retry-after"))
            return LLMProviderError(
                code=LLMErrorCode.LLM_QUOTA_EXCEEDED,
                provider=self.provider_name,
                message=body or "Provider quota exceeded",
                retry_after_seconds=retry_after,
                is_daily_quota=_is_daily_quota_text(response.text),
            )
        if status_code == 402:
            return LLMProviderError(
                code=LLMErrorCode.LLM_BILLING_EXHAUSTED,
                provider=self.provider_name,
                message=body or "Provider billing exhausted",
            )
        if status_code in (401, 403):
            return LLMProviderError(
                code=LLMErrorCode.LLM_AUTH_ERROR,
                provider=self.provider_name,
                message=body or "Provider authentication failed",
            )
        return LLMProviderError(
            code=LLMErrorCode.LLM_UNAVAILABLE,
            provider=self.provider_name,
            message=body or f"Provider returned HTTP {status_code}",
        )

    async def generate_answer(
        self,
        question: str,
        products: list[dict[str, Any]],
    ) -> LLMGeneratedAnswer:
        headers: dict[str, str] = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"

        payload: dict[str, Any] = {
            "model": self.model_name,
            "messages": [
                {"role": "system", "content": OPENAI_JSON_INSTRUCTION},
                {"role": "user", "content": _build_user_prompt(question, products)},
            ],
            "response_format": {"type": "json_object"},
            "temperature": 0.1,
            "max_tokens": 700,
        }

        try:
            response = await self._client.post(
                self._endpoint,
                headers=headers,
                json=payload,
            )
        except (httpx.TimeoutException, asyncio.TimeoutError, TimeoutError) as exc:
            raise LLMProviderError(
                code=LLMErrorCode.LLM_TIMEOUT,
                provider=self.provider_name,
                message=f"Provider request timed out after {self._timeout_seconds}s",
            ) from exc
        except httpx.RequestError as exc:
            raise LLMProviderError(
                code=LLMErrorCode.LLM_UNAVAILABLE,
                provider=self.provider_name,
                message=_sanitize_message(str(exc), (self._api_key,)),
            ) from exc

        if response.status_code >= 400:
            raise self._classify_http_error(response)

        try:
            data = response.json()
            content = data["choices"][0]["message"]["content"]
            if not isinstance(content, str) or not content.strip():
                raise ValueError("Empty message content")
            return LLMGeneratedAnswer.model_validate_json(content)
        except Exception as exc:
            raise LLMProviderError(
                code=LLMErrorCode.LLM_UNAVAILABLE,
                provider=self.provider_name,
                message=_sanitize_message(
                    f"Invalid structured response from provider: {exc}",
                    (self._api_key,),
                ),
            ) from exc

    async def aclose(self) -> None:
        await self._client.aclose()


@dataclass
class _ProviderSlot:
    slot: str
    provider: LLMProvider
    status: str = "healthy"
    last_error_code: LLMErrorCode | None = None
    last_error_at: float | None = None
    cooldown_until: float = 0.0


class ResilientLLMRouter:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._quota_cooldown_seconds = max(1, settings.llm_quota_cooldown_seconds)
        self._daily_quota_cooldown_seconds = max(1, settings.llm_daily_quota_cooldown_seconds)
        self._slots: list[_ProviderSlot] = []
        self._secrets: list[str] = []
        self._build_slots(settings)

    def _build_slots(self, settings: Settings) -> None:
        order_tokens: list[str] = []
        seen_types: set[str] = set()
        for raw in (settings.llm_fallback_order or "").split(","):
            normalized = raw.strip().lower().replace("-", "_")
            if normalized and normalized not in seen_types:
                seen_types.add(normalized)
                order_tokens.append(normalized)

        for provider_type in order_tokens:
            if provider_type == "gemini":
                gemini_keys = _collect_gemini_keys(settings)
                for idx, api_key in enumerate(gemini_keys, start=1):
                    slot_name = f"gemini-{idx}"
                    self._secrets.append(api_key)
                    provider = GeminiLLMProvider(
                        api_key=api_key,
                        model_name=settings.gemini_model,
                        timeout_seconds=settings.rag_timeout_seconds,
                        provider_name=slot_name,
                    )
                    self._slots.append(_ProviderSlot(slot=slot_name, provider=provider))
            elif provider_type == "openai_compat":
                base_url = (
                    settings.openai_compat_base_url.strip()
                    if settings.openai_compat_base_url
                    else ""
                )
                model_name = (
                    settings.openai_compat_model.strip()
                    if settings.openai_compat_model
                    else ""
                )
                if base_url and model_name:
                    prefix = (settings.openai_compat_name or "openai-compat").strip() or "openai-compat"
                    slot_name = f"{prefix}-1"
                    api_key = (
                        settings.openai_compat_api_key.strip()
                        if settings.openai_compat_api_key
                        else ""
                    )
                    if api_key:
                        self._secrets.append(api_key)
                    provider = OpenAICompatibleLLMProvider(
                        base_url=base_url,
                        model_name=model_name,
                        api_key=api_key or None,
                        timeout_seconds=settings.rag_timeout_seconds,
                        provider_name=slot_name,
                    )
                    self._slots.append(_ProviderSlot(slot=slot_name, provider=provider))
            else:
                logger.warning("Ignoring unknown LLM provider type in llm_fallback_order: %s", provider_type)

    def default_model_name(self) -> str:
        if self._slots:
            return self._slots[0].provider.model_name
        return self._settings.gemini_model

    def _is_slot_available(self, slot: _ProviderSlot, now: float) -> bool:
        if slot.status in ("disabled_auth", "disabled_billing"):
            return False
        if slot.status == "cooldown_quota" and now < slot.cooldown_until:
            return False
        return True

    def _record_failure(self, slot: _ProviderSlot, error: LLMProviderError, now: float) -> None:
        safe_message = _sanitize_message(error.message, self._secrets)
        error.message = safe_message
        slot.last_error_code = error.code
        slot.last_error_at = time.time()

        logger.error(
            "LLM slot failed: slot=%s error_code=%s model=%s reason=%s",
            slot.slot,
            error.code.value,
            slot.provider.model_name,
            safe_message,
        )

        if error.code == LLMErrorCode.LLM_QUOTA_EXCEEDED:
            if error.retry_after_seconds is not None:
                cooldown = error.retry_after_seconds
            elif error.is_daily_quota:
                cooldown = self._daily_quota_cooldown_seconds
            else:
                cooldown = self._quota_cooldown_seconds
            slot.status = "cooldown_quota"
            slot.cooldown_until = now + max(1, cooldown)
        elif error.code == LLMErrorCode.LLM_AUTH_ERROR:
            slot.status = "disabled_auth"
            slot.cooldown_until = 0.0
        elif error.code == LLMErrorCode.LLM_BILLING_EXHAUSTED:
            slot.status = "disabled_billing"
            slot.cooldown_until = 0.0
        else:
            slot.status = "degraded_error"
            slot.cooldown_until = 0.0

    def _select_most_relevant_error(
        self,
        errors: list[LLMProviderError],
        providers_tried: list[str],
    ) -> LLMProviderError:
        if errors:
            best = min(errors, key=lambda err: _ERROR_PRIORITY.get(err.code, 99))
            best.providers_tried = providers_tried
            return best

        # All configured slots were skipped due to cooldown or disabled status.
        candidates: list[LLMProviderError] = []
        now = time.monotonic()
        for slot in self._slots:
            if slot.last_error_code is None:
                continue
            retry_after: int | None = None
            if slot.status == "cooldown_quota" and slot.cooldown_until > now:
                retry_after = max(1, math.ceil(slot.cooldown_until - now))
            candidates.append(
                LLMProviderError(
                    code=slot.last_error_code,
                    provider=slot.slot,
                    message=f"All LLM slots are unavailable ({slot.slot}: {slot.status})",
                    retry_after_seconds=retry_after,
                )
            )
        if candidates:
            best = min(candidates, key=lambda err: _ERROR_PRIORITY.get(err.code, 99))
            best.providers_tried = providers_tried
            return best

        return LLMProviderError(
            code=LLMErrorCode.LLM_UNAVAILABLE,
            provider="none",
            message="All configured LLM providers are currently unavailable",
            providers_tried=providers_tried,
        )

    async def generate_answer(
        self,
        question: str,
        products: list[dict[str, Any]],
    ) -> tuple[LLMGeneratedAnswer, str, str]:
        if not self._slots:
            raise LLMProviderError(
                code=LLMErrorCode.LLM_NOT_CONFIGURED,
                provider="none",
                message="No LLM providers are configured",
                providers_tried=[],
            )

        errors: list[LLMProviderError] = []
        providers_tried: list[str] = []

        for slot in self._slots:
            now = time.monotonic()
            if not self._is_slot_available(slot, now):
                continue

            providers_tried.append(slot.slot)
            try:
                answer = await slot.provider.generate_answer(question, products)
            except LLMProviderError as exc:
                self._record_failure(slot, exc, time.monotonic())
                errors.append(exc)
                continue
            except Exception as exc:
                wrapped = LLMProviderError(
                    code=LLMErrorCode.LLM_UNAVAILABLE,
                    provider=slot.slot,
                    message=_sanitize_message(str(exc), self._secrets),
                )
                self._record_failure(slot, wrapped, time.monotonic())
                errors.append(wrapped)
                continue

            slot.status = "healthy"
            slot.last_error_code = None
            slot.cooldown_until = 0.0
            return answer, slot.slot, slot.provider.model_name

        raise self._select_most_relevant_error(errors, providers_tried)

    def get_status(self) -> dict[str, Any]:
        now = time.monotonic()
        slots_info: list[dict[str, Any]] = []
        available = 0
        for slot in self._slots:
            cooldown_remaining = 0
            effective_status = slot.status
            if slot.status == "cooldown_quota":
                cooldown_remaining = max(0, math.ceil(slot.cooldown_until - now))
                if cooldown_remaining == 0:
                    effective_status = "healthy"
            if self._is_slot_available(slot, now):
                available += 1
            slots_info.append(
                {
                    "slot": slot.slot,
                    "model": slot.provider.model_name,
                    "status": effective_status,
                    "last_error_code": (
                        slot.last_error_code.value if slot.last_error_code is not None else None
                    ),
                    "cooldown_remaining_seconds": cooldown_remaining,
                }
            )
        return {
            "configured_slots": len(self._slots),
            "available_slots": available,
            "slots": slots_info,
        }

    async def aclose(self) -> None:
        for slot in self._slots:
            await slot.provider.aclose()
