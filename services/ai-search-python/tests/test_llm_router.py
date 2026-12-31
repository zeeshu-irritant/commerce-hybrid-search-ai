import asyncio

from app.config import Settings
from app.llm import (
    LLMErrorCode,
    LLMGeneratedAnswer,
    LLMProviderError,
    ResilientLLMRouter,
)


class FakeProvider:
    def __init__(self, slot, outcome):
        self.model_name = f"model-{slot}"
        self.slot = slot
        self.outcome = outcome
        self.calls = 0

    async def generate_answer(self, _question, _products):
        self.calls += 1
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome

    async def aclose(self):
        pass


def _build_router(monkeypatch, first_outcome):
    providers = {}

    def make_provider(*, provider_name, **_kwargs):
        outcome = first_outcome if provider_name == "gemini-1" else LLMGeneratedAnswer(
            answer="Found a match",
            cited_skus=[],
            has_sufficient_info=True,
        )
        providers[provider_name] = FakeProvider(provider_name, outcome)
        return providers[provider_name]

    monkeypatch.setattr("app.llm.GeminiLLMProvider", make_provider)
    settings = Settings(
        database_url="postgresql://unused",
        gemini_api_key="secret-gemini-key-1",
        gemini_api_keys="secret-gemini-key-2",
        llm_fallback_order="gemini",
        llm_quota_cooldown_seconds=60,
    )
    return ResilientLLMRouter(settings), providers


def test_quota_error_cools_down_first_slot_and_fails_over(monkeypatch):
    router, providers = _build_router(
        monkeypatch,
        LLMProviderError(
            LLMErrorCode.LLM_QUOTA_EXCEEDED,
            "gemini-1",
            "quota exceeded",
        ),
    )

    answer, provider, _model = asyncio.run(router.generate_answer("question", []))

    assert answer.answer == "Found a match"
    assert provider == "gemini-2"
    assert providers["gemini-1"].calls == 1
    first_slot = router.get_status()["slots"][0]
    assert first_slot["status"] == "cooldown_quota"
    assert first_slot["last_error_code"] == "LLM_QUOTA_EXCEEDED"
    assert first_slot["cooldown_remaining_seconds"] > 0


def test_auth_error_disables_slot_and_skips_it_on_following_calls(monkeypatch):
    router, providers = _build_router(
        monkeypatch,
        LLMProviderError(
            LLMErrorCode.LLM_AUTH_ERROR,
            "gemini-1",
            "invalid API key",
        ),
    )

    asyncio.run(router.generate_answer("question", []))
    first_slot = router.get_status()["slots"][0]
    assert first_slot["status"] == "disabled_auth"
    assert first_slot["last_error_code"] == "LLM_AUTH_ERROR"

    asyncio.run(router.generate_answer("question", []))

    assert providers["gemini-1"].calls == 1
    assert providers["gemini-2"].calls == 2


def test_status_reports_slot_errors_without_exposing_api_keys(monkeypatch):
    router, _providers = _build_router(
        monkeypatch,
        LLMProviderError(
            LLMErrorCode.LLM_AUTH_ERROR,
            "gemini-1",
            "invalid API key",
        ),
    )

    asyncio.run(router.generate_answer("question", []))
    status = router.get_status()
    status_text = str(status)

    assert status["configured_slots"] == 2
    assert status["slots"][0]["status"] == "disabled_auth"
    assert status["slots"][0]["last_error_code"] == "LLM_AUTH_ERROR"
    assert "secret-gemini-key-1" not in status_text
    assert "secret-gemini-key-2" not in status_text
