"""
services/vector_store.py — EduMind OS v3.7
Thread-safe singleton wrapper around ChromaDB.

Collection
----------
  Name    : 'edu_os'   (config.CHROMA_COLLECTION)
  Backend : PersistentClient (duckdb + parquet on disk)
  Space   : cosine similarity

Chunk metadata schema stored per document:
  {
    "document_id" : str,
    "page_num"    : int,
    "start_word"  : int,
    "end_word"    : int,
    "filename"    : str,   (for display in citations)
  }

Public API
----------
  VectorStore.get()                            → singleton
  .add(ids, embeddings, documents, metadatas)  → None
  .search(query_embedding, n_results, where)   → SearchResult
  .delete_by_document(document_id)             → int (deleted count)
  .count()                                     → int
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Optional

from config import CHROMA_COLLECTION, CHROMA_PERSIST_DIR

logger = logging.getLogger(__name__)


# ── Data structures ────────────────────────────────────────────────────────────

@dataclass
class SearchHit:
    """A single result from a vector search."""
    chunk_id:    str
    document_id: str
    filename:    str
    page_num:    int
    text:        str
    distance:    float    # lower = more similar (cosine distance)
    score:       float    # 1 - distance (higher = more similar)
    metadata:    dict = field(default_factory=dict)


@dataclass
class SearchResult:
    hits: list[SearchHit]

    @property
    def is_empty(self) -> bool:
        return len(self.hits) == 0


# ── Singleton ──────────────────────────────────────────────────────────────────

class VectorStore:
    """Singleton ChromaDB collection wrapper."""

    _instance: Optional["VectorStore"] = None
    _lock: threading.Lock = threading.Lock()

    # ── Accessor ───────────────────────────────────────────────────────────────

    @classmethod
    def get(cls) -> "VectorStore":
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = cls._create()
        return cls._instance

    @classmethod
    def _create(cls) -> "VectorStore":
        obj = object.__new__(cls)
        obj._init_chroma()
        return obj

    # ── Initialisation ─────────────────────────────────────────────────────────

    def _init_chroma(self) -> None:
        try:
            import chromadb
        except ImportError as exc:
            raise RuntimeError(
                "chromadb is not installed. Run: pip install chromadb"
            ) from exc

        logger.info(
            "Opening ChromaDB at '%s', collection '%s'.",
            CHROMA_PERSIST_DIR, CHROMA_COLLECTION,
        )
        self._client = chromadb.PersistentClient(path=CHROMA_PERSIST_DIR)
        self._col = self._client.get_or_create_collection(
            name=CHROMA_COLLECTION,
            metadata={"hnsw:space": "cosine"},
        )
        logger.info(
            "ChromaDB ready. Collection '%s' has %d item(s).",
            CHROMA_COLLECTION, self._col.count(),
        )

    # ── Write ──────────────────────────────────────────────────────────────────

    def add(
        self,
        ids:        list[str],
        embeddings: list[list[float]],
        documents:  list[str],
        metadatas:  list[dict],
    ) -> None:
        """
        Upsert chunks into the collection.
        If a chunk id already exists it will be overwritten (upsert semantics).
        """
        if not ids:
            return
            
        MAX_BATCH_SIZE = 5000
        total_chunks = len(ids)
        
        for i in range(0, total_chunks, MAX_BATCH_SIZE):
            batch_ids = ids[i:i + MAX_BATCH_SIZE]
            batch_embeddings = embeddings[i:i + MAX_BATCH_SIZE]
            batch_documents = documents[i:i + MAX_BATCH_SIZE]
            batch_metadatas = metadatas[i:i + MAX_BATCH_SIZE]

            for attempt in range(3):
                try:
                    # Chroma upsert to make re-processing idempotent
                    self._col.upsert(
                        ids=batch_ids,
                        embeddings=batch_embeddings,
                        documents=batch_documents,
                        metadatas=batch_metadatas,
                    )
                    logger.debug("Upserted batch of %d chunk(s) into '%s'.", len(batch_ids), CHROMA_COLLECTION)
                    break  # Break retry loop on success
                except Exception as exc:
                    if attempt == 2:
                        logger.error("ChromaDB add failed after 3 attempts: %s", exc)
                        raise
                    delay = min(16, 2 ** attempt)
                    logger.warning("ChromaDB add failed (attempt %d/3): %s - retrying in %ds...", attempt + 1, exc, delay)
                    time.sleep(delay)

    # ── Read ───────────────────────────────────────────────────────────────────

    def search(
        self,
        query_embedding: list[float],
        n_results: int = 5,
        where: Optional[dict] = None,
    ) -> SearchResult:
        """
        Nearest-neighbour vector search.

        Args:
            query_embedding: Query vector (same dimension as stored embeddings).
            n_results:       Number of results to return.
            where:           Optional Chroma metadata filter, e.g.
                             {"document_id": "abc123"}.

        Returns:
            SearchResult with ordered hits (most similar first).
        """
        total = self._col.count()
        if total == 0:
            return SearchResult(hits=[])

        # Chroma raises if n_results > collection size
        actual_n = min(n_results, total)

        query_kwargs: dict = {
            "query_embeddings": [query_embedding],
            "n_results":        actual_n,
            "include":          ["documents", "metadatas", "distances"],
        }
        if where:
            query_kwargs["where"] = where

        try:
            raw = self._col.query(**query_kwargs)
        except Exception as exc:
            logger.error("ChromaDB query failed: %s", exc)
            return SearchResult(hits=[])

        hits: list[SearchHit] = []
        ids_list       = raw.get("ids",       [[]])[0]
        docs_list      = raw.get("documents", [[]])[0]
        metas_list     = raw.get("metadatas", [[]])[0]
        distances_list = raw.get("distances", [[]])[0]

        for chunk_id, doc_text, meta, dist in zip(
            ids_list, docs_list, metas_list, distances_list
        ):
            hits.append(SearchHit(
                chunk_id=    chunk_id,
                document_id= meta.get("document_id", ""),
                filename=    meta.get("filename", ""),
                page_num=    int(meta.get("page_num", 0)),
                text=        doc_text or "",
                distance=    float(dist),
                score=       round(1.0 - float(dist), 4),
                metadata=    dict(meta),
            ))

        return SearchResult(hits=hits)

    # ── Delete ─────────────────────────────────────────────────────────────────

    def delete_by_document(self, document_id: str) -> int:
        """
        Remove all chunks that belong to *document_id*.
        Returns the number of chunks deleted.

        The 'where' filter matches on the 'document_id' metadata field that
        is stored for every chunk in .add().
        """
        # Count before deletion so we can report how many were removed.
        try:
            existing = self._col.get(
                where={"document_id": document_id},
                include=[],          # only need the ids
            )
            ids_to_delete = existing.get("ids", [])
        except Exception as exc:
            logger.warning(
                "Could not query chunks for document '%s': %s", document_id, exc
            )
            ids_to_delete = []

        if not ids_to_delete:
            logger.debug(
                "No chunks found in Chroma for document '%s'.", document_id
            )
            return 0

        try:
            self._col.delete(ids=ids_to_delete)
            logger.info(
                "Deleted %d Chroma chunk(s) for document '%s'.",
                len(ids_to_delete), document_id,
            )
        except Exception as exc:
            logger.error(
                "Chroma delete failed for document '%s': %s", document_id, exc
            )
            raise

        return len(ids_to_delete)

    # ── Utility ────────────────────────────────────────────────────────────────

    def count(self) -> int:
        """Total number of chunks stored across all documents."""
        try:
            return self._col.count()
        except Exception:
            return -1

    def get_texts_by_document(
        self,
        document_id: str,
        limit: Optional[int] = 500,
    ) -> list[str]:
        """
        Return the raw chunk texts stored for *document_id*.
        Used by the quiz generator to build context for question generation.

        Args:
            document_id: Filter to this document.
            limit:       Maximum number of chunks to return.

        Returns:
            List of text strings (may be empty if document has no chunks).
        """
        try:
            if limit is not None:
                raw = self._col.get(
                    where={"document_id": document_id},
                    include=["documents"],
                    limit=limit,
                )
            else:
                raw = self._col.get(
                    where={"document_id": document_id},
                    include=["documents"],
                )
            docs: list[str] = raw.get("documents", []) or []
            if len(docs) > 2000:
                logger.warning("Document '%s' has >2000 chunks (%d), this may exceed limits.", document_id, len(docs))
            return [d for d in docs if d and d.strip()]
        except Exception as exc:
            logger.warning(
                "get_texts_by_document('%s') failed: %s", document_id, exc
            )
            return []

