# Architecture Specification: Commerce Hybrid Search & Grounded AI Platform

**Document Status:** Proposed / Baseline v1.0

**Service Domain:** Commerce Discovery & Catalog Intelligence

**Primary Runtime:** Java 25 (Spring Boot 4.2), Python 3.12 (FastAPI), PostgreSQL 17 (`pgvector`), AWS

## 1. Executive Summary

This document defines the system architecture for the **Commerce Hybrid Search & Grounded AI Platform** (`commerce-hybrid-search-ai`). The platform provides low-latency, high-precision product discovery and grounded conversational Q&A over enterprise e-commerce catalogs.

Traditional lexical search struggles with natural-language intent and attribute-heavy queries, while pure vector search degrades on exact SKU lookups, model numbers, and strict brand filters. This architecture combines PostgreSQL full-text search (lexical) with `pgvector` HNSW semantic retrieval, merges candidate sets via Reciprocal Rank Fusion (RRF), applies a cross-encoder reranker, and exposes a strictly grounded RAG assistant backed by Amazon Bedrock. The system is designed for high availability, deterministic graceful degradation, and predictable unit economics.

## 2. System Objectives & Service Level Objectives (SLOs)

| Dimension | Target / SLO | Engineering Rationale | 
| ----- | ----- | ----- | 
| **Catalog Capacity** | 50,000+ active SKUs (horizontally extensible) | Supports multi-brand retail catalogs with faceted filtering (`category`, `brand`, `price`, `in_stock`). | 
| **Hybrid Search Latency** | `p95 < 250 ms` (retrieval + rerank) | Decouples core discovery SLA from generative LLM latency. | 
| **Grounded Q&A Latency** | `p95 < 1,800 ms` (end-to-end RAG) | Balances multi-SKU context synthesis with responsive storefront UX. | 
| **Availability & Degradation** | `99.9%` search availability; automatic lexical fallback if AI tier exceeds `800 ms` | Ensures storefront search never fails due to downstream AI latency or model provider throttling. | 
| **AI Quality & Grounding** | `100%` citation verification against retrieved context; automated `Recall@5` & `MRR@10` gates | Prevents SKU hallucination and enforces measurable retrieval quality in CI/CD. | 
| **Infrastructure Portability** | Hexagonal ports/adapters for messaging and LLM providers; modular Terraform | Avoids vendor lock-in at the application layer while maintaining IaC reproducibility. | 

## 3. High-Level System Architecture

```
flowchart LR
    Client([Storefront / API Client]) --> ALB[AWS Application Load Balancer]
    ALB --> JavaAPI[Catalog & Search Gateway<br/>Java 25 / Spring Boot 4.2]

    subgraph Core Tier
        JavaAPI <--> Redis[(Redis Cache<br/>Query Cache-Aside)]
        JavaAPI <--> PG[(Amazon RDS PostgreSQL 17<br/>FTS + pgvector HNSW)]
        JavaAPI -- ProductUpserted --> SQS[Amazon SQS<br/>+ Dead-Letter Queue]
    end

    subgraph AI & Retrieval Tier
        JavaAPI -- "HTTP (Resilience4j<br/>Circuit Breaker + 800ms Timeout)" --> PyAPI[AI Search & RAG Service<br/>Python 3.12 / FastAPI]
        PyAPI <--> PG
        PyAPI -- Grounded Synthesis --> Bedrock[Amazon Bedrock<br/>Amazon Nova Lite]
        SQS --> PyWorker[Embedding Indexing Worker<br/>Python / bge-small-en-v1.5]
        PyWorker --> PG
    end

```

## 4. Core Data Flows

### 4.1 Asynchronous Catalog Write & Indexing Path

1. Upstream catalog systems publish product creates/updates via `POST /api/v1/products` (single or batch) to the **Catalog & Search Gateway**.

2. The Java service validates schemas, upserts records into **PostgreSQL** (which synchronously maintains the `search_tsv` weighted full-text vector via a generated column), invalidates affected **Redis** cache keys, and emits a `ProductUpserted` event to **Amazon SQS**.

3. The **Python Embedding Worker** consumes SQS messages in batches (10–32 records), generates 384-dimensional dense embeddings (`BAAI/bge-small-en-v1.5`) from `title + brand + category + attributes`, and updates `products.embedding`.

4. Messages failing 3 processing attempts are routed to the **SQS Dead-Letter Queue (DLQ)** for inspection and replay.

### 4.2 Hybrid Semantic Search Read Path (`POST /api/v1/search`)

1. The **Catalog & Search Gateway** normalizes the query and facet filters, then checks **Redis** (cache-aside, 5-minute TTL).

2. On a cache miss, the Gateway invokes the **AI Search Service** (`POST /internal/search`) protected by a **Resilience4j Circuit Breaker**, **Bulkhead**, and **800 ms TimeLimiter**.

3. The AI Search Service executes two concurrent queries against PostgreSQL using identical `WHERE` predicates:

   * **Lexical Retrieval (Top 50):** Weighted `ts_rank_cd` over `search_tsv` (prioritizing exact SKU, title, and brand matches).

   * **Semantic Retrieval (Top 50):** `pgvector` HNSW cosine distance (`embedding <=> query_vec`) with `SET LOCAL hnsw.iterative_scan = relaxed_order;` to prevent under-filled result sets under selective facet filters.

4. **Fusion & Reranking:** Candidate lists are merged via **Reciprocal Rank Fusion (RRF)**:
   

   $$
   \text{RRF}(d) = \frac{1}{k + \text{rank}_{\text{lex}}(d)} + \frac{1}{k + \text{rank}_{\text{vec}}(d)}, \quad k = 60
   $$

   
   The top 20 fused candidates are rescored using a local Cross-Encoder (`cross-encoder/ms-marco-MiniLM-L-6-v2`), returning the top $K$ SKUs with component score breakdowns.

5. **Graceful Degradation:** If the AI Search Service times out, errors, or trips the circuit breaker, the Java Gateway immediately executes a direct PostgreSQL lexical query and returns results with HTTP header `X-Search-Mode: fallback-lexical`.

### 4.3 Grounded Shopping Assistant Read Path (`POST /api/v1/assistant/ask`)

1. The Gateway forwards the user's question and active storefront filters to `/internal/rag/ask`.

2. The AI Service executes the Hybrid + Rerank pipeline (Section 4.2) to retrieve the top 5 matching SKUs with pricing, stock status, ratings, and structured attributes.

3. The service invokes **Amazon Bedrock (`amazon.nova-lite-v1:0`)** with strict JSON schema enforcement, instructing the model to answer exclusively from the retrieved SKU context and refuse if no retrieved product satisfies the user's constraints.

4. **Deterministic Citation Guardrail:** Before returning the response, the service validates that every cited `sku` exists in the retrieved top-5 set and logs token usage alongside computed USD inference cost.

## 5. Technology Stack

| Layer | Technology | Selection Rationale | 
| ----- | ----- | ----- | 
| **Core API Gateway** | Java 25 LTS, Spring Boot 4.2, Spring Data JPA, Flyway, Resilience4j | High-throughput JVM runtime with mature resilience patterns, strict typing, and schema migration control. | 
| **AI & Retrieval Service** | Python 3.12, FastAPI, Pydantic v2, `psycopg` (async) | Native ecosystem for ML inference, async I/O, and strict request/response schema validation. | 
| **Embeddings & Reranker** | `BAAI/bge-small-en-v1.5` (384-dim) & `cross-encoder/ms-marco-MiniLM-L-6-v2` | Local in-process inference eliminates external embedding API latency, rate limits, and per-token indexing costs. | 
| **Primary & Vector Store** | Amazon RDS PostgreSQL 17 + `pgvector` 0.8+ | Consolidates transactional catalog data, faceted SQL filtering, FTS, and HNSW vector search with ACID consistency. | 
| **Caching** | Redis (Managed / Serverless) | Sub-millisecond cache-aside layer for high-frequency storefront queries. | 
| **Messaging** | Amazon SQS (Standard + DLQ) | Decouples catalog ingestion spikes from CPU-bound embedding generation. | 
| **LLM Inference** | Amazon Bedrock (`amazon.nova-lite-v1:0`) | Low-latency, cost-efficient foundation model with native IAM authentication and structured output support. | 
| **Observability & IaC** | OpenTelemetry, Terraform, Docker, GitHub Actions, k6 | End-to-end distributed tracing, reproducible infrastructure, automated CI/CD, and repeatable load testing. | 

## 6. Database Schema (`PostgreSQL + pgvector`)

Managed via Flyway (`services/catalog-java/src/main/resources/db/migration/V1__init_catalog.sql`):

```
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE TABLE products (
    id              BIGSERIAL PRIMARY KEY,
    sku             VARCHAR(64) NOT NULL UNIQUE,
    title           VARCHAR(300) NOT NULL,
    brand           VARCHAR(120) NOT NULL,
    category        VARCHAR(120) NOT NULL,
    description     TEXT NOT NULL,
    attributes      JSONB NOT NULL DEFAULT '{}'::jsonb,
    price_cents     INTEGER NOT NULL CHECK (price_cents >= 0),
    currency        CHAR(3) NOT NULL DEFAULT 'USD',
    in_stock        BOOLEAN NOT NULL DEFAULT TRUE,
    rating          NUMERIC(3,2) DEFAULT 0.00,
    review_count    INTEGER DEFAULT 0,

    -- Synchronously maintained weighted full-text search vector
    search_tsv      TSVECTOR GENERATED ALWAYS AS (
        setweight(to_tsvector('english', coalesce(sku, '')), 'A') ||
        setweight(to_tsvector('english', coalesce(title, '')), 'A') ||
        setweight(to_tsvector('english', coalesce(brand, '')), 'B') ||
        setweight(to_tsvector('english', coalesce(category, '')), 'B') ||
        setweight(to_tsvector('english', coalesce(description, '')), 'C')
    ) STORED,

    -- 384-dim dense vector (BAAI/bge-small-en-v1.5)
    embedding       vector(384),
    embedding_model VARCHAR(80),
    indexed_at      TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_products_search_tsv ON products USING GIN (search_tsv);
CREATE INDEX idx_products_filters    ON products (category, brand, in_stock, price_cents);
CREATE INDEX idx_products_embedding_hnsw
    ON products USING hnsw (embedding vector_cosine_ops)
    WITH (m = 16, ef_construction = 64);

```

## 7. API Contracts

### 7.1 `POST /api/v1/search`

Executes hybrid semantic search with optional faceted filtering and automatic lexical fallback.

**Request:**

```
{
  "query": "polarized aviator sunglasses for bright driving under 150",
  "filters": {
    "category": "Eyewear",
    "inStock": true,
    "maxPriceCents": 15000
  },
  "topK": 10,
  "mode": "HYBRID"
}

```

**Response (`200 OK`):**

```
{
  "searchModeUsed": "HYBRID_RERANKED",
  "latencyMs": 184,
  "results": [
    {
      "sku": "RB-3025-POL-58",
      "title": "Classic Aviator Polarized Driving Sunglasses",
      "brand": "Ray-Ban",
      "priceCents": 14500,
      "inStock": true,
      "scores": {
        "lexical": 0.42,
        "semantic": 0.89,
        "rrf": 0.032,
        "rerank": 0.94
      }
    }
  ]
}

```

### 7.2 `POST /api/v1/assistant/ask`

Provides a grounded, citation-verified product recommendation answer.

**Request:**

```
{
  "question": "Which polarized sunglasses under $150 are best for long highway drives and currently in stock?",
  "filters": {
    "inStock": true,
    "maxPriceCents": 15000
  }
}

```

**Response (`200 OK`):**

```
{
  "answer": "Two in-stock options fit your $150 limit for highway glare reduction...",
  "citations": [
    {
      "sku": "RB-3025-POL-58",
      "reason": "Polarized G-15 lens, $145.00, currently in stock"
    }
  ],
  "groundedCheckPassed": true,
  "telemetry": {
    "model": "amazon.nova-lite-v1:0",
    "inputTokens": 620,
    "outputTokens": 145,
    "estimatedCostUsd": 0.000072,
    "latencyMs": 940
  }
}

```

## 8. AWS Cloud Infrastructure & Security Topology

All cloud resources are provisioned declaratively via modular Terraform under `infra/aws/`.

* **Networking:** Dedicated VPC (`10.0.0.0/16`) across 2 Availability Zones with Public Subnets for ingress/compute and Isolated Subnets for RDS PostgreSQL. Security Groups enforce strict least-privilege ingress (RDS accepts traffic exclusively from ECS task security groups on port `5432`).

* **Compute:** **AWS ECS Fargate** running `catalog-java` and `ai-search-python` as independently scalable services behind an Application Load Balancer (ALB).

* **IAM & Secrets:** Separate **ECS Task Execution Role** (ECR image pulls, CloudWatch logs) and **ECS Task Role** (least-privilege `sqs:SendMessage`/`ReceiveMessage` scoped to the catalog queue, and `bedrock:InvokeModel` scoped strictly to `amazon.nova-lite-v1:0`). Zero static credentials are stored in containers or repositories; GitHub Actions authenticates via AWS OIDC.

* **Container Registry:** Private **Amazon ECR** repositories with lifecycle policies retaining the latest 3 tagged images.

* **FinOps Controls:** Avoids high-fixed-cost managed vector clusters (e.g., OpenSearch Serverless) and unnecessary NAT Gateways by utilizing `pgvector` on RDS and VPC security-group isolation.

## 9. Resilience, Observability & Quality Gates

### 9.1 Resilience Patterns

* **Circuit Breaker & Timeout:** Java-to-Python calls enforce an `800 ms` timeout and trip open on `> 50%` failure rate over a sliding window of 20 requests, routing traffic to PostgreSQL lexical fallback.

* **Idempotent Indexing:** The Python SQS worker performs idempotent vector updates keyed by `sku` and `updated_at`, safely handling at-least-once SQS delivery.

### 9.2 Observability

* **Distributed Tracing:** OpenTelemetry instrumentation propagates `traceparent` headers from the Java Gateway through HTTP calls and SQS message attributes into the Python AI Service and Worker.

* **Key Operational Metrics:** Search `p50/p95/p99` latency by mode (`HYBRID_RERANKED` vs. `FALLBACK_LEXICAL`), Redis hit ratio, SQS queue depth / DLQ count, and LLM cost per 1,000 queries.

### 9.3 Automated Evaluation & Load Testing

* **Retrieval & RAG Eval Suite (`eval/`):** Runs against a curated golden query set covering exact SKU/brand lookups, semantic intent queries, and unanswerable/out-of-stock edge cases. Tracks `Recall@5`, `MRR@10`, and citation faithfulness.

* **Performance Verification (`loadtest/`):** `k6` scripts validate steady-state throughput, `p95` latency targets, and zero-5xx chaos fallback behavior when the AI tier is terminated mid-load.

## 10. Repository Structure

```
commerce-hybrid-search-ai/
├── docker-compose.yml              # Local PostgreSQL (pgvector), Redis, LocalStack (SQS), Jaeger
├── services/
│   ├── catalog-java/               # Java 25 + Spring Boot 4.2 + Flyway + Resilience4j
│   │   ├── Dockerfile
│   │   └── src/main/java/com/commerce/search/
│   │       ├── catalog/            # CRUD, batch ingestion, EventPublisher port
│   │       ├── search/             # Search gateway, Redis cache, lexical fallback
│   │       └── infra/aws/          # SQS adapter
│   └── ai-search-python/           # FastAPI + pgvector + RRF + Reranker + Bedrock
│       ├── Dockerfile
│       └── app/
│           ├── retrieval/          # Lexical, vector (iterative scan), RRF, Cross-Encoder
│           ├── rag/                # Bedrock Nova client + citation verifier
│           └── worker/             # SQS batch embedding consumer
├── eval/                           # Golden dataset & Recall@5 / MRR / faithfulness harness
├── loadtest/                       # k6 steady-state & chaos-fallback load scripts
├── infra/
│   └── aws/                        # Modular Terraform (vpc, rds, sqs, ecr, ecs, iam)
├── docs/
│   ├── ARCHITECTURE.md             # This specification
│   └── adr/                        # Architecture Decision Records
└── .github/workflows/ci-cd.yml     # Build, test, OIDC push to ECR, ECS deployment

```

## 11. Key Architecture Decision Records (ADRs)

* **ADR-001 — `pgvector` over Dedicated Vector Database:** Consolidating relational catalog metadata, faceted SQL filters, FTS, and HNSW vectors in PostgreSQL eliminates dual-write consistency bugs and reduces infrastructure overhead at `< 1M` SKUs.

* **ADR-002 — Reciprocal Rank Fusion (RRF) + Cross-Encoder Reranking:** RRF removes the need for brittle score normalization between unbounded BM25/TSVector scores and cosine similarity, while reranking only the top 20 candidates preserves sub-250 ms `p95` latency.

* **ADR-003 — Local Embeddings vs. Hosted Embedding APIs:** Running `bge-small-en-v1.5` in-process avoids external network hops on the hot search path and eliminates per-token costs during full catalog re-indexing.