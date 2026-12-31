[<- README](../README.md) | [Architecture](ARCHITECTURE.md) | [Prev: Search & Ranking](SEARCH_AND_RANKING.md) | [Next: Observability & Testing](OBSERVABILITY_AND_TESTING.md)

# RAG & Resilience

## Grounded answers and context budget

`POST /api/v1/ask` retrieves products before calling an LLM. The ask request accepts 1–10 products (`top_k`, default 5); an empty retrieval returns “No matching products were retrieved from the catalog.” without making a generation call. For a non-empty result, Python fetches descriptions in one batched query, truncates each to 800 characters, and supplies only retrieved catalog fields, attributes, variant counts, and matched variant details. The generation request has a 700-token output cap and a 15-second provider timeout.

The system prompt requires answers to use only supplied product records, forbids invented specifications/prices/SKUs, and requires exact SKU citations. Generated citations are accepted only when the SKU matches a retrieved parent product; accepted citation fields are rebuilt from that product record. Unknown SKUs are dropped, and `grounded` is false if any generated citation did not match.

## Provider slot state machine

```mermaid
stateDiagram-v2
    [*] --> healthy
    healthy --> cooldown_quota: HTTP 429
    cooldown_quota --> healthy: cooldown expires and slot is retried
    healthy --> disabled_auth: HTTP 401 or 403
    healthy --> disabled_billing: HTTP 402
    healthy --> degraded_error: timeout or other provider error
    degraded_error --> healthy: later request succeeds
    disabled_auth --> [*]
    disabled_billing --> [*]
```

`ResilientLLMRouter` walks configured `LLM_FALLBACK_ORDER` slots. Multiple unique Gemini keys become independent slots; an optional OpenAI-compatible provider can be added. Quota errors enter `cooldown_quota` using `Retry-After` or configured cooldowns; authentication and billing errors disable the slot. A later successful generation returns a retryable slot to `healthy`. Provider status reports slot/model/error state without exposing credentials.

When all providers fail, Python responds with `X-LLM-Error-Code` and an HTTP 429 for quota exhaustion or 503 otherwise. Java reads the header to classify the failure, increments the fallback metric, and serves matching products from search.

## Cache isolation

Java normalizes the query and optional values, encodes each request dimension with a length prefix, joins the components into a canonical key, and hashes it with SHA-256. Redis keys use the `search:v1:` prefix. Query, limit, category, brand, stock, price bounds, search mode, rerank flag, size, and color are separate dimensions, preventing requests with different filters from sharing cached results. Entries use a 60-second TTL.

## HTTP timeouts and circuit breakers

Java creates separately configured clients via `restClientBuilder.clone()`, so timeout configuration does not leak between search and ask. Both use a 500 ms connect timeout; search has a 1,500 ms read timeout and ask a 15,000 ms read timeout.

Resilience4j circuit breakers are independent: `aiSearch` opens after its configured search failure threshold and protects search calls; `aiAsk` separately protects ask calls. Ask degradation uses the search path, but does not call through or open the `aiSearch` breaker unless that fallback search itself fails.

The checked-in implementation does **not** configure or execute a Resilience4j `TimeLimiter`; actual call bounds are the HTTP client timeouts and the provider's own 15-second generation timeout.

## Two-stage PostgreSQL lexical fallback

If the Python search call fails, Java's PostgreSQL fallback:

1. Runs a strict `websearch_to_tsquery('english', :query)` match and orders by `ts_rank_cd`.
2. Only when the strict query returns no rows, converts `plainto_tsquery` conjunctions from `&` to `|` and retries using `ts_rank`.

Both stages retain category/brand filters and use the same parent-or-variant filtering rules. Results are hydrated with one batched variant query.
