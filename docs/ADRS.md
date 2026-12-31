[<- README](../README.md) | [Architecture](ARCHITECTURE.md) | [Prev: Observability & Testing](OBSERVABILITY_AND_TESTING.md) | [Next: Benchmarks](BENCHMARKS.md)

# Architectural Decision Records

## ADR-01: Keep vector search in PostgreSQL 17

**Context.** Catalog records, full-text search, and semantic retrieval need consistent product identifiers and filters.

**Decision.** Use PostgreSQL 17 with `pgvector` and an HNSW cosine index alongside catalog rows.

**Trade-offs.** One database avoids cross-store synchronization and a separate vector service, but HNSW tuning and filtered ANN behavior remain PostgreSQL operational concerns.

## ADR-02: Embed parents, filter and hydrate child variants in SQL

**Context.** Size/color/inventory produce many child SKUs for a style, while semantic text is shared by those variants.

**Decision.** Store one embedding per parent product. Apply child constraints with SQL `EXISTS`, then hydrate matching variants in a batched query.

**Trade-offs.** This avoids duplicate embeddings per size/color SKU and simplifies indexing work. Variant-aware filters and response hydration require relational SQL and preserve parent-level result identity.

## ADR-03: Blend Cross-Encoder rank with retrieval rank

**Context.** Cross-Encoder logits are useful pairwise relevance scores but should not erase the candidate ordering established by lexical/vector retrieval.

**Decision.** Use a rank-blended Cross-Encoder with `ce_weight = 0.45` and `blend_k = 10` after RRF.

**Trade-offs.** Blending retains retrieval consensus while adding semantic pairwise ranking, at the cost of CPU latency. The checked-in benchmark measures improvement over hybrid RRF; it does not include an isolated pure-logit baseline. See [Search & Ranking](SEARCH_AND_RANKING.md) and [Benchmarks](BENCHMARKS.md).

## ADR-04: Isolate search and ask failure domains

**Context.** LLM answer generation has a different latency and failure profile from product search.

**Decision.** Use independent `aiSearch` and `aiAsk` Resilience4j circuit breakers and separately cloned `RestClient` instances with dedicated timeouts.

**Trade-offs.** Ask failures can degrade to product results without opening the search breaker. Separate configuration adds operational knobs; the implementation uses HTTP timeouts and does not currently add a Resilience4j `TimeLimiter`.

## ADR-05: Switch SQS endpoint and credentials by environment

**Context.** Local Compose needs LocalStack, while AWS should use task-role credentials and the regional SQS endpoint.

**Decision.** Use an endpoint override with test/local credentials when a LocalStack endpoint is configured; leave the endpoint empty in AWS and use the AWS SDK/boto3 default credential chains.

**Trade-offs.** One code path supports local development and AWS without hardcoded production credentials. Environment configuration must keep the endpoint override and local credentials unset in AWS.

## ADR-06: Balance private-network cost and CI resource use

**Context.** Private ECS tasks need outbound access, while a per-AZ NAT design and CUDA-enabled CI runners increase baseline cost.

**Decision.** Terraform provisions one shared NAT Gateway for private egress; Python CI runs on a lean CPU-only GitHub-hosted runner and stubs or avoids loading ML runtimes.

**Trade-offs.** One NAT reduces fixed network cost but creates a shared egress dependency and can route cross-AZ. CPU-only CI is inexpensive and fast but does not validate GPU-specific runtime behavior.
