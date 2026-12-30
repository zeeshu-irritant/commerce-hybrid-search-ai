# Search Quality & Latency Benchmarks

*Generated: `2026-12-30T14:46:45.804462+00:00`*

## Dataset & Methodology

- **Catalog:** 20,001 SKUs (20,001 embedded with `BAAI/bge-small-en-v1.5`)
- **Queries:** 25 curated shopper queries across `semantic`, `keyword`, `spec_filtered`, and `natural_language` categories
- **Relevance Judgments (`qrels`):** 365 pooled `(query, sku)` pairs graded on a `0 / 1 / 2` scale by `gemini-3.5-flash-lite` (pool depth `10` per mode across `lexical`, `vector`, and `hybrid_rerank`)
- **NDCG@10:** Exponential gain `(2^rel - 1) / log2(rank + 1)` normalized by `IDCG@10` over 23/25 scorable queries (excluded `IDCG@10 == 0`: `q08, q14`)
- **MRR@10 & Recall@10:** Computed for highly relevant hits (`grade >= 2`) over 22/25 scorable queries (excluded with no `grade >= 2`: `q04, q08, q14`)
- **Warm-up:** 2 unmeasured `hybrid` + rerank requests sent before timing; latency reported on both client wall-clock and server `timings_ms.total_ms`
- **Zero-LLM Benchmark:** This runner is 100% deterministic and makes zero LLM API calls.

## Overall Retrieval Quality & Latency

| Configuration | NDCG@10 | MRR@10 | Recall@10 | Zero-Result Rate | Client p50 | Client p95 | Server p50 | Server p95 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `lexical` | 0.5449 | 0.6515 | 0.4571 | 24.0% (6/25) | 8.6 ms | 49.2 ms | 3.5 ms | 8.3 ms |
| `vector` | 0.8436 | 0.9307 | 0.8043 | 0.0% (0/25) | 38.9 ms | 94.5 ms | 33.2 ms | 75.0 ms |
| `hybrid_rrf` | 0.8630 | 0.8952 | 0.8293 | 0.0% (0/25) | 29.2 ms | 87.3 ms | 24.4 ms | 38.5 ms |
| `hybrid_rerank` | 0.8785 | 0.9091 | 0.8489 | 0.0% (0/25) | 175.3 ms | 263.4 ms | 170.5 ms | 258.9 ms |

### Relative Lift of `hybrid_rerank`

| Baseline | NDCG@10 Lift | MRR@10 Lift | Recall@10 Lift |
|---|---:|---:|---:|
| vs. `lexical` | +61.2% | +39.5% | +85.7% |
| vs. `vector` | +4.1% | -2.3% | +5.5% |

## Query-Type Breakdown (`NDCG@10`)

| Query Type | Scorable | `lexical` | `vector` | `hybrid_rrf` | `hybrid_rerank` |
|---|---:|---:|---:|---:|---:|
| `semantic` | 6/6 | 0.3322 | 0.8111 | 0.8356 | 0.8276 |
| `keyword` | 5/6 | 0.8760 | 0.9247 | 0.9490 | 0.9668 |
| `spec_filtered` | 7/7 | 0.7762 | 0.8635 | 0.9179 | 0.9338 |
| `natural_language` | 5/6 | 0.1450 | 0.7739 | 0.7331 | 0.7738 |

## Average Server Stage Latency Breakdown (ms)

| Configuration | `embed_ms` | `lexical_ms` | `vector_ms` | `fusion_ms` | `rerank_ms` | Server Mean |
|---|---:|---:|---:|---:|---:|---:|
| `lexical` | 0.00 | 4.01 | 0.00 | 0.00 | 0.00 | 4.08 |
| `vector` | 21.87 | 0.00 | 18.55 | 0.00 | 0.00 | 40.54 |
| `hybrid_rrf` | 19.07 | 3.01 | 8.21 | 0.18 | 0.00 | 28.03 |
| `hybrid_rerank` | 15.33 | 2.59 | 7.41 | 0.16 | 158.20 | 181.62 |

## Java Gateway + Redis Cache Latency

Tested against `http://host.docker.internal:8080/api/v1/search` (`mode=hybrid`, `enableRerank=true`, `limit=10`).

| Pass | Mean | p50 | p95 | Cache Hit Rate | Degraded Count |
|---|---:|---:|---:|---:|---:|
| Pass 1 (cold / miss) | 198.5 ms | 187.7 ms | 268.2 ms | 0.0% (0/25) | 0 |
| Pass 2 (warm / hit) | 6.2 ms | 5.9 ms | 7.2 ms | 100.0% (25/25) | 0 |

## Reproduce

```powershell
docker run --rm --add-host=host.docker.internal:host-gateway -v "${PWD}:/work" -w /work ghcr.io/astral-sh/uv:python3.12-bookworm-slim uv run scripts/eval/run_benchmark.py
```
