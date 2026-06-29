"""
services/embedder.py — EduMind OS v3.7
Thread-safe singleton wrapper around sentence-transformers.

Usage
-----
    from services.embedder import Embedder

    vectors = Embedder.get().encode(["hello world", "another sentence"])
    single  = Embedder.get().encode_one("hello world")

Notes
-----
- The model is loaded lazily on first call to Embedder.get().
- Double-checked locking with a threading.Lock ensures only one thread
  loads the model even under concurrent requests.
- encode() always returns plain Python list[list[float]] (JSON-serialisable).
"""

from __future__ import annotations

import logging
import threading
from typing import Optional

from config import EMBEDDING_MODEL

logger = logging.getLogger(__name__)


class Embedder:
    """Singleton sentence-transformer encoder."""

    _instance: Optional["Embedder"] = None
    _lock: threading.Lock = threading.Lock()

    # ── Singleton accessor ─────────────────────────────────────────────────────

    @classmethod
    def get(cls) -> "Embedder":
        """Return the shared Embedder instance, initialising it if necessary."""
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:          # double-checked locking
                    cls._instance = cls._create()
        return cls._instance

    @classmethod
    def _create(cls) -> "Embedder":
        obj = object.__new__(cls)
        obj._load_model()
        return obj

    # ── Initialisation ─────────────────────────────────────────────────────────

    def _load_model(self) -> None:
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:
            raise RuntimeError(
                "sentence-transformers is not installed. "
                "Run: pip install sentence-transformers"
            ) from exc

        logger.info("Loading embedding model '%s' …", EMBEDDING_MODEL)
        self._model = SentenceTransformer(EMBEDDING_MODEL)
        logger.info(
            "Embedding model loaded. Dimension: %d.",
            self._model.get_sentence_embedding_dimension(),
        )

    # ── Public API ─────────────────────────────────────────────────────────────

    def encode(
        self,
        texts: list[str],
        batch_size: int = 64,
        show_progress: bool = False,
    ) -> list[list[float]]:
        """
        Encode a list of texts into embedding vectors.

        Returns:
            list of float lists (each vector has 384 dimensions for MiniLM).
        """
        if not texts:
            return []

        import numpy as np

        vectors = self._model.encode(
            texts,
            batch_size=batch_size,
            show_progress_bar=show_progress,
            convert_to_numpy=True,
            normalize_embeddings=True,   # unit vectors → cosine = dot product
        )

        # numpy array → plain Python list (JSON-serialisable, Chroma-compatible)
        if isinstance(vectors, np.ndarray):
            return vectors.tolist()
        return [v.tolist() if hasattr(v, 'tolist') else list(v) for v in vectors]

    def encode_one(self, text: str) -> list[float]:
        """Convenience wrapper for a single string."""
        return self.encode([text])[0]

    @property
    def dimension(self) -> int:
        """Embedding vector dimension."""
        return self._model.get_sentence_embedding_dimension()

    def unload_model(self) -> None:
        """Giải phóng mô hình khỏi GPU/RAM và dọn dẹp cache PyTorch/MPS."""
        if hasattr(self, "_model"):
            logger.info("Giải phóng mô hình Embedding khỏi bộ nhớ...")
            del self._model
            Embedder._instance = None
            
            import gc
            gc.collect()
            
            try:
                import torch
                if torch.backends.mps.is_available():
                    torch.mps.empty_cache()
            except Exception:
                pass
