# Search Quality & Latency Benchmarks

*Generated: `2026-12-30T13:51:54.350877+00:00`*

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
| `lexical` | 0.5449 | 0.6515 | 0.4571 | 24.0% (6/25) | 6.4 ms | 16.0 ms | 2.9 ms | 9.6 ms |
| `vector` | 0.8436 | 0.9307 | 0.8043 | 0.0% (0/25) | 37.0 ms | 115.9 ms | 32.0 ms | 95.8 ms |
| `hybrid_rrf` | 0.8630 | 0.8952 | 0.8293 | 0.0% (0/25) | 27.9 ms | 73.6 ms | 22.2 ms | 34.6 ms |
| `hybrid_rerank` | 0.8684 | 0.8474 | 0.8476 | 0.0% (0/25) | 200.1 ms | 268.1 ms | 195.3 ms | 263.3 ms |

### Relative Lift of `hybrid_rerank`

| Baseline | NDCG@10 Lift | MRR@10 Lift | Recall@10 Lift |
|---|---:|---:|---:|
| vs. `lexical` | +59.4% | +30.1% | +85.4% |
| vs. `vector` | +2.9% | -8.9% | +5.4% |

## Query-Type Breakdown (`NDCG@10`)

| Query Type | Scorable | `lexical` | `vector` | `hybrid_rrf` | `hybrid_rerank` |
|---|---:|---:|---:|---:|---:|
| `semantic` | 6/6 | 0.3322 | 0.8111 | 0.8356 | 0.7792 |
| `keyword` | 5/6 | 0.8760 | 0.9247 | 0.9490 | 0.9655 |
| `spec_filtered` | 7/7 | 0.7762 | 0.8635 | 0.9179 | 0.9168 |
| `natural_language` | 5/6 | 0.1450 | 0.7739 | 0.7331 | 0.8107 |

## Average Server Stage Latency Breakdown (ms)

| Configuration | `embed_ms` | `lexical_ms` | `vector_ms` | `fusion_ms` | `rerank_ms` | Server Mean |
|---|---:|---:|---:|---:|---:|---:|
| `lexical` | 0.00 | 3.54 | 0.00 | 0.00 | 0.00 | 3.59 |
| `vector` | 17.42 | 0.00 | 22.20 | 0.00 | 0.00 | 39.73 |
| `hybrid_rrf` | 16.47 | 2.71 | 7.25 | 0.16 | 0.00 | 24.34 |
| `hybrid_rerank` | 18.68 | 2.55 | 7.54 | 0.18 | 175.60 | 202.51 |

## Java Gateway + Redis Cache Latency

Tested against `http://host.docker.internal:8080/api/v1/search` (`mode=hybrid`, `enableRerank=true`, `limit=10`).

| Pass | Mean | p50 | p95 | Cache Hit Rate | Degraded Count |
|---|---:|---:|---:|---:|---:|
| Pass 1 (cold / miss) | 230.8 ms | 219.3 ms | 308.4 ms | 0.0% (0/25) | 0 |
| Pass 2 (warm / hit) | 7.4 ms | 7.2 ms | 9.4 ms | 100.0% (25/25) | 0 |

## Reproduce

```powershell
docker run --rm --add-host=host.docker.internal:host-gateway -v "${PWD}:/work" -w /work ghcr.io/astral-sh/uv:python3.12-bookworm-slim uv run scripts/eval/run_benchmark.py
```
