# /// script
# requires-python = ">=3.12"
# dependencies = ["httpx"]
# ///
"""Seed realistic parent apparel styles and their size/color variants."""

from __future__ import annotations

import argparse
import logging
import time
from itertools import product
from typing import Any

import httpx

logger = logging.getLogger("seed_apparel_variants")

BRANDS = ("Northloom", "Trailridge", "StrideCore", "VeloKnit", "UrbanWeave", "MerinoCraft")
CATEGORIES = ("Apparel", "Outerwear", "Activewear", "Footwear")
COLORS = (
    "Black",
    "Navy",
    "Olive",
    "Charcoal",
    "Heather Gray",
    "Burgundy",
    "Cream",
    "Forest Green",
    "Cobalt",
    "Sand",
)
CLOTHING_SIZES = ("XS", "S", "M", "L", "XL")
FOOTWEAR_SIZES = ("8", "9", "10", "11", "12")

STYLES: dict[str, tuple[tuple[str, str, str, int], ...]] = {
    "Apparel": (
        (
            "Merino Travel Henley",
            "Soft merino wool blend with a relaxed fit, breathable warmth, and a polished look for travel days or casual office wear.",
            "merino wool",
            7900,
        ),
        (
            "Everyday Oxford Shirt",
            "A lightweight cotton-polyester weave resists wrinkles and stays comfortable through commuting, office meetings, and dinner out.",
            "cotton-polyester",
            6800,
        ),
        (
            "Urban Stretch Chino",
            "Durable stretch twill and a clean slim fit move easily between a long commute, a smart-casual office, and weekend travel.",
            "stretch cotton twill",
            7400,
        ),
        (
            "Relaxed Fleece Crew",
            "Brushed recycled polyester fleece offers moisture-wicking comfort and an easy relaxed fit for layering, errands, and cool evenings.",
            "moisture-wicking polyester",
            5600,
        ),
    ),
    "Outerwear": (
        (
            "Stormline Waterproof Shell",
            "A waterproof, breathable three-layer shell with sealed seams and adjustable hood sheds driving rain on hikes and everyday commutes.",
            "waterproof Gore-style shell",
            18900,
        ),
        (
            "Alpine Merino Insulated Jacket",
            "Merino wool insulation beneath a wind-resistant face fabric gives quiet, breathable warmth for mountain travel and cold city walks.",
            "merino wool insulation",
            22900,
        ),
        (
            "Commuter Packable Raincoat",
            "Lightweight waterproof polyester packs into its own pocket and layers over office clothes for unpredictable travel weather.",
            "waterproof polyester shell",
            12900,
        ),
        (
            "Trail Fleece Midlayer",
            "A quick-drying moisture-wicking polyester grid fleece adds breathable warmth under a shell for trail runs and active weekends.",
            "moisture-wicking polyester fleece",
            9900,
        ),
    ),
    "Activewear": (
        (
            "Tempo Running Tee",
            "Featherweight moisture-wicking polyester with ventilated panels keeps runners cool on tempo sessions, long miles, and gym circuits.",
            "moisture-wicking polyester",
            4200,
        ),
        (
            "Breathe Easy Training Legging",
            "Four-way stretch fabric and a supportive high rise deliver a secure fit for strength training, yoga, and recovery travel.",
            "breathable stretch polyester",
            6900,
        ),
        (
            "Merino Endurance Base Layer",
            "Fine merino wool naturally manages moisture and temperature for cold-weather running, hiking, and comfortable all-day layering.",
            "merino wool",
            8900,
        ),
        (
            "Ventilated Cross-Train Short",
            "Quick-drying polyester with breathable mesh side panels provides unrestricted movement for interval training and summer runs.",
            "breathable mesh and polyester",
            4900,
        ),
    ),
    "Footwear": (
        (
            "Cloudpath Daily Running Shoe",
            "A breathable mesh upper and cushioned midsole soften pavement impact for easy runs, long training days, and everyday walking.",
            "breathable mesh",
            11900,
        ),
        (
            "Trailgrip Waterproof Hiker",
            "A waterproof seam-sealed upper, grippy outsole, and cushioned midsole provide stable comfort on wet trails and travel hikes.",
            "waterproof synthetic shell",
            14900,
        ),
        (
            "Office-to-Weekend Knit Sneaker",
            "A flexible breathable mesh knit upper and cushioned midsole combine understated office style with all-day city walking comfort.",
            "breathable mesh knit",
            9900,
        ),
        (
            "Tempo Lightweight Trainer",
            "Responsive cushioning, breathable mesh, and a secure fit support faster running workouts, treadmill sessions, and daily training.",
            "breathable performance mesh",
            13500,
        ),
    ),
}


def _build_product(style_index: int) -> dict[str, Any]:
    category = CATEGORIES[style_index % len(CATEGORIES)]
    category_styles = STYLES[category]
    name, description, fabric, base_price = category_styles[
        (style_index // len(CATEGORIES)) % len(category_styles)
    ]
    brand = BRANDS[(style_index * 5 + style_index // 3) % len(BRANDS)]
    fit = ("slim fit", "relaxed fit", "regular fit")[(style_index // 2) % 3]
    sku = f"APP-STYLE-{style_index + 1:04d}"

    sizes = FOOTWEAR_SIZES if category == "Footwear" else CLOTHING_SIZES
    variants_to_create = 6 + style_index % 5
    combinations = list(product(sizes, COLORS))
    start = style_index * 7 % len(combinations)
    selected = [combinations[(start + offset) % len(combinations)] for offset in range(variants_to_create)]

    variants = []
    for variant_index, (size, color) in enumerate(selected):
        stock_qty = 0 if (style_index * 7 + variant_index) % 5 == 0 else 2 + (
            style_index + variant_index
        ) % 19
        price_cents = base_price + ((variant_index % 5) - 2) * 100
        variants.append(
            {
                "variantSku": f"{sku}-V{variant_index + 1:02d}",
                "size": size,
                "color": color,
                "priceCents": price_cents,
                "stockQty": stock_qty,
                "attributes": {"fabric": fabric, "fit": fit},
            }
        )

    minimum_price = min(variant["priceCents"] for variant in variants)
    title = f"{brand} {name} - {selected[0][1]} {fit.title()}"
    return {
        "sku": sku,
        "title": title,
        "description": (
            f"{brand} {name} is made with {fabric}. {description} "
            f"The {fit} balances comfort and versatility for office, running, and travel use."
        ),
        "category": category,
        "brand": brand,
        "priceCents": minimum_price,
        "currency": "USD",
        "inStock": any(variant["stockQty"] > 0 for variant in variants),
        "attributes": {"fabric": fabric, "fit": fit, "style": name},
        "variants": variants,
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--catalog-url",
        default="http://host.docker.internal:8080/api/v1/products",
        help="Product upsert endpoint.",
    )
    parser.add_argument(
        "--health-url",
        default="http://host.docker.internal:8000/health",
        help="AI search health endpoint used to wait for embeddings.",
    )
    parser.add_argument(
        "--count",
        type=int,
        default=120,
        help="Number of deterministic parent styles to submit.",
    )
    parser.add_argument(
        "--wait-embeddings",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Wait up to 60 seconds for embeddings (default: enabled).",
    )
    return parser


def _wait_for_embeddings(client: httpx.Client, health_url: str) -> None:
    deadline = time.monotonic() + 60
    products_count = 0
    embeddings_count = 0
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        try:
            response = client.get(
                health_url,
                timeout=httpx.Timeout(min(5.0, remaining), connect=min(2.0, remaining)),
            )
            response.raise_for_status()
            health = response.json()
            products_count = int(health.get("products_count", 0))
            embeddings_count = int(health.get("embeddings_count", 0))
            if embeddings_count >= products_count:
                break
        except (httpx.HTTPError, ValueError, TypeError) as exc:
            logger.warning("Could not read embedding health from %s: %s", health_url, exc)

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        time.sleep(min(2.0, remaining))

    logger.info(
        "Embedding status: products_count=%d embeddings_count=%d",
        products_count,
        embeddings_count,
    )


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.count < 1:
        parser.error("--count must be at least 1.")

    created_count = 0
    skipped_count = 0
    variants_seeded = 0
    with httpx.Client(timeout=httpx.Timeout(20.0, connect=5.0)) as client:
        for index in range(args.count):
            parent = _build_product(index)
            try:
                response = client.post(args.catalog_url, json=parent)
            except httpx.HTTPError as exc:
                logger.error("Failed to send parent SKU %s: %s", parent["sku"], exc)
                return 1

            if response.status_code == httpx.codes.CONFLICT:
                skipped_count += 1
                logger.info("Skipping existing parent SKU %s (HTTP 409)", parent["sku"])
                continue
            if not response.is_success:
                logger.error(
                    "Parent SKU %s failed with HTTP %d: %s",
                    parent["sku"],
                    response.status_code,
                    response.text[:1000],
                )
                return 1

            created_count += 1
            variants_seeded += len(parent["variants"])
            logger.info(
                "Submitted parent %d/%d: sku=%s variants=%d",
                index + 1,
                args.count,
                parent["sku"],
                len(parent["variants"]),
            )

        logger.info(
            "Seed complete: created_parents=%d skipped_parents=%d child_variants_seeded=%d",
            created_count,
            skipped_count,
            variants_seeded,
        )
        if args.wait_embeddings:
            _wait_for_embeddings(client, args.health_url)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
