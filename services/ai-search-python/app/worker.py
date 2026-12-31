import asyncio
import json
import logging
import time
from typing import Any
from uuid import UUID

import boto3
from psycopg_pool import AsyncConnectionPool

from app.config import Settings, get_settings
from app.embeddings import EmbeddingService, build_product_text, compute_content_hash

logger = logging.getLogger(__name__)

MICRO_BATCH_SIZE = 64
SQS_MAX_RECEIVE = 10
SQS_DELETE_BATCH_SIZE = 10
SQS_WAIT_SECONDS = 2
SQS_VISIBILITY_TIMEOUT = 60
RETRY_BACKOFF_SECONDS = 2.0


def create_sqs_client(settings: Settings) -> Any:
    """Create a boto3 SQS client for LocalStack or default AWS credentials."""
    kwargs: dict[str, Any] = {"region_name": settings.aws_region}
    endpoint = settings.aws_sqs_endpoint
    if endpoint:
        kwargs["endpoint_url"] = endpoint
        access_key_id = (settings.aws_access_key_id or "").strip() or "test"
        secret_access_key = (settings.aws_secret_access_key or "").strip() or "test"
        kwargs["aws_access_key_id"] = access_key_id
        kwargs["aws_secret_access_key"] = secret_access_key
    else:
        access_key_id = (settings.aws_access_key_id or "").strip()
        secret_access_key = (settings.aws_secret_access_key or "").strip()
        if access_key_id:
            kwargs["aws_access_key_id"] = access_key_id
        if secret_access_key:
            kwargs["aws_secret_access_key"] = secret_access_key
    return boto3.client("sqs", **kwargs)


def _parse_product_id(message: dict[str, Any]) -> UUID | None:
    body = message.get("Body")
    if not isinstance(body, str):
        return None
    try:
        payload = json.loads(body)
    except ValueError:
        return None
    if not isinstance(payload, dict):
        return None
    raw_id = payload.get("productId")
    if not isinstance(raw_id, str):
        return None
    try:
        return UUID(raw_id)
    except ValueError:
        return None


def _receive_micro_batch(
    sqs_client: Any,
    queue_url: str,
    stop_event: asyncio.Event,
) -> list[dict[str, Any]]:
    messages: list[dict[str, Any]] = []
    while len(messages) < MICRO_BATCH_SIZE and not stop_event.is_set():
        max_messages = min(SQS_MAX_RECEIVE, MICRO_BATCH_SIZE - len(messages))
        response = sqs_client.receive_message(
            QueueUrl=queue_url,
            MaxNumberOfMessages=max_messages,
            WaitTimeSeconds=SQS_WAIT_SECONDS,
            VisibilityTimeout=SQS_VISIBILITY_TIMEOUT,
        )
        batch = response.get("Messages") or []
        if not batch:
            break
        messages.extend(batch)
    return messages


def _delete_messages(
    sqs_client: Any,
    queue_url: str,
    messages: list[dict[str, Any]],
) -> None:
    for start in range(0, len(messages), SQS_DELETE_BATCH_SIZE):
        chunk = messages[start : start + SQS_DELETE_BATCH_SIZE]
        entries = [
            {
                "Id": str(idx),
                "ReceiptHandle": msg["ReceiptHandle"],
            }
            for idx, msg in enumerate(chunk)
            if "ReceiptHandle" in msg
        ]
        if not entries:
            continue
        response = sqs_client.delete_message_batch(QueueUrl=queue_url, Entries=entries)
        failed = response.get("Failed") or []
        if failed:
            logger.warning(
                "Failed to delete %d SQS message(s) in batch: %s",
                len(failed),
                failed,
            )


async def _process_micro_batch(
    pool: AsyncConnectionPool,
    embedder: EmbeddingService,
    sqs_client: Any,
    queue_url: str,
    messages: list[dict[str, Any]],
) -> None:
    batch_start = time.monotonic()

    valid_messages: list[dict[str, Any]] = []
    unique_product_ids: list[UUID] = []
    seen_ids: set[UUID] = set()

    for msg in messages:
        product_id = _parse_product_id(msg)
        if product_id is None:
            logger.warning(
                "Skipping SQS message with invalid or missing productId: message_id=%s",
                msg.get("MessageId"),
            )
            continue
        valid_messages.append(msg)
        if product_id not in seen_ids:
            seen_ids.add(product_id)
            unique_product_ids.append(product_id)

    if not unique_product_ids:
        return

    async with pool.connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                """
                SELECT id, title, brand, category, description
                FROM products
                WHERE id = ANY(%s)
                """,
                (unique_product_ids,),
            )
            product_rows = await cur.fetchall()

            await cur.execute(
                """
                SELECT product_id, content_hash, model_version
                FROM product_embeddings
                WHERE product_id = ANY(%s)
                """,
                (unique_product_ids,),
            )
            existing_rows = await cur.fetchall()

    existing_map: dict[UUID, tuple[str, str]] = {
        row[0]: (row[1], row[2]) for row in existing_rows
    }

    missing_count = len(unique_product_ids) - len(product_rows)
    if missing_count > 0:
        logger.warning(
            "Found %d event productId(s) missing from products table",
            missing_count,
        )

    to_embed: list[tuple[UUID, str, str]] = []
    skipped_unchanged = 0
    for product_id, title, brand, category, description in product_rows:
        text = build_product_text(title, brand, category, description)
        content_hash = compute_content_hash(text)
        existing = existing_map.get(product_id)
        if existing == (content_hash, embedder.model_name):
            skipped_unchanged += 1
            continue
        to_embed.append((product_id, text, content_hash))

    if to_embed:
        texts = [item[1] for item in to_embed]
        vectors = await asyncio.to_thread(embedder.embed_passages, texts)

        upsert_params = [
            (product_id, vector, embedder.model_name, content_hash)
            for (product_id, _text, content_hash), vector in zip(
                to_embed, vectors, strict=True
            )
        ]

        async with pool.connection() as conn:
            async with conn.cursor() as cur:
                await cur.executemany(
                    """
                    INSERT INTO product_embeddings (
                        product_id,
                        embedding,
                        model_version,
                        content_hash,
                        updated_at
                    )
                    VALUES (%s, %s, %s, %s, NOW())
                    ON CONFLICT (product_id) DO UPDATE SET
                        embedding = EXCLUDED.embedding,
                        model_version = EXCLUDED.model_version,
                        content_hash = EXCLUDED.content_hash,
                        updated_at = NOW()
                    """,
                    upsert_params,
                )
            await conn.commit()

    await asyncio.to_thread(_delete_messages, sqs_client, queue_url, valid_messages)

    elapsed_ms = (time.monotonic() - batch_start) * 1000.0
    logger.info(
        "Embedding batch complete: processed=%d embedded=%d skipped_unchanged=%d missing=%d elapsed_ms=%.1f",
        len(valid_messages),
        len(to_embed),
        skipped_unchanged,
        missing_count,
        elapsed_ms,
    )


async def run_embedding_worker(
    pool: AsyncConnectionPool,
    embedder: EmbeddingService,
    stop_event: asyncio.Event,
    settings: Settings | None = None,
) -> None:
    """Continuously poll SQS, embed changed products, upsert vectors, and delete messages."""
    cfg = settings or get_settings()
    queue_url = cfg.sqs_catalog_events_queue_url.strip() if cfg.sqs_catalog_events_queue_url else ""
    if not queue_url:
        logger.warning("SQS_CATALOG_EVENTS_QUEUE_URL is not configured; embedding worker disabled")
        return

    sqs_client = create_sqs_client(cfg)
    logger.info(
        "Embedding worker started: queue_url=%s model=%s",
        queue_url,
        embedder.model_name,
    )

    try:
        while not stop_event.is_set():
            try:
                messages = await asyncio.to_thread(
                    _receive_micro_batch, sqs_client, queue_url, stop_event
                )
                if not messages:
                    continue
                await _process_micro_batch(pool, embedder, sqs_client, queue_url, messages)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Error in embedding worker cycle; retrying after backoff")
                try:
                    await asyncio.wait_for(stop_event.wait(), timeout=RETRY_BACKOFF_SECONDS)
                except TimeoutError:
                    pass
    except asyncio.CancelledError:
        logger.info("Embedding worker cancellation requested")
        raise
    finally:
        logger.info("Embedding worker stopped")
