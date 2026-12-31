import asyncio
import time
from typing import Any, Literal
from uuid import UUID

from pgvector import Vector
from opentelemetry import trace
from psycopg_pool import AsyncConnectionPool
from pydantic import BaseModel, Field, field_validator, model_validator

from app.embeddings import EmbeddingService
from app.reranker import RerankerService

CANDIDATE_POOL_LIMIT = 50
RRF_K = 60
MAX_RERANK_CANDIDATES = 25
HNSW_EF_SEARCH = 100
tracer = trace.get_tracer("ai-search-python")

SearchMode = Literal["hybrid", "lexical", "vector"]


class SearchRequest(BaseModel):
    query: str = Field(..., min_length=1)
    limit: int = Field(default=10, ge=1, le=50)
    category: str | None = None
    brand: str | None = None
    size: str | None = None
    color: str | None = None
    in_stock: bool | None = None
    min_price_cents: int | None = Field(default=None, ge=0)
    max_price_cents: int | None = Field(default=None, ge=0)
    mode: SearchMode = "hybrid"
    enable_rerank: bool = True

    @field_validator("query", mode="before")
    @classmethod
    def _strip_query(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("category", "brand", "size", "color", mode="before")
    @classmethod
    def _normalize_optional_text(cls, value: Any) -> Any:
        if isinstance(value, str):
            stripped = value.strip()
            return stripped or None
        return value

    @model_validator(mode="after")
    def _validate_price_range(self) -> "SearchRequest":
        if (
            self.min_price_cents is not None
            and self.max_price_cents is not None
            and self.min_price_cents > self.max_price_cents
        ):
            raise ValueError("min_price_cents must be less than or equal to max_price_cents")
        return self


class SearchTimings(BaseModel):
    embed_ms: float = 0.0
    lexical_ms: float = 0.0
    vector_ms: float = 0.0
    fusion_ms: float = 0.0
    rerank_ms: float = 0.0
    total_ms: float = 0.0


class MatchedVariantItem(BaseModel):
    variant_sku: str
    size: str | None
    color: str | None
    price_cents: int
    stock_qty: int
    in_stock: bool


class SearchResultItem(BaseModel):
    id: UUID
    sku: str
    title: str
    brand: str
    category: str
    price_cents: int
    currency: str
    in_stock: bool
    attributes: dict[str, Any]
    lexical_rank: int | None = None
    vector_rank: int | None = None
    rrf_score: float | None = None
    rerank_score: float | None = None
    matched_variants: list[MatchedVariantItem] = Field(default_factory=list)
    variant_count: int = 0


class SearchResponse(BaseModel):
    query: str
    mode: SearchMode
    reranked: bool
    total_candidates: int
    timings_ms: SearchTimings
    results: list[SearchResultItem]


def _build_filter_clause(req: SearchRequest) -> tuple[str, list[Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if req.category is not None:
        clauses.append("p.category = %s")
        params.append(req.category)
    if req.brand is not None:
        clauses.append("p.brand = %s")
        params.append(req.brand)
    if req.size is not None or req.color is not None:
        variant_clauses: list[str] = []
        if req.size is not None:
            variant_clauses.append("lower(pv.size) = lower(%s)")
            params.append(req.size)
        if req.color is not None:
            variant_clauses.append("lower(pv.color) = lower(%s)")
            params.append(req.color)
        if req.in_stock is not None:
            variant_clauses.append("pv.in_stock = %s")
            params.append(req.in_stock)
        if req.min_price_cents is not None:
            variant_clauses.append("pv.price_cents >= %s")
            params.append(req.min_price_cents)
        if req.max_price_cents is not None:
            variant_clauses.append("pv.price_cents <= %s")
            params.append(req.max_price_cents)
        clauses.append(
            "EXISTS (SELECT 1 FROM product_variants pv "
            "WHERE pv.product_id = p.id AND "
            + " AND ".join(variant_clauses)
            + ")"
        )
    else:
        if req.in_stock is not None:
            clauses.append("p.in_stock = %s")
            params.append(req.in_stock)
        if req.min_price_cents is not None:
            clauses.append("p.price_cents >= %s")
            params.append(req.min_price_cents)
        if req.max_price_cents is not None:
            clauses.append("p.price_cents <= %s")
            params.append(req.max_price_cents)
    if not clauses:
        return "", params
    return " AND " + " AND ".join(clauses), params


def _row_to_candidate(row: tuple[Any, ...]) -> dict[str, Any]:
    return {
        "id": row[0],
        "sku": row[1],
        "title": row[2],
        "brand": row[3],
        "category": row[4],
        "description": row[5] or "",
        "price_cents": int(row[6]),
        "currency": row[7],
        "in_stock": bool(row[8]),
        "attributes": row[9] if isinstance(row[9], dict) else {},
        "lexical_rank": None,
        "vector_rank": None,
        "rrf_score": None,
        "rerank_score": None,
        "matched_variants": [],
        "variant_count": 0,
    }


async def _lexical_search(
    pool: AsyncConnectionPool,
    req: SearchRequest,
) -> tuple[list[dict[str, Any]], float]:
    start = time.monotonic()
    filter_sql, filter_params = _build_filter_clause(req)
    sql = f"""
        WITH q AS (SELECT websearch_to_tsquery('english', %s) AS query)
        SELECT p.id, p.sku, p.title, p.brand, p.category, p.description,
               p.price_cents, p.currency, p.in_stock, p.attributes
        FROM products p, q
        WHERE p.search_vector @@ q.query
        {filter_sql}
        ORDER BY ts_rank_cd(p.search_vector, q.query) DESC, p.id ASC
        LIMIT %s
    """
    params = [req.query, *filter_params, CANDIDATE_POOL_LIMIT]

    with tracer.start_as_current_span("search.lexical") as span:
        span.set_attribute("search.mode", req.mode)
        async with pool.connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(sql, params)
                rows = await cur.fetchall()

        candidates: list[dict[str, Any]] = []
        for rank, row in enumerate(rows, start=1):
            item = _row_to_candidate(row)
            item["lexical_rank"] = rank
            candidates.append(item)
        span.set_attribute("search.result_count", len(candidates))

    elapsed_ms = (time.monotonic() - start) * 1000.0
    return candidates, elapsed_ms


async def _vector_search(
    pool: AsyncConnectionPool,
    req: SearchRequest,
    query_vector: list[float],
    supports_hnsw_iterative_scan: bool = False,
) -> tuple[list[dict[str, Any]], float]:
    start = time.monotonic()
    filter_sql, filter_params = _build_filter_clause(req)
    sql = f"""
        SELECT p.id, p.sku, p.title, p.brand, p.category, p.description,
               p.price_cents, p.currency, p.in_stock, p.attributes
        FROM product_embeddings pe
        JOIN products p ON p.id = pe.product_id
        WHERE TRUE
        {filter_sql}
        ORDER BY pe.embedding <=> %s::vector ASC, p.id ASC
        LIMIT %s
    """
    params = [*filter_params, Vector(query_vector), CANDIDATE_POOL_LIMIT]
    has_filters = any(
        value is not None
        for value in (
            req.category,
            req.brand,
            req.in_stock,
            req.min_price_cents,
            req.max_price_cents,
            req.size,
            req.color,
        )
    )

    with tracer.start_as_current_span("search.vector") as span:
        span.set_attribute("search.mode", req.mode)
        async with pool.connection() as conn:
            async with conn.transaction():
                await conn.execute(f"SET LOCAL hnsw.ef_search = {HNSW_EF_SEARCH}")
                if supports_hnsw_iterative_scan and has_filters:
                    await conn.execute("SET LOCAL hnsw.iterative_scan = relaxed_order")
                cursor = await conn.execute(sql, params)
                rows = await cursor.fetchall()

        candidates: list[dict[str, Any]] = []
        for rank, row in enumerate(rows, start=1):
            item = _row_to_candidate(row)
            item["vector_rank"] = rank
            candidates.append(item)
        span.set_attribute("search.result_count", len(candidates))

    elapsed_ms = (time.monotonic() - start) * 1000.0
    return candidates, elapsed_ms


def _fuse_rrf(
    lexical_items: list[dict[str, Any]],
    vector_items: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    with tracer.start_as_current_span("search.rrf") as span:
        span.set_attribute("search.lexical_candidate_count", len(lexical_items))
        span.set_attribute("search.vector_candidate_count", len(vector_items))
        merged: dict[UUID, dict[str, Any]] = {}

        for item in lexical_items:
            product_id: UUID = item["id"]
            entry = merged.setdefault(product_id, dict(item))
            rank = item["lexical_rank"]
            entry["lexical_rank"] = rank
            entry["rrf_score"] = (entry["rrf_score"] or 0.0) + (1.0 / (RRF_K + rank))

        for item in vector_items:
            product_id = item["id"]
            if product_id in merged:
                entry = merged[product_id]
            else:
                entry = dict(item)
                merged[product_id] = entry
            rank = item["vector_rank"]
            entry["vector_rank"] = rank
            entry["rrf_score"] = (entry["rrf_score"] or 0.0) + (1.0 / (RRF_K + rank))

        fused = list(merged.values())
        fused.sort(
            key=lambda entry: (
                -(entry["rrf_score"] or 0.0),
                min(
                    entry["lexical_rank"] or CANDIDATE_POOL_LIMIT + 1,
                    entry["vector_rank"] or CANDIDATE_POOL_LIMIT + 1,
                ),
                str(entry["id"]),
            )
        )
        span.set_attribute("search.result_count", len(fused))
        return fused


def _to_result_item(candidate: dict[str, Any]) -> SearchResultItem:
    return SearchResultItem(
        id=candidate["id"],
        sku=candidate["sku"],
        title=candidate["title"],
        brand=candidate["brand"],
        category=candidate["category"],
        price_cents=candidate["price_cents"],
        currency=candidate["currency"],
        in_stock=candidate["in_stock"],
        attributes=candidate["attributes"],
        lexical_rank=candidate["lexical_rank"],
        vector_rank=candidate["vector_rank"],
        rrf_score=round(candidate["rrf_score"], 6) if candidate["rrf_score"] is not None else None,
        rerank_score=(
            round(candidate["rerank_score"], 6)
            if candidate["rerank_score"] is not None
            else None
        ),
        matched_variants=[
            MatchedVariantItem.model_validate(variant)
            for variant in candidate.get("matched_variants", [])
        ],
        variant_count=candidate.get("variant_count", 0),
    )


def _build_variant_join_filter(req: SearchRequest) -> tuple[str, list[Any]]:
    if req.size is None and req.color is None:
        return "", []

    clauses: list[str] = []
    params: list[Any] = []
    if req.size is not None:
        clauses.append("pv.size IS NOT NULL AND lower(pv.size) = lower(%s)")
        params.append(req.size)
    if req.color is not None:
        clauses.append("pv.color IS NOT NULL AND lower(pv.color) = lower(%s)")
        params.append(req.color)
    if req.in_stock is not None:
        clauses.append("pv.in_stock = %s")
        params.append(req.in_stock)
    if req.min_price_cents is not None:
        clauses.append("pv.price_cents >= %s")
        params.append(req.min_price_cents)
    if req.max_price_cents is not None:
        clauses.append("pv.price_cents <= %s")
        params.append(req.max_price_cents)
    return " AND " + " AND ".join(clauses), params


async def _hydrate_variants(
    pool: AsyncConnectionPool,
    candidates: list[dict[str, Any]],
    req: SearchRequest,
) -> None:
    with tracer.start_as_current_span("search.hydrate_variants") as span:
        span.set_attribute("search.mode", req.mode)
        span.set_attribute("search.result_count", len(candidates))
        if not candidates:
            return

        product_ids = [candidate["id"] for candidate in candidates]
        variant_filter_sql, variant_filter_params = _build_variant_join_filter(req)
        sql = f"""
        WITH variant_counts AS (
            SELECT product_id, count(*) AS variant_count
            FROM product_variants
            WHERE product_id = ANY(%s)
            GROUP BY product_id
        )
        SELECT counts.product_id, counts.variant_count,
               pv.variant_sku, pv.size, pv.color, pv.price_cents,
               pv.stock_qty, pv.in_stock
        FROM variant_counts counts
        LEFT JOIN product_variants pv
          ON pv.product_id = counts.product_id
          {variant_filter_sql}
        ORDER BY counts.product_id,
                 pv.in_stock DESC NULLS LAST,
                 pv.price_cents ASC NULLS LAST,
                 pv.variant_sku ASC NULLS LAST
        """

        async with pool.connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(sql, [product_ids, *variant_filter_params])
                rows = await cur.fetchall()

        candidates_by_id = {candidate["id"]: candidate for candidate in candidates}
        for product_id, variant_count, variant_sku, size, color, price, stock_qty, in_stock in rows:
            candidate = candidates_by_id[product_id]
            candidate["variant_count"] = int(variant_count)
            if variant_sku is not None:
                candidate["matched_variants"].append(
                    {
                        "variant_sku": variant_sku,
                        "size": size,
                        "color": color,
                        "price_cents": int(price),
                        "stock_qty": int(stock_qty),
                        "in_stock": bool(in_stock),
                    }
                )


async def execute_search(
    pool: AsyncConnectionPool,
    embedder: EmbeddingService,
    reranker: RerankerService,
    req: SearchRequest,
    rerank_candidates: int = 12,
    rerank_ce_weight: float = 0.45,
    rerank_blend_k: int = 10,
    supports_hnsw_iterative_scan: bool = False,
) -> SearchResponse:
    total_start = time.monotonic()
    timings = SearchTimings()

    query_vector: list[float] | None = None
    if req.mode in ("hybrid", "vector"):
        with tracer.start_as_current_span("search.embed") as span:
            span.set_attribute("search.mode", req.mode)
            embed_start = time.monotonic()
            query_vector = await asyncio.to_thread(embedder.embed_query, req.query)
            timings.embed_ms = round((time.monotonic() - embed_start) * 1000.0, 2)
            span.set_attribute("search.embedding_dimensions", len(query_vector))

    lexical_items: list[dict[str, Any]] = []
    vector_items: list[dict[str, Any]] = []

    if req.mode == "hybrid":
        assert query_vector is not None
        (lexical_items, lex_ms), (vector_items, vec_ms) = await asyncio.gather(
            _lexical_search(pool, req),
            _vector_search(pool, req, query_vector, supports_hnsw_iterative_scan),
        )
        timings.lexical_ms = round(lex_ms, 2)
        timings.vector_ms = round(vec_ms, 2)

        fusion_start = time.monotonic()
        candidates = _fuse_rrf(lexical_items, vector_items)
        timings.fusion_ms = round((time.monotonic() - fusion_start) * 1000.0, 2)
    elif req.mode == "lexical":
        candidates, lex_ms = await _lexical_search(pool, req)
        timings.lexical_ms = round(lex_ms, 2)
    else:
        assert query_vector is not None
        candidates, vec_ms = await _vector_search(
            pool,
            req,
            query_vector,
            supports_hnsw_iterative_scan,
        )
        timings.vector_ms = round(vec_ms, 2)

    total_candidates = len(candidates)

    reranked = False
    with tracer.start_as_current_span("search.rerank") as span:
        span.set_attribute("search.mode", req.mode)
        span.set_attribute("search.enable_rerank", req.enable_rerank)
        if req.enable_rerank and candidates:
            rerank_start = time.monotonic()
            rerank_pool_size = min(MAX_RERANK_CANDIDATES, max(req.limit, rerank_candidates))
            finalists = candidates[:rerank_pool_size]
            candidates = await asyncio.to_thread(
                reranker.rerank,
                req.query,
                finalists,
                req.limit,
                rerank_ce_weight,
                rerank_blend_k,
            )
            timings.rerank_ms = round((time.monotonic() - rerank_start) * 1000.0, 2)
            reranked = True
        else:
            candidates = candidates[: req.limit]
        span.set_attribute("search.result_count", len(candidates))

    await _hydrate_variants(pool, candidates, req)
    timings.total_ms = round((time.monotonic() - total_start) * 1000.0, 2)
    return SearchResponse(
        query=req.query,
        mode=req.mode,
        reranked=reranked,
        total_candidates=total_candidates,
        timings_ms=timings,
        results=[_to_result_item(item) for item in candidates],
    )
