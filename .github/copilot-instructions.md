# Repository Engineering Rules

Always follow `docs/ARCHITECTURE.md` as the source of truth.

## Stack Constraints
- Java Service (`services/catalog-java`): Java 25 LTS, Spring Boot 4.2, Spring Data JPA, Flyway, Resilience4j, AWS SDK v2 (SQS).
- Python Service (`services/ai-search-python`): Python 3.12, `uv`, FastAPI, Pydantic v2, async `psycopg`, `sentence-transformers` (`BAAI/bge-small-en-v1.5`), Cross-Encoder reranker.
- Database: PostgreSQL 17 with `pgvector` (384-dim HNSW index + `hnsw.iterative_scan = relaxed_order`).
- Infrastructure (`infra/aws`): Modular Terraform targeting `ap-south-1`. ZERO NAT Gateways, ZERO OpenSearch clusters, ZERO hardcoded credentials.

## Engineering Standards
- Keep cloud/LLM adapters behind interfaces (`EventPublisher`, `LlmClient`) for portability (AWS Bedrock Nova Lite + pluggable Gemini/OpenAI fallback).
- All search calls from Java to Python MUST be wrapped in Resilience4j CircuitBreaker + 800ms TimeLimiter with automatic fallback to PostgreSQL lexical search.
- Never downgrade Java/Spring versions or add unapproved paid cloud services without asking.