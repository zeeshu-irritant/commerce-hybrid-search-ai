# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "httpx",
#     "google-genai",
#     "pydantic",
# ]
# ///
"""Build TREC-style pooled relevance judgments (qrels) using Gemini as judge."""

import argparse
import json
import math
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import BaseModel, Field

DEFAULT_SEARCH_URL = "http://host.docker.internal:8000/internal/search"
DEFAULT_QUERIES_PATH = "eval/queries.json"
DEFAULT_OUTPUT_PATH = "eval/qrels.json"
DEFAULT_MODEL = "gemini-3.5-flash-lite"
MAX_JUDGE_RETRIES = 4
BASE_BACKOFF_SECONDS = 2.0

POOL_MODES: tuple[tuple[str, bool], ...] = (
    ("lexical", False),
    ("vector", False),
    ("hybrid", True),
)

ALLOWED_FILTER_KEYS = (
    "category",
    "brand",
    "in_stock",
    "min_price_cents",
    "max_price_cents",
)

JUDGE_SYSTEM_INSTRUCTION = """
You are a strict e-commerce search relevance judge.
Grade EVERY candidate product SKU against the shopper query and any active filters using this integer scale:
- 2: Highly relevant — directly satisfies the shopper's intent and constraints.
- 1: Partially relevant — related item, accessory, or meets only part of the intent.
- 0: Irrelevant — wrong product type or does not match intent.

Return a JSON object containing a judgment for EVERY candidate SKU listed in the prompt, using exact SKU strings verbatim.
""".strip()


class SkuJudgment(BaseModel):
    sku: str
    grade: int = Field(..., ge=0, le=2)


class JudgmentBatch(BaseModel):
    judgments: list[SkuJudgment]


def _load_dotenv_file(env_path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not env_path.is_file():
        return values
    # utf-8-sig cleanly strips any UTF-8 BOM written by Windows PowerShell.
    with env_path.open("r", encoding="utf-8-sig") as handle:
        for raw_line in handle:
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("export "):
                line = line[len("export ") :].strip()
            if "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip()
            if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
                val = val[1:-1]
            if key:
                values[key] = val
    return values


def _resolve_env(cli_model: str | None) -> tuple[str, str]:
    repo_root = Path(__file__).resolve().parents[2]
    file_env: dict[str, str] = {}
    if not os.environ.get("GEMINI_API_KEY") or not (cli_model or os.environ.get("GEMINI_MODEL")):
        candidate_paths = [repo_root / ".env", Path.cwd() / ".env"]
        for path in candidate_paths:
            if path.is_file():
                file_env = _load_dotenv_file(path)
                break

    api_key = (os.environ.get("GEMINI_API_KEY") or file_env.get("GEMINI_API_KEY") or "").strip()
    model = (
        cli_model
        or os.environ.get("GEMINI_MODEL")
        or file_env.get("GEMINI_MODEL")
        or DEFAULT_MODEL
    ).strip()
    return api_key, model


def _sanitize_error(message: str, api_key: str) -> str:
    text = str(message)
    if api_key:
        text = text.replace(api_key, "[REDACTED]")
    return " ".join(text.split())[:300]


def _extract_retry_after(exc: Exception) -> float | None:
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", None)
    if not headers:
        return None
    raw = headers.get("retry-after")
    if not raw:
        return None
    try:
        val = float(str(raw).strip())
    except ValueError:
        return None
    return val if math.isfinite(val) and val > 0 else None


def _is_retryable_error(exc: Exception) -> bool:
    if isinstance(exc, genai_errors.APIError):
        code = getattr(exc, "code", None)
        status = str(getattr(exc, "status", "") or "").upper()
        if code in (429, 500, 502, 503, 504):
            return True
        if any(tok in status for tok in ("RESOURCE_EXHAUSTED", "UNAVAILABLE", "INTERNAL", "DEADLINE")):
            return True
        return False
    if isinstance(exc, (TimeoutError, ConnectionError, OSError, httpx.HTTPError)):
        return True
    return False


def _pool_candidates(
    client: httpx.Client,
    search_url: str,
    query: str,
    filters: dict[str, Any],
    pool_depth: int,
) -> list[dict[str, Any]]:
    clean_filters = {
        key: filters[key]
        for key in ALLOWED_FILTER_KEYS
        if key in filters and filters[key] is not None
    }
    pooled: dict[str, dict[str, Any]] = {}

    for mode, enable_rerank in POOL_MODES:
        payload: dict[str, Any] = {
            "query": query,
            "limit": pool_depth,
            "mode": mode,
            "enable_rerank": enable_rerank,
            **clean_filters,
        }
        response = client.post(search_url, json=payload)
        response.raise_for_status()
        data = response.json()
        for item in data.get("results", []):
            sku = item.get("sku")
            if not sku or sku in pooled:
                continue
            pooled[sku] = {
                "sku": sku,
                "title": item.get("title", ""),
                "brand": item.get("brand", ""),
                "category": item.get("category", ""),
                "price_cents": int(item.get("price_cents", 0)),
                "in_stock": bool(item.get("in_stock", False)),
            }

    return list(pooled.values())


def _format_judge_prompt(
    query: str,
    filters: dict[str, Any],
    candidates: list[dict[str, Any]],
) -> str:
    lines = [f"Shopper query: {query}"]
    if filters:
        lines.append(f"Active filters: {json.dumps(filters, sort_keys=True)}")
    lines.append("")
    lines.append(f"Candidate products ({len(candidates)} total):")
    for idx, item in enumerate(candidates, start=1):
        price_str = f"${item['price_cents'] / 100:.2f}"
        lines.append(
            f"{idx}. sku={item['sku']} | title={item['title']} | "
            f"brand={item['brand']} | category={item['category']} | "
            f"price={price_str} | in_stock={item['in_stock']}"
        )
    return "\n".join(lines)


def _judge_candidates(
    genai_client: genai.Client,
    model_name: str,
    api_key: str,
    query: str,
    filters: dict[str, Any],
    candidates: list[dict[str, Any]],
) -> dict[str, int]:
    if not candidates:
        return {}

    pooled_skus = [item["sku"] for item in candidates]
    pooled_set = set(pooled_skus)
    prompt = _format_judge_prompt(query, filters, candidates)
    config = types.GenerateContentConfig(
        system_instruction=JUDGE_SYSTEM_INSTRUCTION,
        response_mime_type="application/json",
        response_schema=JudgmentBatch,
        temperature=0.0,
    )

    parsed: JudgmentBatch | None = None
    last_error: Exception | None = None

    for attempt in range(MAX_JUDGE_RETRIES + 1):
        try:
            response = genai_client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=config,
            )
            raw_parsed = getattr(response, "parsed", None)
            if isinstance(raw_parsed, JudgmentBatch):
                parsed = raw_parsed
            else:
                text = getattr(response, "text", None)
                if not text:
                    raise RuntimeError("Gemini judge returned empty response")
                parsed = JudgmentBatch.model_validate_json(text)
            break
        except Exception as exc:
            last_error = exc
            if attempt >= MAX_JUDGE_RETRIES or not _is_retryable_error(exc):
                raise RuntimeError(
                    f"Judge call failed after {attempt + 1} attempt(s): "
                    f"{_sanitize_error(str(exc), api_key)}"
                ) from exc
            retry_after = _extract_retry_after(exc)
            wait_seconds = retry_after if retry_after is not None else BASE_BACKOFF_SECONDS * (2**attempt)
            print(
                f"  Retry {attempt + 1}/{MAX_JUDGE_RETRIES} after {wait_seconds:.1f}s "
                f"({_sanitize_error(str(exc), api_key)})",
                file=sys.stderr,
            )
            time.sleep(wait_seconds)

    if parsed is None:
        raise RuntimeError(
            f"Judge call produced no output: {_sanitize_error(str(last_error), api_key)}"
        )

    grades: dict[str, int] = {sku: 0 for sku in pooled_skus}
    for entry in parsed.judgments:
        if entry.sku in pooled_set and 0 <= entry.grade <= 2:
            grades[entry.sku] = int(entry.grade)
    return grades


def _load_existing_qrels(output_path: Path) -> dict[str, dict[str, Any]]:
    if not output_path.is_file():
        return {}
    try:
        with output_path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
        existing = data.get("qrels", {})
        return existing if isinstance(existing, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_qrels_atomic(
    output_path: Path,
    judge_model: str,
    pool_depth: int,
    qrels: dict[str, dict[str, Any]],
) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "metadata": {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "judge_model": judge_model,
            "pool_depth": pool_depth,
            "query_count": len(qrels),
        },
        "qrels": qrels,
    }
    tmp_path = output_path.with_name(f"{output_path.name}.tmp")
    with tmp_path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp_path, output_path)


def _count_grades(grades: dict[str, int]) -> dict[int, int]:
    counts = {2: 0, 1: 0, 0: 0}
    for grade in grades.values():
        if grade in counts:
            counts[grade] += 1
    return counts


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Build TREC-style pooled relevance judgments using Gemini as judge."
    )
    parser.add_argument(
        "--search-url",
        default=DEFAULT_SEARCH_URL,
        help=f"Internal search endpoint URL (default: {DEFAULT_SEARCH_URL}).",
    )
    parser.add_argument(
        "--queries",
        default=DEFAULT_QUERIES_PATH,
        help=f"Path to curated queries JSON (default: {DEFAULT_QUERIES_PATH}).",
    )
    parser.add_argument(
        "--output",
        default=DEFAULT_OUTPUT_PATH,
        help=f"Path to output qrels JSON (default: {DEFAULT_OUTPUT_PATH}).",
    )
    parser.add_argument(
        "--pool-depth",
        type=int,
        default=10,
        help="Results to fetch per retrieval mode (default: 10).",
    )
    parser.add_argument(
        "--model",
        default=None,
        help=f"Gemini judge model (default: env GEMINI_MODEL or {DEFAULT_MODEL}).",
    )
    parser.add_argument(
        "--delay-seconds",
        type=float,
        default=2.0,
        help="Delay in seconds between LLM judge calls (default: 2.0).",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Re-judge all queries instead of resuming from existing output.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.pool_depth < 1:
        parser.error("--pool-depth must be at least 1.")
    if args.delay_seconds < 0:
        parser.error("--delay-seconds must be non-negative.")

    api_key, judge_model = _resolve_env(args.model)
    if not api_key:
        print(
            "ERROR: GEMINI_API_KEY is not set in environment or repo .env file.",
            file=sys.stderr,
        )
        return 1

    queries_path = Path(args.queries)
    if not queries_path.is_file():
        print(f"ERROR: Queries file not found: {queries_path}", file=sys.stderr)
        return 1

    with queries_path.open("r", encoding="utf-8-sig") as handle:
        queries: list[dict[str, Any]] = json.load(handle)

    output_path = Path(args.output)
    qrels: dict[str, dict[str, Any]] = {} if args.overwrite else _load_existing_qrels(output_path)

    total_queries = len(queries)
    print(
        f"Starting qrels build: queries={total_queries} pool_depth={args.pool_depth} "
        f"model={judge_model} resume_count={len(qrels)}"
    )

    genai_client = genai.Client(api_key=api_key)
    judged_now = 0

    with httpx.Client(timeout=httpx.Timeout(30.0, connect=10.0)) as http_client:
        for index, entry in enumerate(queries, start=1):
            qid = str(entry["id"])
            query = str(entry["query"])
            query_type = str(entry.get("query_type", ""))
            filters = entry.get("filters") or {}

            if not args.overwrite and qid in qrels:
                print(f"[{qid} {index}/{total_queries}] skipped (already judged)")
                continue

            if judged_now > 0 and args.delay_seconds > 0:
                time.sleep(args.delay_seconds)

            candidates = _pool_candidates(
                client=http_client,
                search_url=args.search_url,
                query=query,
                filters=filters,
                pool_depth=args.pool_depth,
            )
            grades = _judge_candidates(
                genai_client=genai_client,
                model_name=judge_model,
                api_key=api_key,
                query=query,
                filters=filters,
                candidates=candidates,
            )
            qrels[qid] = {
                "query": query,
                "query_type": query_type,
                "filters": filters,
                "grades": grades,
                "pooled_count": len(candidates),
            }
            _write_qrels_atomic(output_path, judge_model, args.pool_depth, qrels)

            judged_now += 1
            counts = _count_grades(grades)
            print(f"[{qid}/{total_queries}] pooled={len(candidates)} grades={counts}")

    total_pairs = 0
    overall = {2: 0, 1: 0, 0: 0}
    for item in qrels.values():
        grades = item.get("grades", {})
        total_pairs += len(grades)
        for grade in grades.values():
            if grade in overall:
                overall[grade] += 1

    print(
        f"Done: queries={len(qrels)} newly_judged={judged_now} "
        f"total_judgments={total_pairs} grades={overall} output={output_path}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
