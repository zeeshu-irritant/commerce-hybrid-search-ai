import asyncio
import time
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, Field, field_validator, model_validator
from psycopg_pool import AsyncConnectionPool

from app.config import Settings
from app.llm import LLMProvider
from app.search import SearchRequest, SearchResultItem, execute_search


class AskRequest(BaseModel):
    question: str = Field(..., min_length=3, max_length=500)
    top_k: int = Field(default=5, ge=1, le=10)
    category: str | None = None
    brand: str | None = None
    in_stock: bool | None = None
    min_price_cents: int | None = Field(default=None, ge=0)
    max_price_cents: int | None = Field(default=None, ge=0)

    @field_validator("question", mode="before")
    @classmethod
    def trim_question(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("category", "brand", mode="before")
    @classmethod
    def normalize_optional_text(cls, value: Any) -> Any:
        if isinstance(value, str):
            stripped = value.strip()
            return stripped or None
        return value

    @model_validator(mode="after")
    def validate_price_range(self) -> "AskRequest":
        if (
            self.min_price_cents is not None
            and self.max_price_cents is not None
            and self.min_price_cents > self.max_price_cents
        ):
            raise ValueError("min_price_cents must be less than or equal to max_price_cents")
        return self


class CitationItem(BaseModel):
    product_id: UUID
    sku: str
    title: str
    price_cents: int
    currency: str
    in_stock: bool
    reason: str


class RagTimings(BaseModel):
    retrieval_ms: float
    generation_ms: float
    total_ms: float


class AskResponse(BaseModel):
    question: str
    answer: str
    has_sufficient_info: bool
    grounded: bool
    model: str
    citations: list[CitationItem]
    retrieved_products: list[SearchResultItem]
    timings_ms: RagTimings


async def execute_ask(
    pool: AsyncConnectionPool,
    embedder: Any,
    reranker: Any,
    llm_provider: LLMProvider | None,
    settings: Settings,
    request: AskRequest,
) -> AskResponse:
    total_start = time.monotonic()
    retrieval_start = time.monotonic()
    search_request = SearchRequest(
        query=request.question,
        limit=request.top_k,
        category=request.category,
        brand=request.brand,
        in_stock=request.in_stock,
        min_price_cents=request.min_price_cents,
        max_price_cents=request.max_price_cents,
        mode="hybrid",
        enable_rerank=True,
    )
    search_response = await execute_search(
        pool,
        embedder,
        reranker,
        search_request,
        rerank_candidates=settings.rerank_candidates,
    )
    retrieval_ms = (time.monotonic() - retrieval_start) * 1000.0
    products = search_response.results

    if not products:
        total_ms = (time.monotonic() - total_start) * 1000.0
        return AskResponse(
            question=request.question,
            answer="No matching products were retrieved from the catalog.",
            has_sufficient_info=False,
            grounded=True,
            model=llm_provider.model_name if llm_provider is not None else settings.gemini_model,
            citations=[],
            retrieved_products=[],
            timings_ms=RagTimings(
                retrieval_ms=round(retrieval_ms, 2),
                generation_ms=0.0,
                total_ms=round(total_ms, 2),
            ),
        )

    if llm_provider is None:
        raise HTTPException(
            status_code=503,
            detail="Gemini LLM is unavailable because GEMINI_API_KEY is not configured",
        )

    product_ids = [product.id for product in products]
    async with pool.connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                """
                SELECT id, description
                FROM products
                WHERE id = ANY(%s)
                """,
                (product_ids,),
            )
            rows = await cur.fetchall()
    descriptions = {
        product_id: str(description or "")[:800]
        for product_id, description in rows
    }

    llm_context = [
        {
            "id": str(product.id),
            "sku": product.sku,
            "title": product.title,
            "brand": product.brand,
            "category": product.category,
            "price_cents": product.price_cents,
            "currency": product.currency,
            "in_stock": product.in_stock,
            "attributes": product.attributes,
            "description": descriptions.get(product.id, ""),
        }
        for product in products
    ]

    generation_start = time.monotonic()
    try:
        generated = await llm_provider.generate_answer(request.question, llm_context)
    except asyncio.TimeoutError as exception:
        raise HTTPException(
            status_code=503,
            detail="The Gemini RAG generation timed out",
        ) from exception
    except Exception as exception:
        raise HTTPException(
            status_code=503,
            detail=f"The Gemini RAG generation failed: {exception}",
        ) from exception
    generation_ms = (time.monotonic() - generation_start) * 1000.0

    products_by_sku = {product.sku: product for product in products}
    citations: list[CitationItem] = []
    for citation in generated.cited_skus:
        product = products_by_sku.get(citation.sku)
        if product is None:
            continue
        citations.append(
            CitationItem(
                product_id=product.id,
                sku=product.sku,
                title=product.title,
                price_cents=product.price_cents,
                currency=product.currency,
                in_stock=product.in_stock,
                reason=citation.reason,
            )
        )

    grounded = all(
        citation.sku in products_by_sku
        for citation in generated.cited_skus
    )
    total_ms = (time.monotonic() - total_start) * 1000.0
    return AskResponse(
        question=request.question,
        answer=generated.answer,
        has_sufficient_info=generated.has_sufficient_info,
        grounded=grounded,
        model=llm_provider.model_name,
        citations=citations,
        retrieved_products=products,
        timings_ms=RagTimings(
            retrieval_ms=round(retrieval_ms, 2),
            generation_ms=round(generation_ms, 2),
            total_ms=round(total_ms, 2),
        ),
    )
