[<- README](../README.md) | [Architecture](ARCHITECTURE.md) | [Prev: RAG & Resilience](RAG_AND_RESILIENCE.md) | [Next: ADRs](ADRS.md)

# Observability & Testing

## Distributed tracing

Spring Boot 4 uses `spring-boot-starter-opentelemetry` and exports OTLP traces to the configured HTTP endpoint. W3C `traceparent` context follows Java's HTTP request into FastAPI, where `app/telemetry.py` instruments the application and exports spans through the OTLP HTTP exporter. Docker Compose runs Jaeger v2 with its UI at `http://localhost:16686` and OTLP HTTP at port `4318`.

The custom Python pipeline spans are:

```text
search.embed
search.lexical
search.vector
search.rrf
search.rerank
search.hydrate_variants
rag.llm_generate
```

The SQS embedding-worker event does not carry explicit trace context, so queue processing is not documented as a continuation of the originating write trace.

## Metrics

The Java ask path records Micrometer counter `rag.llm.success.total` tagged by provider and model, and `rag.llm.fallback.total` tagged by fallback reason. Actuator exposes health, info, metrics, and circuit-breaker status.

## Offline retrieval evaluation

The benchmark uses `eval/queries.json`, `eval/qrels.json`, and writes `eval/benchmark_results.json`. Qrels pool top-10 results from lexical, vector, and hybrid-rerank retrieval and are graded 0/1/2; the checked-in set contains 365 TREC-style `(query, SKU)` judgments over 25 curated queries. Replaying the benchmark makes no LLM API calls.

NDCG uses exponential gain and is averaged over queries with nonzero ideal gain:

$$
\operatorname{DCG@10}(q) =
\sum_{i=1}^{10}\frac{2^{rel_i}-1}{\log_2(i+1)},
\qquad
\operatorname{NDCG@10}(q) =
\frac{\operatorname{DCG@10}(q)}{\operatorname{IDCG@10}(q)}
$$

For this report, NDCG excludes `q08` and `q14` (23 scorable queries). MRR@10 and Recall@10 count highly relevant results (`grade >= 2`) over 22 scorable queries, excluding `q04`, `q08`, and `q14`. See [Benchmarks](BENCHMARKS.md) for scores, query slices, and latency results.

## GitHub Actions CI

The workflow has three independent jobs:

| Job | Validation |
| --- | --- |
| `catalog-java-test` | Java 25 and Maven unit tests (11 tests) |
| `ai-search-python-test` | Python 3.12, lightweight dependencies, and unit tests without loading ML runtimes (13 tests) |
| `terraform-validate` | Recursive format check, backend-free init, and Terraform validation |

The CI workflow is `.github/workflows/ci.yml`; the project badge and root [README](../README.md) show the test totals.
