[<- Back to README](../README.md)

# System Architecture

This is the high-level map of the running system. Detailed schema, ranking, RAG, observability, and decision records live in the [deep-dive specifications](#deep-dive-specifications).

## Service boundaries

| Boundary | Responsibility | Why |
| --- | --- | --- |
| `catalog-java` | Public catalog/search/ask API, transactional writes, Redis cache, SQS publishing, circuit breakers, and lexical fallback | Owns client-facing contracts and keeps catalog operations available when the AI service is slow or unavailable. |
| `ai-search-python` | Embeddings, lexical/vector retrieval, ranking, variant hydration, grounded answers, and the embedding worker | Keeps ML and generation dependencies with the separately scalable retrieval service. |
| PostgreSQL | Canonical products and variants, full-text search data, and parent embeddings | Provides one source of truth for filters, retrieval, and authoritative answer citations. |
| Redis and SQS | Search-response cache and asynchronous catalog-event transport | Reduces repeat search work and decouples indexing from catalog transactions. |

## High-level system

```mermaid
flowchart LR
    Client["Storefront client"] --> Java["catalog-java (Spring Boot 4)"]
    Java <--> Redis["Redis (search cache)"]
    Java <--> DB["PostgreSQL 17 (catalog and pgvector)"]
    Java --> SQS["SQS (catalog events)"]
    Java -->|"HTTP search and ask"| Python["ai-search-python (FastAPI)"]
    Python <--> DB
    SQS --> Worker["Python embedding worker"]
    Worker --> DB
    Python --> LLM["Gemini or OpenAI-compatible LLM"]
    Java --> Jaeger["Jaeger (OTLP traces)"]
    Python --> Jaeger
```

## End-to-end request lifecycles

**Write:** `POST /api/v1/products` saves a parent and supplied variants in one Java transaction. After commit, Java publishes a parent-level SQS event. The Python worker reads current product data, creates or updates its embedding idempotently, and deletes the message only after successful processing; failed messages can reach the dead-letter queue.

**Search:** `GET /api/v1/search` normalizes the request and checks Redis. On a miss, Java calls Python's internal search endpoint behind the `aiSearch` circuit breaker. Python retrieves and ranks parent products, then hydrates matching variants. If the call fails, Java performs PostgreSQL lexical search and returns the same parent-oriented response shape.

**Ask:** `POST /api/v1/ask` calls Python's internal ask endpoint behind the separate `aiAsk` circuit breaker. Python retrieves products, sends bounded product context to an LLM, validates returned SKU citations against retrieved parent SKUs, and rebuilds citations from catalog records. If ask fails, Java returns matching products from search instead of an AI-generated answer.

## Local Compose to AWS managed services

| Local Compose | AWS deployment |
| --- | --- |
| `catalog-java` | ECS Fargate behind an internet-facing Application Load Balancer |
| `ai-search-python` | Private ECS Fargate service, discovered through Cloud Map |
| PostgreSQL with `pgvector` | Encrypted Amazon RDS for PostgreSQL 17 |
| Redis 7 | Encrypted-at-rest ElastiCache Redis 7.1 |
| LocalStack `catalog-events` | Amazon SQS `product-events` and a dead-letter queue |
| Local images | Private ECR repositories |
| Local credentials and logs | Secrets Manager, task IAM roles, and CloudWatch Logs |
| Jaeger | Not provisioned by Terraform; configure an OTLP collector separately in AWS |

## AWS VPC

Terraform creates a two-AZ VPC with public ALB/NAT subnets and private ECS/data subnets. Tasks have no public IPs, RDS is private, and one NAT Gateway provides private-task egress. Security groups limit service-to-service paths.

```mermaid
flowchart TB
    Internet["Internet client"] --> ALB["Public ALB (TCP 80)"]
    subgraph VPC["VPC (two Availability Zones)"]
        subgraph Public["Public subnets"]
            ALB
            NAT["Single NAT Gateway"]
        end
        subgraph Private["Private subnets (no public task IPs)"]
            Catalog["Catalog ECS tasks (TCP 8080)"]
            AI["AI search ECS tasks (TCP 8000)"]
            DB["RDS PostgreSQL 17 (TCP 5432)"]
            Cache["ElastiCache Redis (TCP 6379)"]
        end
        Discover["Cloud Map private DNS"]
    end
    Queue["SQS product-events and DLQ"]
    ALB --> Catalog
    Catalog --> AI
    Catalog --> DB
    AI --> DB
    Catalog --> Cache
    AI --> Discover
    Catalog --> Queue
    Catalog --> NAT
    AI --> NAT
    NAT --> Internet
```

## Deep-Dive Specifications

| Specification | Focus |
| --- | --- |
| [Data Model & Indexing](DATA_MODEL_AND_INDEXING.md) | V1/V2 schema, parent embeddings, variants, and asynchronous indexing |
| [Search & Ranking](SEARCH_AND_RANKING.md) | Retrieval SQL, RRF, Cross-Encoder rank blending, and variant-safe filters |
| [RAG & Resilience](RAG_AND_RESILIENCE.md) | Grounded answer constraints, provider routing, caching, and fallbacks |
| [Observability & Testing](OBSERVABILITY_AND_TESTING.md) | Trace propagation, pipeline spans, metrics, evaluation, and CI |
| [Architectural Decision Records](ADRS.md) | Context, decisions, and trade-offs |
| [Benchmarks](BENCHMARKS.md) | Offline retrieval and gateway/cache measurements |
| [Terraform Deployment](../infra/terraform/README.md) | AWS provisioning, operations, and teardown |
