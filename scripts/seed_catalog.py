# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "httpx",
#     "pyarrow",
#     "huggingface-hub",
# ]
# ///
"""Seed the catalog-java service from Amazon-Reviews-2023 Parquet shards."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
import time
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any

import httpx
import pyarrow.parquet as pq
from huggingface_hub import hf_hub_download

HF_DATASET_REPO = "McAuley-Lab/Amazon-Reviews-2023"
MAX_API_BATCH_SIZE = 500

MAX_SKU_LEN = 64
MAX_TITLE_LEN = 255
MAX_DESCRIPTION_LEN = 4000
MAX_CATEGORY_LEN = 100
MAX_BRAND_LEN = 100

DEFAULT_CURRENCY = "USD"
DEFAULT_BRAND = "Generic"

SHARDS: tuple[tuple[str, str, float], ...] = (
    ("raw_meta_Electronics/full-00000-of-00010.parquet", "Electronics", 0.70),
    ("raw_meta_All_Beauty/full-00000-of-00001.parquet", "All Beauty", 0.30),
)

PARQUET_COLUMNS = [
    "parent_asin",
    "title",
    "features",
    "description",
    "main_category",
    "store",
    "price",
    "details",
]

_PRICE_RE = re.compile(r"^\$?\s*([0-9][0-9,]*(?:\.[0-9]+)?)$")
_WHITESPACE_RE = re.compile(r"\s+")


def _clean_text(value: Any) -> str:
    if value is None or isinstance(value, bool):
        return ""
    text = str(value).replace("\x00", " ")
    return _WHITESPACE_RE.sub(" ", text).strip()


def _truncate(value: str, max_len: int) -> str:
    if len(value) <= max_len:
        return value
    return value[:max_len].strip()


def _extract_text_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        cleaned = _clean_text(value)
        return [cleaned] if cleaned else []
    if isinstance(value, (list, tuple)):
        parts: list[str] = []
        for item in value:
            cleaned = _clean_text(item)
            if cleaned:
                parts.append(cleaned)
        return parts
    return []


def _parse_price_cents(raw_price: Any) -> int | None:
    if raw_price is None or isinstance(raw_price, bool):
        return None
    if isinstance(raw_price, (int, float, Decimal)):
        if isinstance(raw_price, float) and not math.isfinite(raw_price):
            return None
        if isinstance(raw_price, Decimal) and not raw_price.is_finite():
            return None
        try:
            dec = Decimal(str(raw_price))
        except InvalidOperation:
            return None
    else:
        text = _clean_text(raw_price)
        if not text:
            return None
        match = _PRICE_RE.match(text)
        if not match:
            return None
        try:
            dec = Decimal(match.group(1).replace(",", ""))
        except InvalidOperation:
            return None

    if dec < 0:
        return None

    cents = int((dec * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    return cents if cents >= 0 else None


def _is_in_stock(sku: str) -> bool:
    digest = hashlib.sha256(sku.encode("utf-8")).digest()
    return int.from_bytes(digest[:4], byteorder="big") % 10 != 0


def _parse_attributes(raw_details: Any) -> dict[str, str | int | float | bool]:
    if raw_details is None:
        return {}
    if isinstance(raw_details, dict):
        parsed = raw_details
    elif isinstance(raw_details, str):
        text = raw_details.strip()
        if not text:
            return {}
        try:
            parsed = json.loads(text)
        except (ValueError, TypeError):
            return {}
        if not isinstance(parsed, dict):
            return {}
    else:
        return {}

    compact: dict[str, str | int | float | bool] = {}
    for key, val in parsed.items():
        clean_key = _clean_text(key)
        if not clean_key:
            continue
        if isinstance(val, bool):
            compact[clean_key] = val
        elif isinstance(val, int):
            compact[clean_key] = val
        elif isinstance(val, float):
            if math.isfinite(val):
                compact[clean_key] = val
        elif isinstance(val, str):
            clean_val = _clean_text(val)
            if clean_val:
                compact[clean_key] = clean_val
    return compact


def _transform_row(
    row: dict[str, Any],
    fallback_category: str,
    seen_skus: set[str],
) -> dict[str, Any] | None:
    sku = _truncate(_clean_text(row.get("parent_asin")), MAX_SKU_LEN)
    if not sku or sku in seen_skus:
        return None

    title = _truncate(_clean_text(row.get("title")), MAX_TITLE_LEN)
    if not title:
        return None

    feature_parts = _extract_text_list(row.get("features"))
    description_parts = _extract_text_list(row.get("description"))
    if not feature_parts and not description_parts:
        return None

    description = _truncate(
        " ".join(feature_parts + description_parts),
        MAX_DESCRIPTION_LEN,
    )
    if not description:
        return None

    price_cents = _parse_price_cents(row.get("price"))
    if price_cents is None:
        return None

    category = _truncate(_clean_text(row.get("main_category")), MAX_CATEGORY_LEN)
    if not category:
        category = _truncate(fallback_category, MAX_CATEGORY_LEN)

    brand = _truncate(_clean_text(row.get("store")), MAX_BRAND_LEN)
    if not brand:
        brand = DEFAULT_BRAND

    attributes = _parse_attributes(row.get("details"))

    seen_skus.add(sku)
    return {
        "sku": sku,
        "title": title,
        "description": description,
        "category": category,
        "brand": brand,
        "priceCents": price_cents,
        "currency": DEFAULT_CURRENCY,
        "inStock": _is_in_stock(sku),
        "attributes": attributes,
    }


def _load_shard_products(
    shard_filename: str,
    fallback_category: str,
    target_count: int,
    seen_skus: set[str],
) -> tuple[list[dict[str, Any]], int]:
    if target_count <= 0:
        return [], 0

    print(f"Downloading {shard_filename} from {HF_DATASET_REPO}...")
    local_path = hf_hub_download(
        repo_id=HF_DATASET_REPO,
        repo_type="dataset",
        filename=shard_filename,
    )

    parquet_file = pq.ParquetFile(local_path)
    available_columns = set(parquet_file.schema_arrow.names)
    selected_columns = [c for c in PARQUET_COLUMNS if c in available_columns]

    collected: list[dict[str, Any]] = []
    scanned = 0
    for record_batch in parquet_file.iter_batches(
        batch_size=4096,
        columns=selected_columns,
    ):
        for row in record_batch.to_pylist():
            scanned += 1
            product = _transform_row(row, fallback_category, seen_skus)
            if product is not None:
                collected.append(product)
                if len(collected) >= target_count:
                    return collected, scanned

    return collected, scanned


def _ingest_products(
    products: list[dict[str, Any]],
    api_url: str,
    batch_size: int,
) -> int:
    endpoint = f"{api_url.rstrip('/')}/api/v1/products/batch"
    total_products = len(products)
    total_batches = math.ceil(total_products / batch_size)
    total_upserted = 0
    start_time = time.monotonic()

    print(
        f"Sending {total_products} products in {total_batches} batch(es) "
        f"of up to {batch_size} to {endpoint}..."
    )

    with httpx.Client(timeout=httpx.Timeout(60.0, connect=10.0)) as client:
        for batch_index, offset in enumerate(
            range(0, total_products, batch_size),
            start=1,
        ):
            chunk = products[offset : offset + batch_size]
            try:
                response = client.post(endpoint, json={"products": chunk})
            except httpx.HTTPError as exc:
                elapsed = time.monotonic() - start_time
                print(
                    f"ERROR: Batch {batch_index}/{total_batches} failed to reach "
                    f"{endpoint} after {elapsed:.2f}s: {exc}",
                    file=sys.stderr,
                )
                return -1

            if response.status_code != 200:
                elapsed = time.monotonic() - start_time
                body_preview = response.text[:1000].strip()
                print(
                    f"ERROR: Batch {batch_index}/{total_batches} "
                    f"(items {offset + 1}-{offset + len(chunk)}) returned "
                    f"HTTP {response.status_code} after {elapsed:.2f}s.\n"
                    f"Response body: {body_preview}",
                    file=sys.stderr,
                )
                return -1

            processed_count = len(chunk)
            try:
                payload = response.json()
                if isinstance(payload, dict) and isinstance(
                    payload.get("processedCount"), int
                ):
                    processed_count = payload["processedCount"]
            except ValueError:
                pass

            total_upserted += processed_count
            elapsed = time.monotonic() - start_time
            print(
                f"Batch {batch_index}/{total_batches}: sent {len(chunk)}, "
                f"upserted {processed_count}, "
                f"total {total_upserted}/{total_products}, "
                f"elapsed {elapsed:.2f}s"
            )

    elapsed = time.monotonic() - start_time
    print(
        f"Completed: {total_upserted} product(s) upserted across "
        f"{total_batches} batch(es) in {elapsed:.2f}s."
    )
    return total_upserted


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Download Amazon-Reviews-2023 metadata shards from Hugging Face "
            "and batch-upsert them into the catalog-java service."
        )
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=1000,
        help="Total number of products to seed (default: 1000).",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=500,
        help=f"Products per HTTP batch request, 1-{MAX_API_BATCH_SIZE} (default: 500).",
    )
    parser.add_argument(
        "--api-url",
        type=str,
        default="http://localhost:8080",
        help="Base URL of the catalog-java service (default: http://localhost:8080).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.limit < 1:
        parser.error("--limit must be at least 1.")
    if not (1 <= args.batch_size <= MAX_API_BATCH_SIZE):
        parser.error(f"--batch-size must be between 1 and {MAX_API_BATCH_SIZE}.")

    load_start = time.monotonic()
    seen_skus: set[str] = set()
    products: list[dict[str, Any]] = []

    electronics_target = round(args.limit * SHARDS[0][2])
    beauty_target = args.limit - electronics_target
    targets = (electronics_target, beauty_target)

    for (shard_filename, fallback_category, _ratio), target_count in zip(
        SHARDS, targets, strict=True
    ):
        shard_products, scanned = _load_shard_products(
            shard_filename=shard_filename,
            fallback_category=fallback_category,
            target_count=target_count,
            seen_skus=seen_skus,
        )
        print(
            f"Loaded {len(shard_products)}/{target_count} valid product(s) "
            f"from {shard_filename} (scanned {scanned} rows)."
        )
        products.extend(shard_products)

    if not products:
        print("ERROR: No valid products found to ingest.", file=sys.stderr)
        return 1

    in_stock_count = sum(1 for item in products if item["inStock"])
    load_elapsed = time.monotonic() - load_start
    print(
        f"Prepared {len(products)} unique product(s) "
        f"({in_stock_count} in stock, {len(products) - in_stock_count} out of stock) "
        f"in {load_elapsed:.2f}s."
    )

    upserted = _ingest_products(
        products=products,
        api_url=args.api_url,
        batch_size=args.batch_size,
    )
    return 0 if upserted >= 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
