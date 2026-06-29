"""
services/quiz_cache.py — EduMind OS v3.7
In-memory quiz cache with 1-hour TTL and manual flush.

Cache key
---------
  document_id string, or "__all__" for cross-document quizzes.
  Keys are flushed automatically when:
    - The TTL (1 h) expires (lazy eviction on next .get()).
    - routes/documents.py calls flush() after a document upload or delete.

Public API
----------
  get_quiz_cache()          → QuizCache singleton
  .get(key)                 → list[dict] | None   (None = miss or expired)
  .set(key, questions)      → None
  .flush(key=None)          → int  (0 = key not found, N = flushed)
  .size()                   → int  (active entries, not counting expired)
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Optional

from config import QUIZ_CACHE_TTL_SECONDS

logger = logging.getLogger(__name__)


@dataclass
class _CacheEntry:
    questions:  list          # list of serialised QuizQuestion dicts
    created_at: float = field(default_factory=time.monotonic)


class QuizCache:
    """Thread-safe in-memory cache for generated quiz questions."""

    def __init__(self, ttl_seconds: int = QUIZ_CACHE_TTL_SECONDS) -> None:
        self._ttl   = ttl_seconds
        self._store: dict[str, _CacheEntry] = {}
        self._lock  = threading.Lock()

    # ── Internal helpers ───────────────────────────────────────────────────────

    def _is_expired(self, entry: _CacheEntry) -> bool:
        return time.monotonic() - entry.created_at > self._ttl

    def _ttl_remaining(self, entry: _CacheEntry) -> float:
        return max(0.0, self._ttl - (time.monotonic() - entry.created_at))

    # ── Public API ─────────────────────────────────────────────────────────────

    def get(self, key: str) -> Optional[list]:
        """
        Return cached questions for *key*, or None on miss/expired.
        Expired entries are lazily removed on access.
        """
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                logger.debug("QuizCache: MISS  key='%s'", key)
                return None
            if self._is_expired(entry):
                del self._store[key]
                logger.debug("QuizCache: EXPIRED  key='%s'", key)
                return None
            logger.debug(
                "QuizCache: HIT  key='%s'  ttl_left=%.0fs",
                key, self._ttl_remaining(entry),
            )
            return list(entry.questions)   # return a shallow copy

    def set(self, key: str, questions: list) -> None:
        """Store questions under *key*.  Overwrites any existing entry."""
        expired_keys = []
        with self._lock:
            self._store[key] = _CacheEntry(questions=list(questions))
            
            # Sweep up to 100 expired entries
            expired_keys = [
                k for k, v in self._store.items() if self._is_expired(v)
            ][:100]
            for k in expired_keys:
                del self._store[k]
                
        logger.info(
            "QuizCache: STORED  key='%s'  count=%d  ttl=%ds",
            key, len(questions), self._ttl,
        )
        if expired_keys:
            logger.debug("QuizCache: swept %d expired entries", len(expired_keys))

    def flush(self, key: Optional[str] = None) -> int:
        """
        Flush one key or *all* keys.

        Args:
            key: If provided, flush only that key.
                 If None, flush everything.

        Returns:
            Number of cache entries removed.
        """
        with self._lock:
            if key is None:
                count = len(self._store)
                self._store.clear()
                if count:
                    logger.info("QuizCache: flushed ALL  count=%d", count)
                return count
            if key in self._store:
                del self._store[key]
                logger.info("QuizCache: flushed  key='%s'", key)
                return 1
            return 0

    def size(self) -> int:
        """Return the number of active (not counting expired) entries."""
        with self._lock:
            now = time.monotonic()
            return sum(
                1 for e in self._store.values()
                if now - e.created_at <= self._ttl
            )


# ── Module-level singleton ─────────────────────────────────────────────────────

_cache:      Optional[QuizCache] = None
_cache_lock: threading.Lock       = threading.Lock()


def get_quiz_cache() -> QuizCache:
    """Return the shared QuizCache instance (lazy init, thread-safe)."""
    global _cache
    if _cache is None:
        with _cache_lock:
            if _cache is None:
                _cache = QuizCache()
                logger.info(
                    "QuizCache created (TTL=%ds / %.1fh).",
                    QUIZ_CACHE_TTL_SECONDS,
                    QUIZ_CACHE_TTL_SECONDS / 3600,
                )
    return _cache
