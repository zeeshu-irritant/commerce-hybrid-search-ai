[<- README](../README.md) | [Architecture](ARCHITECTURE.md) | [Prev: Data Model & Indexing](DATA_MODEL_AND_INDEXING.md) | [Next: RAG & Resilience](RAG_AND_RESILIENCE.md)

# Search & Ranking

## Candidate retrieval

Lexical retrieval queries the stored `products.search_vector` with `websearch_to_tsquery('english', %s)`, requires `search_vector @@ query`, and orders by `ts_rank_cd(search_vector, query) DESC, id ASC`. The weighted generated vector is documented in [Data Model & Indexing](DATA_MODEL_AND_INDEXING.md).

Dense retrieval embeds the query with the configured BGE model and orders parent products by `product_embeddings.embedding <=> %s::vector ASC` (cosine distance). Candidate generation returns up to 50 products per retrieval path. Vector search runs transactionally and sets `SET LOCAL hnsw.ef_search = 100`; when supported and any search filter is active it also sets `SET LOCAL hnsw.iterative_scan = relaxed_order`.

## Stage 1: Reciprocal Rank Fusion

Hybrid mode runs lexical and vector retrieval concurrently. For a parent product `d`, let `r_lex(d)` and `r_vec(d)` be its 1-based positions in those candidate lists. A missing rank contributes zero:

$$
\operatorname{RRF}(d) =
\sum_{L \in \{lex, vec\}: d \in L}
\frac{1}{60 + r_L(d)}
$$

`RRF_K = 60`. Ties resolve by best contributing rank, then product ID. RRF combines order information without comparing raw text relevance scores to cosine distances.

## Stage 2: Rank-blended Cross-Encoder

The CPU reranker is `cross-encoder/ms-marco-MiniLM-L-6-v2`. It scores query/document pairs containing title, brand, category, and up to 150 description characters. The reranking pool is capped at 25 candidates. Let `r` be the 1-based Stage 1 rank, `c` the 1-based rank after sorting Cross-Encoder logits descending, `w = ce_weight = 0.45`, and `k = blend_k = 10`:

$$
\operatorname{blend}(d) =
\frac{1-w}{k+r} + \frac{w}{k+c}
= \frac{0.55}{10+r} + \frac{0.45}{10+c}
$$

The blend determines order; the raw Cross-Encoder logit remains the reported `rerank_score`. At `ce_weight = 1`, implementation order is pure Cross-Encoder rank. For the default blended mode, ties resolve by descending Cross-Encoder logit and then Stage 1 rank.

The blend is designed to retain retrieval consensus instead of replacing Stage 1 ordering with raw logits, which are not calibrated as retrieval ranks. The checked-in benchmark measures hybrid RRF versus rank-blended reranking, not an isolated pure-logit baseline; it reports NDCG@10 0.8630 to 0.8785 and MRR@10 0.8952 to 0.9091. See [Benchmarks](BENCHMARKS.md) for the reported results and comparison limits.

## Variant-safe filtering

When size or color is requested, search applies every supplied child constraint to the **same** variant row. The `EXISTS` predicate preserves one parent result per product and prevents a match on one child being incorrectly combined with availability/price from another:

```sql
AND EXISTS (
    SELECT 1
    FROM product_variants pv
    WHERE pv.product_id = p.id
      AND (CAST(:size AS text) IS NULL OR lower(pv.size) = lower(CAST(:size AS text)))
      AND (CAST(:color AS text) IS NULL OR lower(pv.color) = lower(CAST(:color AS text)))
      AND (CAST(:inStock AS boolean) IS NULL OR pv.in_stock = CAST(:inStock AS boolean))
      AND (CAST(:minPriceCents AS bigint) IS NULL OR pv.price_cents >= CAST(:minPriceCents AS bigint))
      AND (CAST(:maxPriceCents AS bigint) IS NULL OR pv.price_cents <= CAST(:maxPriceCents AS bigint))
)
```

This is ghost-availability-safe: the generated child `in_stock` is derived from that row's `stock_qty`, and all variant predicates must hold on that row. Without size/color filters, availability and price filters are applied to the parent.

## Batched hydration

After ranking, one query hydrates variant counts and matching child SKUs for all returned parents, using `WHERE product_id = ANY(%s)`. This avoids an N+1 lookup and keeps the output parent-oriented. When variant dimensions are supplied, hydration applies those constraints to the matched-variant list as well as candidate filtering.
