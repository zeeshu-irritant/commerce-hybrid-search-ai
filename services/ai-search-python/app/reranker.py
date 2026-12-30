import logging
import threading
import time
from typing import Any

import torch
from sentence_transformers import CrossEncoder

logger = logging.getLogger(__name__)

MAX_RERANK_DESCRIPTION_CHARS = 150
RERANK_BATCH_SIZE = 16


class RerankerService:
    """Thread-safe lazy singleton wrapper around a CPU CrossEncoder reranker."""

    def __init__(self, model_name: str, max_length: int = 160) -> None:
        self.model_name = model_name
        self.max_length = max_length
        self._model: CrossEncoder | None = None
        self._lock = threading.Lock()

    def load(self) -> None:
        if self._model is not None:
            return
        with self._lock:
            if self._model is not None:
                return
            start = time.monotonic()
            logger.info(
                "Loading reranker model %s on CPU (max_length=%d)...",
                self.model_name,
                self.max_length,
            )
            self._model = CrossEncoder(
                self.model_name,
                device="cpu",
                max_length=self.max_length,
            )
            elapsed_ms = (time.monotonic() - start) * 1000.0
            logger.info("Loaded reranker model %s in %.1fms", self.model_name, elapsed_ms)

    def rerank(
        self,
        query: str,
        candidates: list[dict[str, Any]],
        top_k: int,
        ce_weight: float = 0.45,
        blend_k: int = 10,
    ) -> list[dict[str, Any]]:
        """Rescore candidates with Cross-Encoder and optionally blend with Stage 1 RRF rank."""
        if not candidates or top_k <= 0:
            return []
        if self._model is None:
            self.load()
        assert self._model is not None

        clamped_weight = max(0.0, min(1.0, float(ce_weight)))
        smoothing_k = max(1, int(blend_k))

        pairs = [
            (
                query,
                f"{item.get('title', '')} | {item.get('brand', '')} | "
                f"{item.get('category', '')} | "
                f"{str(item.get('description', ''))[:MAX_RERANK_DESCRIPTION_CHARS]}",
            )
            for item in candidates
        ]
        with torch.inference_mode():
            scores = self._model.predict(
                pairs,
                batch_size=RERANK_BATCH_SIZE,
                show_progress_bar=False,
            )

        entries: list[tuple[dict[str, Any], int]] = []
        for rrf_rank, (item, score) in enumerate(zip(candidates, scores, strict=True), start=1):
            enriched = dict(item)
            enriched["rerank_score"] = float(score)
            entries.append((enriched, rrf_rank))

        if clamped_weight >= 1.0:
            entries.sort(key=lambda entry: (-entry[0]["rerank_score"], entry[1]))
            return [entry[0] for entry in entries[:top_k]]

        ce_ordered = sorted(entries, key=lambda entry: (-entry[0]["rerank_score"], entry[1]))
        ranked: list[tuple[float, float, int, dict[str, Any]]] = []
        for ce_rank, (enriched, rrf_rank) in enumerate(ce_ordered, start=1):
            blend_score = ((1.0 - clamped_weight) / (smoothing_k + rrf_rank)) + (
                clamped_weight / (smoothing_k + ce_rank)
            )
            ranked.append((blend_score, enriched["rerank_score"], rrf_rank, enriched))

        ranked.sort(key=lambda row: (-row[0], -row[1], row[2]))
        return [row[3] for row in ranked[:top_k]]
