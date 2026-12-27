import hashlib
import logging
import threading
import time

from sentence_transformers import SentenceTransformer

logger = logging.getLogger(__name__)

MAX_EMBEDDING_TEXT_CHARS = 1000
EMBED_BATCH_SIZE = 32
BGE_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


def build_product_text(
    title: str,
    brand: str,
    category: str,
    description: str,
    max_chars: int = MAX_EMBEDDING_TEXT_CHARS,
) -> str:
    """Build canonical passage text from product fields, truncated for CPU speed."""
    parts = [
        f"Title: {title.strip()}" if title and title.strip() else "",
        f"Brand: {brand.strip()}" if brand and brand.strip() else "",
        f"Category: {category.strip()}" if category and category.strip() else "",
        f"Description: {description.strip()}" if description and description.strip() else "",
    ]
    text = "\n".join(part for part in parts if part)
    return text[:max_chars]


def compute_content_hash(text: str) -> str:
    """Return the SHA-256 hex digest of the canonical embedding text."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class EmbeddingService:
    """Thread-safe lazy singleton wrapper around a CPU SentenceTransformer model."""

    def __init__(self, model_name: str) -> None:
        self.model_name = model_name
        self._model: SentenceTransformer | None = None
        self._lock = threading.Lock()

    def load(self) -> None:
        if self._model is not None:
            return
        with self._lock:
            if self._model is not None:
                return
            start = time.monotonic()
            logger.info("Loading embedding model %s on CPU...", self.model_name)
            self._model = SentenceTransformer(self.model_name, device="cpu")
            elapsed_ms = (time.monotonic() - start) * 1000.0
            logger.info("Loaded embedding model %s in %.1fms", self.model_name, elapsed_ms)

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        """Embed product passages with unit normalization and no query prefix."""
        if not texts:
            return []
        if self._model is None:
            self.load()
        assert self._model is not None
        embeddings = self._model.encode(
            texts,
            batch_size=EMBED_BATCH_SIZE,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
        return embeddings.tolist()

    def embed_query(self, query: str) -> list[float]:
        """Embed a search query using the BGE retrieval instruction prefix."""
        if self._model is None:
            self.load()
        assert self._model is not None
        embedding = self._model.encode(
            f"{BGE_QUERY_PREFIX}{query}",
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
        return embedding.tolist()
