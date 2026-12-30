# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "httpx",
# ]
# ///
"""Offline deterministic search quality and latency benchmark runner."""

import argparse
import json
import math
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import httpx

DEFAULT_QRELS_PATH = "eval/qrels.json"
DEFAULT_SEARCH_URL = "http://host.docker.internal:8000/internal/search"
DEFAULT_GATEWAY_URL = "http://host.docker.internal:8080/api/v1/search"
DEFAULT_JSON_OUT = "eval/benchmark_results.json"
DEFAULT_MD_OUT = "docs/BENCHMARKS.md"

CONFIGS: tuple[tuple[str, str, bool], ...] = (
    ("lexical", "lexical", False),
    ("vector", "vector", False),
    ("hybrid_rrf", "hybrid", False),
    ("hybrid_rerank", "hybrid", True),
)

ALLOWED_SEARCH_FILTERS = (
    "category",
    "brand",
    "in_stock",
    "min_price_cents",
    "max_price_cents",
)

GATEWAY_FILTER_MAP = {
    "category": "category",
    "brand": "brand",
    "in_stock": "inStock",
    "min_price_cents": "minPriceCents",
    "max_price_cents": "maxPriceCents",
}

STAGE_KEYS = ("embed_ms", "lexical_ms", "vector_ms", "fusion_ms", "rerank_ms")
QUERY_TYPE_ORDER = ("semantic", "keyword", "spec_filtered", "natural_language")


def _percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    pos = (len(ordered) - 1) * (p / 100.0)
    lo = math.floor(pos)
    hi = math.ceil(pos)
    if lo == hi:
        return ordered[lo]
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (pos - lo)


def _mean(values: list[float]) -> float:
    return statistics.fmean(values) if values else 0.0


def _dcg(rels: list[int]) -> float:
    total = 0.0
    for rank, rel in enumerate(rels, start=1):
        if rel > 0:
            total += (2**rel - 1) / math.log2(rank + 1)
    return total


def _ndcg_at_k(ranked_skus: list[str], grades: dict[str, int], k: int) -> float | None:
    ideal = sorted((g for g in grades.values() if g > 0), reverse=True)[:k]
    idcg = _dcg(ideal)
    if idcg == 0.0:
        return None
    actual = [int(grades.get(sku, 0)) for sku in ranked_skus[:k]]
    return _dcg(actual) / idcg


def _mrr_at_k(ranked_skus: list[str], grades: dict[str, int], k: int) -> float | None:
    has_high = any(int(g) >= 2 for g in grades.values())
    if not has_high:
        return None
    for rank, sku in enumerate(ranked_skus[:k], start=1):
        if int(grades.get(sku, 0)) >= 2:
            return 1.0 / rank
    return 0.0


def _recall_at_k(ranked_skus: list[str], grades: dict[str, int], k: int) -> float | None:
    total_high = sum(1 for g in grades.values() if int(g) >= 2)
    if total_high == 0:
        return None
    seen: set[str] = set()
    hits = 0
    for sku in ranked_skus[:k]:
        if sku in seen:
            continue
        seen.add(sku)
        if int(grades.get(sku, 0)) >= 2:
            hits += 1
    return hits / total_high


def _pct_lift(new_value: float, baseline: float) -> float | None:
    if baseline == 0.0:
        return None
    return ((new_value - baseline) / baseline) * 100.0


def _fetch_catalog_stats(client: httpx.Client, search_url: str) -> dict[str, int] | None:
    parts = urlsplit(search_url)
    health_url = urlunsplit((parts.scheme, parts.netloc, "/health", "", ""))
    try:
        resp = client.get(health_url, timeout=5.0)
        resp.raise_for_status()
        data = resp.json()
        return {
            "products_count": int(data["products_count"]),
            "embeddings_count": int(data["embeddings_count"]),
        }
    except Exception:
        return None


def _warmup(client: httpx.Client, search_url: str, entries: list[tuple[str, dict[str, Any]]], k: int) -> None:
    if not entries:
        return
    print("Running 2 warm-up requests (hybrid + rerank)...")
    for idx in range(2):
        _qid, item = entries[idx % len(entries)]
        payload: dict[str, Any] = {
            "query": item["query"],
            "limit": k,
            "mode": "hybrid",
            "enable_rerank": True,
        }
        filters = item.get("filters") or {}
        for key in ALLOWED_SEARCH_FILTERS:
            if key in filters and filters[key] is not None:
                payload[key] = filters[key]
        resp = client.post(search_url, json=payload)
        resp.raise_for_status()


def _benchmark_config(
    client: httpx.Client,
    search_url: str,
    entries: list[tuple[str, dict[str, Any]]],
    config_name: str,
    mode: str,
    enable_rerank: bool,
    k: int,
) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    ndcg_scores: list[float] = []
    mrr_scores: list[float] = []
    recall_scores: list[float] = []
    excluded_no_relevant_ids: list[str] = []
    excluded_no_high_ids: list[str] = []
    zero_results = 0

    client_latencies: list[float] = []
    server_totals: list[float] = []
    stage_samples: dict[str, list[float]] = {key: [] for key in STAGE_KEYS}
    per_query: dict[str, dict[str, Any]] = {}

    for qid, item in entries:
        query = str(item["query"])
        query_type = str(item.get("query_type", "unknown"))
        filters = item.get("filters") or {}
        grades: dict[str, int] = item.get("grades") or {}

        payload: dict[str, Any] = {
            "query": query,
            "limit": k,
            "mode": mode,
            "enable_rerank": enable_rerank,
        }
        for key in ALLOWED_SEARCH_FILTERS:
            if key in filters and filters[key] is not None:
                payload[key] = filters[key]

        t0 = time.perf_counter()
        resp = client.post(search_url, json=payload)
        client_ms = (time.perf_counter() - t0) * 1000.0
        resp.raise_for_status()
        body = resp.json()

        results = body.get("results") or []
        ranked_skus = [str(r["sku"]) for r in results if r.get("sku")]
        timings = body.get("timings_ms") or {}
        server_total_ms = float(timings.get("total_ms", 0.0))

        client_latencies.append(client_ms)
        server_totals.append(server_total_ms)
        for key in STAGE_KEYS:
            stage_samples[key].append(float(timings.get(key, 0.0)))

        if len(ranked_skus) == 0:
            zero_results += 1

        ndcg = _ndcg_at_k(ranked_skus, grades, k)
        mrr = _mrr_at_k(ranked_skus, grades, k)
        recall = _recall_at_k(ranked_skus, grades, k)

        if ndcg is None:
            excluded_no_relevant_ids.append(qid)
        else:
            ndcg_scores.append(ndcg)

        if mrr is None:
            excluded_no_high_ids.append(qid)
        else:
            mrr_scores.append(mrr)

        if recall is not None:
            recall_scores.append(recall)

        per_query[qid] = {
            "query": query,
            "query_type": query_type,
            "result_count": len(ranked_skus),
            "ndcg_at_k": round(ndcg, 4) if ndcg is not None else None,
            "mrr_at_k": round(mrr, 4) if mrr is not None else None,
            "recall_at_k": round(recall, 4) if recall is not None else None,
            "client_latency_ms": round(client_ms, 2),
            "server_total_ms": round(server_total_ms, 2),
            "top_skus": ranked_skus[:k],
        }

    total_queries = len(entries)
    summary = {
        "name": config_name,
        "mode": mode,
        "enable_rerank": enable_rerank,
        "k": k,
        "query_count": total_queries,
        "ndcg_at_k": round(_mean(ndcg_scores), 4),
        "ndcg_scorable_count": len(ndcg_scores),
        "excluded_no_relevant_ids": excluded_no_relevant_ids,
        "mrr_at_k": round(_mean(mrr_scores), 4),
        "mrr_scorable_count": len(mrr_scores),
        "recall_at_k": round(_mean(recall_scores), 4),
        "recall_scorable_count": len(recall_scores),
        "excluded_no_high_relevant_ids": excluded_no_high_ids,
        "zero_result_count": zero_results,
        "zero_result_rate": round(zero_results / total_queries, 4) if total_queries else 0.0,
        "client_latency_ms": {
            "mean": round(_mean(client_latencies), 2),
            "p50": round(_percentile(client_latencies, 50), 2),
            "p95": round(_percentile(client_latencies, 95), 2),
        },
        "server_total_ms": {
            "mean": round(_mean(server_totals), 2),
            "p50": round(_percentile(server_totals, 50), 2),
            "p95": round(_percentile(server_totals, 95), 2),
        },
        "stage_means_ms": {
            key: round(_mean(vals), 2) for key, vals in stage_samples.items()
        },
    }
    return summary, per_query


def _benchmark_gateway(
    gateway_url: str,
    entries: list[tuple[str, dict[str, Any]]],
    k: int,
) -> dict[str, Any] | None:
    try:
        with httpx.Client(timeout=httpx.Timeout(10.0, connect=3.0)) as client:
            ping = client.get(
                gateway_url,
                params={"q": "headphones", "limit": 1, "mode": "lexical", "enableRerank": "false"},
            )
            ping.raise_for_status()
    except httpx.HTTPError as exc:
        print(f"Notice: Java gateway at {gateway_url} unreachable ({exc}); skipping gateway benchmark.")
        return None

    def run_pass(label: str) -> dict[str, Any]:
        latencies: list[float] = []
        cache_hits = 0
        degraded = 0
        with httpx.Client(timeout=httpx.Timeout(15.0, connect=5.0)) as client:
            for _qid, item in entries:
                params: dict[str, Any] = {
                    "q": str(item["query"]),
                    "limit": k,
                    "mode": "hybrid",
                    "enableRerank": "true",
                }
                filters = item.get("filters") or {}
                for src_key, dst_key in GATEWAY_FILTER_MAP.items():
                    if src_key in filters and filters[src_key] is not None:
                        val = filters[src_key]
                        if isinstance(val, bool):
                            params[dst_key] = "true" if val else "false"
                        else:
                            params[dst_key] = str(val)
                t0 = time.perf_counter()
                resp = client.get(gateway_url, params=params)
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                resp.raise_for_status()
                body = resp.json()
                latencies.append(elapsed_ms)
                if body.get("cached"):
                    cache_hits += 1
                if body.get("degraded"):
                    degraded += 1
        total = len(latencies)
        return {
            "pass": label,
            "query_count": total,
            "mean_ms": round(_mean(latencies), 2),
            "p50_ms": round(_percentile(latencies, 50), 2),
            "p95_ms": round(_percentile(latencies, 95), 2),
            "cache_hits": cache_hits,
            "cache_hit_rate": round(cache_hits / total, 4) if total else 0.0,
            "degraded_count": degraded,
        }

    print(f"Benchmarking Java gateway + Redis cache at {gateway_url} (2 passes)...")
    miss_pass = run_pass("cold_miss")
    hit_pass = run_pass("warm_cache_hit")
    return {
        "gateway_url": gateway_url,
        "mode": "hybrid",
        "enable_rerank": True,
        "k": k,
        "pass_1_cold": miss_pass,
        "pass_2_warm": hit_pass,
    }


def _compute_query_type_breakdown(
    per_query_by_config: dict[str, dict[str, dict[str, Any]]],
    entries: list[tuple[str, dict[str, Any]]],
) -> dict[str, dict[str, Any]]:
    types_present = {str(item.get("query_type", "unknown")) for _qid, item in entries}
    ordered_types = [qt for qt in QUERY_TYPE_ORDER if qt in types_present]
    for qt in sorted(types_present):
        if qt not in ordered_types:
            ordered_types.append(qt)

    breakdown: dict[str, dict[str, Any]] = {}
    for qt in ordered_types:
        qids = [qid for qid, item in entries if str(item.get("query_type", "unknown")) == qt]
        config_scores: dict[str, float | None] = {}
        scorable = 0
        for cfg_name, _mode, _rerank in CONFIGS:
            vals = [
                per_query_by_config[cfg_name][qid]["ndcg_at_k"]
                for qid in qids
                if per_query_by_config[cfg_name][qid]["ndcg_at_k"] is not None
            ]
            scorable = len(vals)
            config_scores[cfg_name] = round(_mean(vals), 4) if vals else None
        breakdown[qt] = {
            "total_queries": len(qids),
            "ndcg_scorable_count": scorable,
            "ndcg_by_config": config_scores,
        }
    return breakdown


def _format_lift(lift: float | None) -> str:
    if lift is None:
        return "n/a"
    sign = "+" if lift >= 0 else ""
    return f"{sign}{lift:.1f}%"


def _print_stdout_summary(results: dict[str, Any]) -> None:
    k = results["metadata"]["k"]
    cfgs = results["configurations"]
    print("")
    print(f"=== Retrieval Benchmark Summary (k={k}) ===")
    header = (
        f"{'Config':<14} {'NDCG@'+str(k):>8} {'MRR@'+str(k):>8} {'Rec@'+str(k):>8} "
        f"{'Zero%':>7} {'Cli p50':>9} {'Cli p95':>9} {'Srv p50':>9} {'Srv p95':>9}"
    )
    print(header)
    print("-" * len(header))
    for name, _mode, _rerank in CONFIGS:
        c = cfgs[name]
        print(
            f"{name:<14} {c['ndcg_at_k']:>8.4f} {c['mrr_at_k']:>8.4f} {c['recall_at_k']:>8.4f} "
            f"{c['zero_result_rate']*100:>6.1f}% "
            f"{c['client_latency_ms']['p50']:>7.1f}ms {c['client_latency_ms']['p95']:>7.1f}ms "
            f"{c['server_total_ms']['p50']:>7.1f}ms {c['server_total_ms']['p95']:>7.1f}ms"
        )

    print("")
    print(f"=== Query-Type NDCG@{k} ===")
    qt_header = f"{'Query Type':<18} {'N':>4} {'lexical':>9} {'vector':>9} {'hyb_rrf':>9} {'hyb_rrk':>9}"
    print(qt_header)
    print("-" * len(qt_header))
    for qt, row in results["query_type_breakdown"].items():
        s = row["ndcg_by_config"]
        n_label = f"{row['ndcg_scorable_count']}/{row['total_queries']}"
        print(
            f"{qt:<18} {n_label:>4} "
            f"{s['lexical'] if s['lexical'] is not None else 0.0:>9.4f} "
            f"{s['vector'] if s['vector'] is not None else 0.0:>9.4f} "
            f"{s['hybrid_rrf'] if s['hybrid_rrf'] is not None else 0.0:>9.4f} "
            f"{s['hybrid_rerank'] if s['hybrid_rerank'] is not None else 0.0:>9.4f}"
        )

    gw = results.get("gateway_cache")
    if gw:
        print("")
        print("=== Java Gateway + Redis Cache ===")
        for label in ("pass_1_cold", "pass_2_warm"):
            p = gw[label]
            print(
                f"{p['pass']:<16} p50={p['p50_ms']:>6.1f}ms p95={p['p95_ms']:>6.1f}ms "
                f"mean={p['mean_ms']:>6.1f}ms hit_rate={p['cache_hit_rate']*100:>5.1f}% "
                f"degraded={p['degraded_count']}"
            )
    print("")


def _render_markdown(results: dict[str, Any]) -> str:
    meta = results["metadata"]
    k = meta["k"]
    cfgs = results["configurations"]
    lifts = results["lifts"]
    sample_cfg = cfgs["hybrid_rerank"]
    catalog_stats = meta.get("catalog_stats")
    sku_line = (
        f"{catalog_stats['products_count']:,} SKUs ({catalog_stats['embeddings_count']:,} embedded with `BAAI/bge-small-en-v1.5`)"
        if catalog_stats
        else "catalog seeded from Amazon-Reviews-2023"
    )
    excluded_rel = ", ".join(sample_cfg["excluded_no_relevant_ids"]) or "none"
    excluded_high = ", ".join(sample_cfg["excluded_no_high_relevant_ids"]) or "none"

    lines = [
        "# Search Quality & Latency Benchmarks",
        "",
        f"*Generated: `{meta['generated_at']}`*",
        "",
        "## Dataset & Methodology",
        "",
        f"- **Catalog:** {sku_line}",
        f"- **Queries:** {meta['query_count']} curated shopper queries across `semantic`, `keyword`, `spec_filtered`, and `natural_language` categories",
        f"- **Relevance Judgments (`qrels`):** {meta['total_judgments']} pooled `(query, sku)` pairs graded on a `0 / 1 / 2` scale by `{meta['judge_model']}` (pool depth `{meta['pool_depth']}` per mode across `lexical`, `vector`, and `hybrid_rerank`)",
        f"- **NDCG@{k}:** Exponential gain `(2^rel - 1) / log2(rank + 1)` normalized by `IDCG@{k}` over {sample_cfg['ndcg_scorable_count']}/{meta['query_count']} scorable queries (excluded `IDCG@{k} == 0`: `{excluded_rel}`)",
        f"- **MRR@{k} & Recall@{k}:** Computed for highly relevant hits (`grade >= 2`) over {sample_cfg['mrr_scorable_count']}/{meta['query_count']} scorable queries (excluded with no `grade >= 2`: `{excluded_high}`)",
        f"- **Warm-up:** 2 unmeasured `hybrid` + rerank requests sent before timing; latency reported on both client wall-clock and server `timings_ms.total_ms`",
        "- **Zero-LLM Benchmark:** This runner is 100% deterministic and makes zero LLM API calls.",
        "",
        "## Overall Retrieval Quality & Latency",
        "",
        f"| Configuration | NDCG@{k} | MRR@{k} | Recall@{k} | Zero-Result Rate | Client p50 | Client p95 | Server p50 | Server p95 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for name, _mode, _rerank in CONFIGS:
        c = cfgs[name]
        lines.append(
            f"| `{name}` | {c['ndcg_at_k']:.4f} | {c['mrr_at_k']:.4f} | {c['recall_at_k']:.4f} | "
            f"{c['zero_result_rate']*100:.1f}% ({c['zero_result_count']}/{c['query_count']}) | "
            f"{c['client_latency_ms']['p50']:.1f} ms | {c['client_latency_ms']['p95']:.1f} ms | "
            f"{c['server_total_ms']['p50']:.1f} ms | {c['server_total_ms']['p95']:.1f} ms |"
        )

    lines.extend(
        [
            "",
            "### Relative Lift of `hybrid_rerank`",
            "",
            f"| Baseline | NDCG@{k} Lift | MRR@{k} Lift | Recall@{k} Lift |",
            "|---|---:|---:|---:|",
            f"| vs. `lexical` | {_format_lift(lifts['hybrid_rerank_vs_lexical']['ndcg_pct'])} | {_format_lift(lifts['hybrid_rerank_vs_lexical']['mrr_pct'])} | {_format_lift(lifts['hybrid_rerank_vs_lexical']['recall_pct'])} |",
            f"| vs. `vector` | {_format_lift(lifts['hybrid_rerank_vs_vector']['ndcg_pct'])} | {_format_lift(lifts['hybrid_rerank_vs_vector']['mrr_pct'])} | {_format_lift(lifts['hybrid_rerank_vs_vector']['recall_pct'])} |",
            "",
            f"## Query-Type Breakdown (`NDCG@{k}`)",
            "",
            "| Query Type | Scorable | `lexical` | `vector` | `hybrid_rrf` | `hybrid_rerank` |",
            "|---|---:|---:|---:|---:|---:|",
        ]
    )
    for qt, row in results["query_type_breakdown"].items():
        s = row["ndcg_by_config"]
        fmt = lambda v: f"{v:.4f}" if v is not None else "n/a"
        lines.append(
            f"| `{qt}` | {row['ndcg_scorable_count']}/{row['total_queries']} | "
            f"{fmt(s['lexical'])} | {fmt(s['vector'])} | {fmt(s['hybrid_rrf'])} | {fmt(s['hybrid_rerank'])} |"
        )

    lines.extend(
        [
            "",
            "## Average Server Stage Latency Breakdown (ms)",
            "",
            "| Configuration | `embed_ms` | `lexical_ms` | `vector_ms` | `fusion_ms` | `rerank_ms` | Server Mean |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for name, _mode, _rerank in CONFIGS:
        c = cfgs[name]
        st = c["stage_means_ms"]
        lines.append(
            f"| `{name}` | {st['embed_ms']:.2f} | {st['lexical_ms']:.2f} | {st['vector_ms']:.2f} | "
            f"{st['fusion_ms']:.2f} | {st['rerank_ms']:.2f} | {c['server_total_ms']['mean']:.2f} |"
        )

    gw = results.get("gateway_cache")
    lines.extend(["", "## Java Gateway + Redis Cache Latency", ""])
    if gw:
        p1 = gw["pass_1_cold"]
        p2 = gw["pass_2_warm"]
        lines.extend(
            [
                f"Tested against `{gw['gateway_url']}` (`mode={gw['mode']}`, `enableRerank={str(gw['enable_rerank']).lower()}`, `limit={gw['k']}`).",
                "",
                "| Pass | Mean | p50 | p95 | Cache Hit Rate | Degraded Count |",
                "|---|---:|---:|---:|---:|---:|",
                f"| Pass 1 (cold / miss) | {p1['mean_ms']:.1f} ms | {p1['p50_ms']:.1f} ms | {p1['p95_ms']:.1f} ms | {p1['cache_hit_rate']*100:.1f}% ({p1['cache_hits']}/{p1['query_count']}) | {p1['degraded_count']} |",
                f"| Pass 2 (warm / hit) | {p2['mean_ms']:.1f} ms | {p2['p50_ms']:.1f} ms | {p2['p95_ms']:.1f} ms | {p2['cache_hit_rate']*100:.1f}% ({p2['cache_hits']}/{p2['query_count']}) | {p2['degraded_count']} |",
            ]
        )
    else:
        lines.append("*Skipped (Java gateway was unreachable or `--skip-gateway` was passed).*")

    lines.extend(
        [
            "",
            "## Reproduce",
            "",
            "```powershell",
            'docker run --rm --add-host=host.docker.internal:host-gateway -v "${PWD}:/work" -w /work ghcr.io/astral-sh/uv:python3.12-bookworm-slim uv run scripts/eval/run_benchmark.py',
            "```",
            "",
        ]
    )
    return "\n".join(lines)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run deterministic offline IR quality and latency benchmarks against eval/qrels.json."
    )
    parser.add_argument("--qrels", default=DEFAULT_QRELS_PATH, help=f"Path to qrels JSON (default: {DEFAULT_QRELS_PATH}).")
    parser.add_argument("--search-url", default=DEFAULT_SEARCH_URL, help=f"Python /internal/search URL (default: {DEFAULT_SEARCH_URL}).")
    parser.add_argument("--gateway-url", default=DEFAULT_GATEWAY_URL, help=f"Java /api/v1/search URL (default: {DEFAULT_GATEWAY_URL}).")
    parser.add_argument("--k", type=int, default=10, help="Cutoff rank k (default: 10).")
    parser.add_argument("--skip-gateway", action="store_true", help="Skip the Java gateway + Redis cache benchmark.")
    parser.add_argument("--json-out", default=DEFAULT_JSON_OUT, help=f"Output JSON path (default: {DEFAULT_JSON_OUT}).")
    parser.add_argument("--md-out", default=DEFAULT_MD_OUT, help=f"Output Markdown path (default: {DEFAULT_MD_OUT}).")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.k < 1:
        parser.error("--k must be at least 1.")

    qrels_path = Path(args.qrels)
    if not qrels_path.is_file():
        print(f"ERROR: qrels file not found: {qrels_path}", file=sys.stderr)
        return 1

    with qrels_path.open("r", encoding="utf-8-sig") as handle:
        qrels_doc = json.load(handle)

    qrels_meta = qrels_doc.get("metadata") or {}
    qrels_map: dict[str, dict[str, Any]] = qrels_doc.get("qrels") or {}
    entries = list(qrels_map.items())
    if not entries:
        print("ERROR: qrels file contains no queries.", file=sys.stderr)
        return 1

    total_judgments = sum(len(item.get("grades") or {}) for _qid, item in entries)
    print(f"Loaded {len(entries)} queries and {total_judgments} pooled judgments from {qrels_path}.")

    configurations: dict[str, dict[str, Any]] = {}
    per_query_by_config: dict[str, dict[str, dict[str, Any]]] = {}

    with httpx.Client(timeout=httpx.Timeout(30.0, connect=10.0)) as client:
        catalog_stats = _fetch_catalog_stats(client, args.search_url)
        _warmup(client, args.search_url, entries, args.k)
        for cfg_name, mode, enable_rerank in CONFIGS:
            print(f"Benchmarking {cfg_name} (mode={mode}, enable_rerank={enable_rerank})...")
            summary, per_query = _benchmark_config(
                client=client,
                search_url=args.search_url,
                entries=entries,
                config_name=cfg_name,
                mode=mode,
                enable_rerank=enable_rerank,
                k=args.k,
            )
            configurations[cfg_name] = summary
            per_query_by_config[cfg_name] = per_query

    hr = configurations["hybrid_rerank"]
    lex = configurations["lexical"]
    vec = configurations["vector"]
    lifts = {
        "hybrid_rerank_vs_lexical": {
            "ndcg_pct": round(_pct_lift(hr["ndcg_at_k"], lex["ndcg_at_k"]), 2) if _pct_lift(hr["ndcg_at_k"], lex["ndcg_at_k"]) is not None else None,
            "mrr_pct": round(_pct_lift(hr["mrr_at_k"], lex["mrr_at_k"]), 2) if _pct_lift(hr["mrr_at_k"], lex["mrr_at_k"]) is not None else None,
            "recall_pct": round(_pct_lift(hr["recall_at_k"], lex["recall_at_k"]), 2) if _pct_lift(hr["recall_at_k"], lex["recall_at_k"]) is not None else None,
        },
        "hybrid_rerank_vs_vector": {
            "ndcg_pct": round(_pct_lift(hr["ndcg_at_k"], vec["ndcg_at_k"]), 2) if _pct_lift(hr["ndcg_at_k"], vec["ndcg_at_k"]) is not None else None,
            "mrr_pct": round(_pct_lift(hr["mrr_at_k"], vec["mrr_at_k"]), 2) if _pct_lift(hr["mrr_at_k"], vec["mrr_at_k"]) is not None else None,
            "recall_pct": round(_pct_lift(hr["recall_at_k"], vec["recall_at_k"]), 2) if _pct_lift(hr["recall_at_k"], vec["recall_at_k"]) is not None else None,
        },
    }

    query_type_breakdown = _compute_query_type_breakdown(per_query_by_config, entries)
    gateway_cache = None if args.skip_gateway else _benchmark_gateway(args.gateway_url, entries, args.k)

    results = {
        "metadata": {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "qrels_path": str(qrels_path),
            "judge_model": qrels_meta.get("judge_model", "unknown"),
            "pool_depth": qrels_meta.get("pool_depth"),
            "query_count": len(entries),
            "total_judgments": total_judgments,
            "k": args.k,
            "search_url": args.search_url,
            "catalog_stats": catalog_stats,
        },
        "configurations": configurations,
        "lifts": lifts,
        "query_type_breakdown": query_type_breakdown,
        "gateway_cache": gateway_cache,
        "per_query": per_query_by_config,
    }

    _print_stdout_summary(results)

    json_out = Path(args.json_out)
    json_out.parent.mkdir(parents=True, exist_ok=True)
    with json_out.open("w", encoding="utf-8") as handle:
        json.dump(results, handle, indent=2)
        handle.write("\n")

    md_out = Path(args.md_out)
    md_out.parent.mkdir(parents=True, exist_ok=True)
    md_out.write_text(_render_markdown(results), encoding="utf-8")

    print(f"Saved JSON results to {json_out}")
    print(f"Saved Markdown report to {md_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
