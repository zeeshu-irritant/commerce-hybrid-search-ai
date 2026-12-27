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
    ) -> list[dict[str, Any]]:
        """Rescore candidate products with the Cross-Encoder and return top_k descending."""
        if not candidates or top_k <= 0:
            return []
        if self._model is None:
            self.load()
        assert self._model is not None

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

        scored: list[dict[str, Any]] = []
        for item, score in zip(candidates, scores, strict=True):
            enriched = dict(item)
            enriched["rerank_score"] = float(score)
            scored.append(enriched)

        scored.sort(key=lambda item: item["rerank_score"], reverse=True)
        return scored[:top_k]
