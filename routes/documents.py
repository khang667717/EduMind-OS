"""
routes/documents.py — EduMind OS v3.7

Endpoints
---------
  POST   /upload                      Upload PDF/TXT, trigger processing pipeline
  GET    /documents                   List all documents (with pagination)
  GET    /documents/{document_id}     Single document details
  DELETE /documents/{document_id}     Delete document, vectors, and orphan concepts
  GET    /status/{task_id}            Check background task status

Processing strategy (per spec)
-------------------------------
  file size ≤ 5 MB  → synchronous:  pipeline runs before response
  file size  > 5 MB → background:   FastAPI BackgroundTasks, returns task_id

Concept cascade on delete
--------------------------
  concepts.document_ids is a JSON array.  When a document is deleted:
    1. Parse each concept's document_ids.
    2. Remove the deleted document_id.
    3. If the array becomes empty → DELETE the concept (and quiz_results via FK).
    4. Otherwise → UPDATE document_ids.
"""

from __future__ import annotations

import json
import logging
import uuid
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, BackgroundTasks, File, HTTPException, Query, UploadFile, Path as APIPath
from fastapi.responses import JSONResponse

from config import DATA_DIR, MAX_UPLOAD_BYTES, SMALL_FILE_BYTES, ALLOWED_DOC_FIELDS, ALLOWED_TASK_FIELDS
from database import db_session
from services.chunker import build_chunks
from services.embedder import Embedder
from services.extractor import extract
from services.vector_store import VectorStore
from services.task_manager import (
    check_cancelled,
    register_task_event,
    unregister_task_event,
    TaskCancelledError
)

logger = logging.getLogger(__name__)
router = APIRouter(tags=["documents"])

# ── Allowed file types ─────────────────────────────────────────────────────────
_ALLOWED_EXTENSIONS = {'.pdf', '.txt'}


# ═════════════════════════════════════════════════════════════════════════════
# Internal pipeline helpers
# ═════════════════════════════════════════════════════════════════════════════

def _update_doc(document_id: str, **kwargs: Any) -> None:
    """Patch any columns in the documents table for the given document_id."""
    valid_kwargs = {k: v for k, v in kwargs.items() if k in ALLOWED_DOC_FIELDS}
    if not valid_kwargs:
        return
    
    cols = []
    vals = []
    for k, v in valid_kwargs.items():
        cols.append(k + " = ?")
        vals.append(v)
    vals.append(document_id)
    
    with db_session() as conn:
        conn.execute(
            "UPDATE documents SET " + ", ".join(cols) + ", updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            vals,
        )


def _update_task(task_id: str, **kwargs: Any) -> None:
    """Patch any columns in the tasks table for the given task_id."""
    if not task_id:
        return
        
    valid_kwargs = {k: v for k, v in kwargs.items() if k in ALLOWED_TASK_FIELDS}
    if not valid_kwargs:
        return
        
    cols = []
    vals = []
    for k, v in valid_kwargs.items():
        cols.append(k + " = ?")
        vals.append(v)
    vals.append(task_id)
    
    with db_session() as conn:
        conn.execute(
            "UPDATE tasks SET " + ", ".join(cols) + ", updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            vals,
        )


def _process_document(
    document_id: str,
    file_path: Path,
    filename: str,
    task_id: Optional[str] = None,
) -> None:
    """
    Full document processing pipeline (synchronous).
    Called directly for small files, or via BackgroundTasks for large ones.

    Stages & progress (0-100):
      10  — started / doc status → processing
      30  — extraction complete
      55  — chunking complete
      85  — embedding + Chroma upsert complete
      95  — concept created
      100 — done / doc status → ready
    """
    def prog(p: float, status: str = 'running') -> None:
        _update_task(task_id, progress=p, status=status)

    try:
        # ── 1. Mark as processing ──────────────────────────────────────────────
        _update_doc(document_id, status='processing')
        prog(10.0)
        check_cancelled(task_id)

        # ── 2. Text extraction ─────────────────────────────────────────────────
        result = extract(file_path)
        _update_doc(document_id, page_count=result.page_count)
        prog(30.0)
        check_cancelled(task_id)

        # ── 3. Chunking ────────────────────────────────────────────────────────
        chunks = build_chunks(result.pages)
        if not chunks:
            raise ValueError(
                "No text could be chunked from this document. "
                "The file may be empty or contain only whitespace."
            )
        prog(55.0)
        check_cancelled(task_id)

        # ── 4. Embedding ───────────────────────────────────────────────────────
        embedder  = Embedder.get()
        texts     = [c.text for c in chunks]
        vectors   = embedder.encode(texts, show_progress=False)
        prog(70.0)
        check_cancelled(task_id)

        # ── 5. Upsert into ChromaDB ────────────────────────────────────────────
        chunk_ids = [f"{document_id}__chunk_{i}" for i in range(len(chunks))]
        metadatas = [
            {
                "document_id": document_id,
                "filename":    filename,
                "page_num":    c.page_num,
                "start_word":  c.start_word,
                "end_word":    c.end_word,
            }
            for c in chunks
        ]
        VectorStore.get().add(
            ids=chunk_ids,
            embeddings=vectors,
            documents=texts,
            metadatas=metadatas,
        )
        prog(85.0)
        check_cancelled(task_id)

        # ── 6. Create / update concept for this document ───────────────────────
        concept_name = Path(filename).stem
        _create_or_update_concept(document_id, concept_name)
        prog(95.0)

        # ── 7. Finalise ────────────────────────────────────────────────────────
        _update_doc(document_id, status='ready', chunk_count=len(chunks))
        _update_task(task_id, progress=100.0, status='completed')

        # ── 8. Flush quiz cache (spec: invalidate on new upload) ──────────────────
        try:
            from services.quiz_cache import get_quiz_cache
            flushed = get_quiz_cache().flush(document_id)
            flushed += get_quiz_cache().flush("__all__")
            if flushed:
                logger.debug("Flushed %d quiz cache entry/entries for document '%s'.", flushed, document_id)
        except Exception as _cache_exc:
            pass

        logger.info(
            "Document '%s' processed: %d page(s), %d chunk(s).",
            filename, result.page_count, len(chunks),
        )

    except TaskCancelledError:
        logger.warning("Pipeline cancelled for document '%s'.", document_id)
        _update_doc(document_id, status='failed', error_msg='Cancelled by user')
        _update_task(task_id, status='cancelled', error_message='Cancelled by user')
    except Exception as exc:
        logger.exception("Pipeline failed for document '%s': %s", document_id, exc)
        _update_doc(document_id, status='failed', error_msg=str(exc))
        _update_task(task_id, status='failed', error_message=str(exc))
    finally:
        if task_id:
            unregister_task_event(task_id)


def _create_or_update_concept(document_id: str, concept_name: str) -> None:
    """
    Ensure one concept exists for *document_id*.
    - If a concept already lists this document_id, skip.
    - Otherwise insert a new concept row.
    """
    with db_session() as conn:
        # Phase 1 fix: Use EXCLUSIVE transaction to prevent race conditions during read-modify-write.
        # This is a temporary solution for Phase 1. 
        # Future improvement: Use INSERT ... ON CONFLICT DO NOTHING or unique constraint mapping.
        conn.execute("BEGIN EXCLUSIVE")
        
        # Check whether a concept for this document already exists.
        rows = conn.execute(
            "SELECT id, document_ids FROM concepts"
        ).fetchall()

        for row in rows:
            try:
                doc_ids: list[str] = json.loads(row['document_ids'])
            except (json.JSONDecodeError, TypeError):
                doc_ids = []
            if document_id in doc_ids:
                return  # concept already registered — nothing to do

        # Create a new concept
        concept_id = str(uuid.uuid4())
        conn.execute(
            """
            INSERT INTO concepts (id, name, document_ids)
            VALUES (?, ?, ?)
            """,
            (concept_id, concept_name, json.dumps([document_id])),
        )
        logger.info(
            "Created concept '%s' (id=%s) for document '%s'.",
            concept_name, concept_id, document_id,
        )


def _cascade_delete_concepts(conn: Any, document_id: str) -> int:
    """
    Remove *document_id* from every concept's document_ids array.
    Delete concepts whose array becomes empty after removal.
    Returns number of concepts deleted.
    """
    rows = conn.execute(
        "SELECT id, document_ids FROM concepts"
    ).fetchall()

    deleted = 0
    for row in rows:
        try:
            doc_ids: list[str] = json.loads(row['document_ids'])
        except (json.JSONDecodeError, TypeError):
            doc_ids = []

        if document_id not in doc_ids:
            continue

        doc_ids.remove(document_id)

        if not doc_ids:
            # No documents left → delete concept (cascade removes quiz_results)
            conn.execute("DELETE FROM concepts WHERE id = ?", (row['id'],))
            logger.info(
                "Deleted orphan concept '%s' (no documents remaining).", row['id']
            )
            deleted += 1
        else:
            # Update the array
            conn.execute(
                "UPDATE concepts SET document_ids = ?, updated_at = CURRENT_TIMESTAMP "
                "WHERE id = ?",
                (json.dumps(doc_ids), row['id']),
            )

    return deleted


# ═════════════════════════════════════════════════════════════════════════════
# Route helpers
# ═════════════════════════════════════════════════════════════════════════════

def _row_to_dict(row: Any) -> dict:
    """Convert a sqlite3.Row to a plain dict."""
    d = dict(row)
    for k, v in d.items():
        if hasattr(v, "isoformat"):
            d[k] = v.isoformat()
    return d


def _get_document_or_404(document_id: str) -> dict:
    with db_session() as conn:
        row = conn.execute(
            "SELECT * FROM documents WHERE id = ?", (document_id,)
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail=f"Document '{document_id}' not found.")
    return _row_to_dict(row)


# ═════════════════════════════════════════════════════════════════════════════
# Routes
# ═════════════════════════════════════════════════════════════════════════════

# ── POST /upload ───────────────────────────────────────────────────────────────

@router.post(
    "/documents/upload",
    summary="Upload a document",
    description=(
        "Upload a PDF or TXT file (max 20 MB). "
        "Files ≤ 5 MB are processed synchronously. "
        "Larger files are processed in the background and a task_id is returned."
    ),
    status_code=201,
)
async def upload_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(..., description="PDF or TXT file to upload"),
) -> JSONResponse:

    # ── Validate file extension ────────────────────────────────────────────────
    original_filename = file.filename or "upload"
    ext = Path(original_filename).suffix.lower()
    if ext not in _ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{ext}'. Allowed: .pdf, .txt",
        )

    # ── Read file bytes ────────────────────────────────────────────────────────
    content = await file.read()
    size_bytes = len(content)

    if size_bytes == 0:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    if size_bytes > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail=(
                f"File too large ({size_bytes / 1_048_576:.1f} MB). "
                f"Maximum allowed: {MAX_UPLOAD_BYTES // 1_048_576} MB."
            ),
        )

    # ── Persist file ───────────────────────────────────────────────────────────
    document_id = str(uuid.uuid4())
    doc_dir     = DATA_DIR / "documents" / document_id
    doc_dir.mkdir(parents=True, exist_ok=True)
    file_path   = doc_dir / original_filename
    file_path.write_bytes(content)

    # ── Insert document record ─────────────────────────────────────────────────
    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO documents (id, filename, file_type, size_bytes, status)
            VALUES (?, ?, ?, ?, 'pending')
            """,
            (document_id, original_filename, ext.lstrip('.'), size_bytes),
        )

    # ── Decide sync vs background ──────────────────────────────────────────────
    is_small = size_bytes <= SMALL_FILE_BYTES

    if is_small:
        # ── Synchronous processing ─────────────────────────────────────────────
        try:
            _process_document(
                document_id=document_id,
                file_path=file_path,
                filename=original_filename,
                task_id=None,
            )
        except Exception as exc:
            # Pipeline already sets status='failed' internally; just surface it.
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        doc = _get_document_or_404(document_id)
        return JSONResponse(
            status_code=201,
            content={"document": doc, "task_id": None, "async": False},
        )

    else:
        # ── Background processing ──────────────────────────────────────────────
        task_id = str(uuid.uuid4())
        with db_session() as conn:
            conn.execute(
                """
                INSERT INTO tasks (id, type, status, progress, document_id)
                VALUES (?, 'embed', 'pending', 0.0, ?)
                """,
                (task_id, document_id),
            )
        register_task_event(task_id)

        background_tasks.add_task(
            _process_document,
            document_id=document_id,
            file_path=file_path,
            filename=original_filename,
            task_id=task_id,
        )

        doc = _get_document_or_404(document_id)
        return JSONResponse(
            status_code=201,
            content={"document": doc, "task_id": task_id, "async": True},
        )


# ── GET /documents ─────────────────────────────────────────────────────────────

@router.get(
    "/documents",
    summary="List all documents",
)
async def list_documents(
    limit:  int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0,  ge=0),
) -> JSONResponse:

    with db_session() as conn:
        total = conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
        rows  = conn.execute(
            "SELECT * FROM documents ORDER BY created_at DESC LIMIT ? OFFSET ?",
            (limit, offset),
        ).fetchall()

    return JSONResponse(content={
        "total":  total,
        "limit":  limit,
        "offset": offset,
        "items":  [_row_to_dict(r) for r in rows],
    })


# ── GET /documents/{document_id} ───────────────────────────────────────────────

@router.get(
    "/documents/{document_id}",
    summary="Get a single document",
)
async def get_document(document_id: str = APIPath(..., pattern=r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")) -> JSONResponse:
    doc = _get_document_or_404(document_id)
    return JSONResponse(content={"document": doc})


# ── DELETE /documents/{document_id} ───────────────────────────────────────────

@router.delete(
    "/documents/{document_id}",
    summary="Delete a document and its associated data",
    description=(
        "Removes the document record, all Chroma vector chunks, "
        "and any concepts that no longer belong to any other document. "
        "Also cancels any pending/running tasks for this document."
    ),
    status_code=200,
)
async def delete_document(document_id: str = APIPath(..., pattern=r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")) -> JSONResponse:

    # Verify the document exists
    _get_document_or_404(document_id)

    # ── 1. Remove vectors from ChromaDB ───────────────────────────────────────
    try:
        deleted_chunks = VectorStore.get().delete_by_document(document_id)
    except Exception as exc:
        logger.error("Chroma delete failed for '%s': %s", document_id, exc)
        # Non-fatal — continue with DB cleanup
        deleted_chunks = 0

    # ── 2. Delete file from disk ───────────────────────────────────────────────
    doc_dir = DATA_DIR / "documents" / document_id
    if doc_dir.exists():
        try:
            import shutil
            shutil.rmtree(doc_dir)
            logger.info("Deleted file directory '%s'.", doc_dir)
        except Exception as exc:
            logger.warning("Could not remove '%s': %s", doc_dir, exc)

    # ── 3. Update SQLite (concepts cascade, document delete) ──────────────────
    with db_session() as conn:
        # Cancel any pending/running tasks for this document
        conn.execute(
            """
            UPDATE tasks
               SET status = 'cancelled', updated_at = CURRENT_TIMESTAMP
             WHERE document_id = ? AND status IN ('pending', 'running')
            """,
            (document_id,),
        )

        # Concept cascade: remove document from concept.document_ids
        # and delete orphan concepts.
        conn.execute("SAVEPOINT before_cascade")
        try:
            deleted_concepts = _cascade_delete_concepts(conn, document_id)
            conn.execute("RELEASE SAVEPOINT before_cascade")
        except Exception as e:
            conn.execute("ROLLBACK TO SAVEPOINT before_cascade")
            logger.error(f"Error during concept cascade delete, rolled back: {e}")
            raise e

        # Delete the document record itself
        conn.execute("DELETE FROM documents WHERE id = ?", (document_id,))

    logger.info(
        "Deleted document '%s': %d Chroma chunks, %d orphan concept(s) removed.",
        document_id, deleted_chunks, deleted_concepts,
    )

    # ── 4. Flush quiz cache for this document ───────────────────────────────
    try:
        from services.quiz_cache import get_quiz_cache
        get_quiz_cache().flush(document_id)
    except Exception:
        pass

    return JSONResponse(content={
        "message":          f"Document '{document_id}' deleted successfully.",
        "deleted_chunks":   deleted_chunks,
        "deleted_concepts": deleted_concepts,
    })


# ── GET /status/{task_id} ─────────────────────────────────────────────────────

@router.get(
    "/status/{task_id}",
    summary="Check background task status",
    description=(
        "Poll this endpoint after uploading a large file (> 5 MB). "
        "Returns the current task status and progress (0-100)."
    ),
)
async def get_task_status(task_id: str) -> JSONResponse:
    with db_session() as conn:
        row = conn.execute(
            "SELECT * FROM tasks WHERE id = ?", (task_id,)
        ).fetchone()

    if row is None:
        raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found.")

    task = _row_to_dict(row)

    # Parse result JSON if present
    if task.get('result'):
        try:
            task['result'] = json.loads(task['result'])
        except (json.JSONDecodeError, TypeError):
            pass

    return JSONResponse(content={"task": task})
