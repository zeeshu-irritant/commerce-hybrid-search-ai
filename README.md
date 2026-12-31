# Commerce Hybrid Search & Grounded AI

**A resilient commerce search platform combining PostgreSQL hybrid retrieval, ML reranking, and citation-checked product answers.**

[![CI](https://github.com/zeeshu-irritant/commerce-hybrid-search-ai/actions/workflows/ci.yml/badge.svg)](https://github.com/zeeshu-irritant/commerce-hybrid-search-ai/actions/workflows/ci.yml)
![Release](https://img.shields.io/badge/release-v1.0.0-2ea44f?style=flat&logo=github&logoColor=white)
![Unit tests](https://img.shields.io/badge/tests-24%20unit%20(11%20Java%20%C2%B7%2013%20Python)-0969da?style=flat&logo=pytest&logoColor=white)
![Terraform](https://img.shields.io/badge/terraform-validated-7B42BC?style=flat&logo=terraform&logoColor=white)
[![License: MIT](https://img.shields.io/badge/license-MIT-2ea44f?style=flat&logo=opensourceinitiative&logoColor=white)](LICENSE)

## Stack

**Backend & AI**

![Java](https://img.shields.io/badge/Java-25-ED8B00?style=flat&logo=openjdk&logoColor=white)
![Spring Boot](https://img.shields.io/badge/Spring%20Boot-4.2-6DB33F?style=flat&logo=springboot&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=flat&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-ASGI-009688?style=flat&logo=fastapi&logoColor=white)
![PyTorch](https://img.shields.io/badge/PyTorch-CPU%20inference-EE4C2C?style=flat&logo=pytorch&logoColor=white)
![Hugging Face](https://img.shields.io/badge/Hugging%20Face-BGE%20%2B%20MiniLM-FFD21E?style=flat&logo=huggingface&logoColor=white)

**Data & Cloud**

![PostgreSQL](https://img.shields.io/badge/PostgreSQL-17%20%2B%20pgvector-4169E1?style=flat&logo=postgresql&logoColor=white)
![Redis](https://img.shields.io/badge/Redis-7-DC382D?style=flat&logo=redis&logoColor=white)
![AWS](https://img.shields.io/badge/AWS-ECS%20%C2%B7%20RDS%20%C2%B7%20SQS%20%C2%B7%20Secrets-FF9900?style=flat&logo=data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCIgZmlsbD0id2hpdGUiPjxwYXRoIGQ9Ik0xOS4zNSAxMC4wNEE3LjQ5IDcuNDkgMCAwIDAgMTIgNEM5LjExIDQgNi42IDUuNjQgNS4zNSA4LjA0QTUuOTk0IDUuOTk0IDAgMCAwIDAgMTRjMCAzLjMxIDIuNjkgNiA2IDZoMTNjMi43NiAwIDUtMi4yNCA1LTUgMC0yLjY0LTIuMDUtNC43OC00LjY1LTQuOTZ6Ii8%2BPC9zdmc%2B)
![Terraform](https://img.shields.io/badge/Terraform-IaC-7B42BC?style=flat&logo=terraform&logoColor=white)

**Resilience, Observability & DevOps**

![Resilience4j](https://img.shields.io/badge/Resilience4j-Circuit%20Breakers-4B5563?style=flat&logo=data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCIgZmlsbD0id2hpdGUiPjxwYXRoIGZpbGwtcnVsZT0iZXZlbm9kZCIgZD0iTTEyIDFMMyA1djZjMCA1LjU1IDMuODQgMTAuNzQgOSAxMiA1LjE2LTEuMjYgOS02LjQ1IDktMTJWNWwtOS00em0tMiAxNWwtNC00IDEuNDEtMS40MUwxMCAxMy4xN2w2LjU5LTYuNTlMMTggOGwtOCA4eiIvPjwvc3ZnPg%3D%3D)
![OpenTelemetry](https://img.shields.io/badge/OpenTelemetry-OTLP-000000?style=flat&logo=opentelemetry&logoColor=white)
![Jaeger](https://img.shields.io/badge/Jaeger-v2%20Tracing-60D0E4?style=flat&logo=jaeger&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?style=flat&logo=docker&logoColor=white)
![GitHub Actions](https://img.shields.io/badge/GitHub%20Actions-CI-2088FF?style=flat&logo=githubactions&logoColor=white)

## Documentation Map

| Guide | What it covers |
| --- | --- |
| [System architecture](docs/ARCHITECTURE.md) | Service boundaries, request lifecycles, and deployment topology |
| [Data model & indexing](docs/DATA_MODEL_AND_INDEXING.md) | Catalog schema, parent embeddings, variants, and async indexing |
| [Search & ranking](docs/SEARCH_AND_RANKING.md) | PostgreSQL retrieval, RRF, Cross-Encoder reranking, and variant filters |
| [RAG & resilience](docs/RAG_AND_RESILIENCE.md) | Grounded answers, LLM routing, cache isolation, and fallbacks |
| [Observability & testing](docs/OBSERVABILITY_AND_TESTING.md) | Distributed tracing, evaluation, metrics, and CI |
| [Architectural decisions](docs/ADRS.md) | Context, decisions, and trade-offs behind key design choices |
| [Benchmarks](docs/BENCHMARKS.md) | Offline retrieval quality and gateway/cache latency results |
| [AWS deployment runbook](infra/terraform/README.md) | Terraform deployment, secrets, operations, and teardown |

## At a glance

| Measure | Verified result |
| --- | ---: |
| Hybrid rerank NDCG@10 | **0.8785** |
| NDCG@10 lift over lexical | **+61.2%** |
| Hybrid rerank MRR@10 | **0.9091** |
| Hybrid rerank Recall@10 | **0.8489** |
| Hybrid rerank zero-result rate | **0.0%** |
| Redis warm-cache latency | **5.9 ms p50 / 7.2 ms p95** |
| Warm-cache speedup | **~32x at p50** |
| Benchmark corpus | **20,001 products / 20,001 embeddings** |

The benchmark uses 25 queries and 365 pooled relevance judgments, with no LLM calls during evaluation. See [the full report](docs/BENCHMARKS.md) for methodology and per-mode results.

## Architecture at a glance

```mermaid
flowchart LR
    Client["Storefront client"] --> Java["catalog-java (public API, cache, resilience)"]
    Java <--> Redis["Redis (query cache)"]
    Java <--> DB["PostgreSQL 17 (catalog, full-text, pgvector)"]
    Java --> Queue["SQS (async catalog events)"]
    Java -->|HTTP| Python["ai-search-python (hybrid search, RAG)"]
    Python <--> DB
    Queue --> Worker["Embedding worker"]
    Worker --> DB
    Python --> LLM["Gemini or OpenAI-compatible LLM"]
    Java --> Jaeger["Jaeger (OTLP)"]
    Python --> Jaeger
```

Java owns catalog writes and public contracts, Redis caching, circuit breakers, and PostgreSQL lexical fallback. Python owns embeddings, hybrid retrieval, reranking, and grounded RAG. PostgreSQL is the shared source of truth. [System architecture →](docs/ARCHITECTURE.md)

## Core engineering capabilities

- **Hybrid retrieval:** PostgreSQL full-text ranking and `pgvector` cosine search, fused with RRF and reranked with a rank-blended Cross-Encoder.
- **Variant-safe commerce search:** Parent product results are filtered and hydrated through matching size/color/stock/price variant rows.
- **Async indexing:** Parent upserts publish SQS events after commit; the Python worker idempotently embeds changed parent content.
- **Grounded shopping answers:** Provider failover, strict structured outputs, SKU citation validation, and database-backed citation fields.
- **Graceful degradation:** Separate search and ask circuit breakers; search falls back to a two-stage PostgreSQL lexical query.
- **Traceable requests:** OpenTelemetry traces from the Java gateway into Python pipeline spans, exportable to Jaeger.

## Quickstart

Create a root `.env` file. Gemini is used for grounded answers; OpenAI-compatible failover is optional.

```dotenv
GEMINI_API_KEY=your-gemini-api-key

# Optional second Gemini key and OpenAI-compatible provider
GEMINI_API_KEYS=
OPENAI_COMPAT_NAME=openai-compat
OPENAI_COMPAT_BASE_URL=
OPENAI_COMPAT_API_KEY=
OPENAI_COMPAT_MODEL=
LLM_FALLBACK_ORDER=gemini,openai_compat
```

Start the local stack with one command:

```sh
docker compose up -d --build
```

| Service | Local address |
| --- | --- |
| Catalog API | `http://localhost:8080` |
| Python health check | `http://localhost:8000/health` |
| PostgreSQL | `localhost:5433` |
| Redis | `localhost:6379` |
| LocalStack SQS | `localhost:4566` |
| Jaeger UI | `http://localhost:16686` |
| OTLP gRPC / HTTP | `localhost:4317` / `localhost:4318` |

The first startup downloads the configured BGE embedding and Cross-Encoder models.

<details>
<summary><strong>Sample API requests</strong></summary>

### Upsert a parent product with variants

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

### Search with size and color filters

```sh
curl -G http://localhost:8080/api/v1/search \
  --data-urlencode "q=comfortable black cotton t-shirt" \
  --data-urlencode "size=M" \
  --data-urlencode "color=Black" \
  --data-urlencode "limit=10"
```

### Ask the grounded shopping assistant

```sh
curl -X POST http://localhost:8080/api/v1/ask \
  -H "Content-Type: application/json" \
  -d '{"question":"Which black medium t-shirts are in stock?","topK":5,"size":"M","color":"Black","inStock":true}'
```

</details>
