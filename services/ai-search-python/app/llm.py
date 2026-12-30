import asyncio
from typing import Protocol

from google import genai
from google.genai import types
from pydantic import BaseModel

from app.config import Settings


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
        products: list[dict],
    ) -> LLMGeneratedAnswer: ...


class GeminiLLMProvider:
    def __init__(self, settings: Settings) -> None:
        if not settings.gemini_api_key:
            raise ValueError("Gemini API key is required")
        self.model_name = settings.gemini_model
        self._settings = settings
        self._client = genai.Client(api_key=settings.gemini_api_key)

    async def generate_answer(
        self,
        question: str,
        products: list[dict],
    ) -> LLMGeneratedAnswer:
        system_instruction = """
Act as an e-commerce catalog assistant.
Answer ONLY using the provided product records.
NEVER invent specifications, compatibility, prices, or SKUs not explicitly present in the context.
If the retrieved products do not answer the question, set has_sufficient_info=false and state what is missing.
Cite exact sku values from the context.
""".strip()
        config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            response_mime_type="application/json",
            response_schema=LLMGeneratedAnswer,
            temperature=0.1,
            max_output_tokens=700,
        )
        response = await asyncio.wait_for(
            self._client.aio.models.generate_content(
                model=self.model_name,
                contents=[
                    {
                        "role": "user",
                        "parts": [
                            {
                                "text": (
                                    f"Question: {question}\n\n"
                                    f"Retrieved product records:\n{products}"
                                )
                            }
                        ],
                    }
                ],
                config=config,
            ),
            timeout=self._settings.rag_timeout_seconds,
        )
        parsed = getattr(response, "parsed", None)
        if isinstance(parsed, LLMGeneratedAnswer):
            return parsed
        text = getattr(response, "text", None)
        if text:
            return LLMGeneratedAnswer.model_validate_json(text)
        raise RuntimeError("Gemini returned no structured answer")
