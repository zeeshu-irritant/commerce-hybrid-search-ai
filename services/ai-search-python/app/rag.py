import time
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from opentelemetry import trace
from pydantic import BaseModel, Field, field_validator, model_validator
from psycopg_pool import AsyncConnectionPool

from app.config import Settings
from app.llm import LLMErrorCode, LLMProviderError, ResilientLLMRouter
from app.search import SearchRequest, SearchResultItem, execute_search

tracer = trace.get_tracer("ai-search-python")


class AskRequest(BaseModel):
    question: str = Field(..., min_length=3, max_length=500)
    top_k: int = Field(default=5, ge=1, le=10)
    category: str | None = None
    brand: str | None = None
    size: str | None = None
    color: str | None = None
    in_stock: bool | None = None
    min_price_cents: int | None = Field(default=None, ge=0)
    max_price_cents: int | None = Field(default=None, ge=0)

    @field_validator("question", mode="before")
    @classmethod
    def trim_question(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("category", "brand", "size", "color", mode="before")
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
    provider: str | None = None
    citations: list[CitationItem]
    retrieved_products: list[SearchResultItem]
    timings_ms: RagTimings


async def execute_ask(
    pool: AsyncConnectionPool,
    embedder: Any,
    reranker: Any,
    llm_router: ResilientLLMRouter,
    settings: Settings,
    request: AskRequest,
    supports_hnsw_iterative_scan: bool = False,
) -> AskResponse:
    total_start = time.monotonic()
    retrieval_start = time.monotonic()
    search_request = SearchRequest(
        query=request.question,
        limit=request.top_k,
        category=request.category,
        brand=request.brand,
        size=request.size,
        color=request.color,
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
        supports_hnsw_iterative_scan=supports_hnsw_iterative_scan,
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
            model=llm_router.default_model_name(),
            provider=None,
            citations=[],
            retrieved_products=[],
            timings_ms=RagTimings(
                retrieval_ms=round(retrieval_ms, 2),
                generation_ms=0.0,
                total_ms=round(total_ms, 2),
            ),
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

    llm_context = []
    for product in products:
        matched_variants = [
            variant.model_dump(mode="json") for variant in product.matched_variants
        ]
        variant_summary = "; ".join(
            f"{variant.size or 'Any size'} {variant.color or 'Any color'}: "
            f"price_cents={variant.price_cents} {product.currency}, "
            f"{'in stock' if variant.in_stock else 'out of stock'} "
            f"(quantity {variant.stock_qty})"
            for variant in product.matched_variants
        )
        llm_context.append({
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
            "variant_count": product.variant_count,
            "matched_variants": matched_variants,
            "variant_summary": variant_summary,
        })

    generation_start = time.monotonic()
    with tracer.start_as_current_span("rag.llm_generate") as span:
        try:
            generated, provider_slot, model_name = await llm_router.generate_answer(
                request.question,
                llm_context,
            )
        except LLMProviderError as exception:
            status_code = 429 if exception.code == LLMErrorCode.LLM_QUOTA_EXCEEDED else 503
            raise HTTPException(
                status_code=status_code,
                headers={"X-LLM-Error-Code": exception.code.value},
                detail={
                    "error_code": exception.code.value,
                    "message": exception.message,
                    "providers_tried": exception.providers_tried or [],
                },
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
        span.set_attribute("llm.provider", str(provider_slot or "unknown")[:64])
        span.set_attribute("llm.model", str(model_name)[:128])
        span.set_attribute("rag.grounded", grounded)
        span.set_attribute("rag.citations_count", len(citations))

    total_ms = (time.monotonic() - total_start) * 1000.0
    return AskResponse(
        question=request.question,
        answer=generated.answer,
        has_sufficient_info=generated.has_sufficient_info,
        grounded=grounded,
        model=model_name,
        provider=provider_slot,
        citations=citations,
        retrieved_products=products,
        timings_ms=RagTimings(
            retrieval_ms=round(retrieval_ms, 2),
            generation_ms=round(generation_ms, 2),
            total_ms=round(total_ms, 2),
        ),
    )
