# Commerce Hybrid Search & Grounded AI

A commerce discovery platform that combines a Java catalog gateway with Python hybrid retrieval and grounded product Q&A. It is designed to run locally with Docker Compose and uses PostgreSQL as the shared source of truth for catalog, lexical search, and vector retrieval.

## Architecture

| Component | Role |
| --- | --- |
| Java 25 / Spring Boot 4 gateway | Catalog APIs, Redis query caching, and the public search and ask endpoints |
| Python 3.12 / FastAPI | Hybrid search, cross-encoder reranking, grounded RAG, and asynchronous embedding indexing |
| PostgreSQL 17 + `pgvector` | Catalog database, full-text search, and 384-dimensional HNSW vector index |
| Redis | Cache-aside acceleration for repeated gateway search requests |
| LocalStack SQS | Local catalog-event queue for decoupled embedding indexing |
| Jaeger | Local distributed tracing UI and OTLP collector |

Java communicates with the Python search service through isolated Resilience4j circuit breakers and an 800 ms time limiter. When the AI service is unavailable or times out, the gateway falls back to PostgreSQL lexical search.

## Search and reliability highlights

- **Hybrid retrieval:** PostgreSQL lexical and `pgvector` semantic result lists are fused with Reciprocal Rank Fusion (RRF), then re-ranked with a Cross-Encoder using a rank-blended score (`ce_weight=0.45`, `blend_k=10` by default).
- **Apparel variant safety:** Apparel embeddings are generated for parent products only. Variant size/color/availability constraints are applied to variant records, avoiding ghost availability from a parent-level stock flag; filtered HNSW searches use `hnsw.iterative_scan = relaxed_order` when supported.
- **Resilient gateway:** Circuit breakers are isolated from the 800 ms AI request time limit. The two-stage PostgreSQL lexical fallback keeps search available when the Python service is degraded.
- **Provider failover:** `ResilientLLMRouter` supports Gemini and OpenAI-compatible providers, with typed quota, billing, authentication, timeout, and availability errors. Quota cooldown and permanently disabled authentication slots are exposed as key-free status metrics.
- **Grounded answers:** LLM citations are checked against retrieved products, then enriched from authoritative catalog fields before returning.

## Distributed Tracing (Jaeger)

Start the stack with Docker Compose, then open [http://localhost:16686](http://localhost:16686) to inspect end-to-end traces from `catalog-java` through `ai-search-python`, including search pipeline and RAG spans.

## Benchmark snapshot

Slice 6.5 benchmark results use 25 curated queries and 20,001 embedded SKUs. The benchmark is deterministic and makes no LLM API calls.

| Measurement | Result |
| --- | ---: |
| Hybrid RRF + reranker NDCG@10 | **0.8785** |
| NDCG@10 lift over lexical search | **+61.2%** |
| Hybrid RRF + reranker MRR@10 | **0.9091** |
| Gateway cold-cache p50 | 187.7 ms |
| Gateway warm-cache p50 | **5.9 ms** |
| Gateway warm-cache p95 | **7.2 ms** |
| Warm-cache latency improvement | **about 30x at p50** |

The benchmark's warm-cache pass recorded 100% cache hits. See [`docs/BENCHMARKS.md`](docs/BENCHMARKS.md) for the dataset, methodology, and complete results.

## Quickstart

1. Create a root `.env` file with your Gemini key. OpenAI-compatible failover settings are optional:

   ```dotenv
   GEMINI_API_KEY=your-gemini-api-key

   # Optional OpenAI-compatible fallback provider:
   OPENAI_COMPAT_NAME=openai-compat
   OPENAI_COMPAT_BASE_URL=https://your-provider.example/v1
   OPENAI_COMPAT_API_KEY=your-fallback-api-key
   OPENAI_COMPAT_MODEL=your-model-name
   LLM_FALLBACK_ORDER=gemini,openai_compat
   ```

2. Start the stack:

   ```sh
   docker compose up -d --build
   ```

   The first startup downloads the configured embedding and reranker models. The catalog gateway is at `http://localhost:8080`; the AI service health endpoint is `http://localhost:8000/health`, and Jaeger is at `http://localhost:16686`.

## API examples

### Upsert a product

```sh
curl -X POST http://localhost:8080/api/v1/products \
  -H "Content-Type: application/json" \
  -d '{
    "sku": "TEE-001",
    "title": "Classic Cotton T-Shirt",
    "description": "Soft cotton everyday t-shirt",
    "category": "Apparel",
    "brand": "Example",
    "priceCents": 2599,
    "currency": "USD",
    "inStock": true,
    "variants": [
      {"variantSku": "TEE-001-M-BLK", "size": "M", "color": "Black", "priceCents": 2599, "stockQty": 12}
    ]
  }'
```

PowerShell:

```powershell
$product = @{
  sku = "TEE-001"; title = "Classic Cotton T-Shirt"
  description = "Soft cotton everyday t-shirt"; category = "Apparel"
  brand = "Example"; priceCents = 2599; currency = "USD"; inStock = $true
} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri "http://localhost:8080/api/v1/products" `
  -ContentType "application/json" -Body $product
```

### Search with size and color filters

```sh
curl -G http://localhost:8080/api/v1/search \
  --data-urlencode "q=comfortable black cotton t-shirt" \
  --data-urlencode "size=M" \
  --data-urlencode "color=Black" \
  --data-urlencode "limit=10"
```

PowerShell:

```powershell
Invoke-RestMethod -Method Get `
  -Uri "http://localhost:8080/api/v1/search?q=comfortable%20black%20cotton%20t-shirt&size=M&color=Black&limit=10"
```

### Ask the grounded shopping assistant

```sh
curl -X POST http://localhost:8080/api/v1/ask \
  -H "Content-Type: application/json" \
  -d '{"question":"Which black medium t-shirts are in stock?","topK":5,"size":"M","color":"Black","inStock":true}'
```

PowerShell:

```powershell
$ask = @{
  question = "Which black medium t-shirts are in stock?"
  topK = 5; size = "M"; color = "Black"; inStock = $true
} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri "http://localhost:8080/api/v1/ask" `
  -ContentType "application/json" -Body $ask
```

## Development

- Java service: `cd services/catalog-java; ./mvnw test -B`
- Python unit tests: install the `dev` dependency group and run `pytest` from `services/ai-search-python`. The fast unit suite mocks network/provider and ML model boundaries; it does not require PostgreSQL, LocalStack, downloaded models, or provider credentials.
- CI runs the Java and Python test jobs in parallel on GitHub Actions.
