"""
routes/health.py — EduMind OS v3.7

GET /health
  Returns a JSON object with live status of ChromaDB, Ollama, circuit breaker,
  plus active task count from SQLite.

  Response shape (models.HealthResponse):
    {
      "status":          "ok" | "degraded" | "offline",
      "chroma":          true | false,
      "ollama":          true | false,
      "active_tasks":    <int>,
      "circuit_breaker": { state, failure_count, retry_in, ... },
      "version":         "3.7.0"
    }
"""

import logging

import httpx
from fastapi import APIRouter
from fastapi.responses import JSONResponse

from config import OLLAMA_BASE_URL, CHROMA_PERSIST_DIR, CHROMA_COLLECTION
from database import db_session
from models import HealthResponse

logger = logging.getLogger(__name__)
router = APIRouter(tags=["system"])


async def _check_ollama() -> bool:
    """Ping Ollama API. Returns True if reachable."""
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(f"{OLLAMA_BASE_URL}/api/tags")
            return resp.status_code == 200
    except Exception as exc:
        logger.debug("Ollama health-check failed: %s", exc)
        return False


def _check_chroma() -> bool:
    """Attempt to open the Chroma collection. Returns True on success."""
    try:
        import chromadb
        client = chromadb.PersistentClient(path=CHROMA_PERSIST_DIR)
        client.get_or_create_collection(CHROMA_COLLECTION)
        return True
    except Exception as exc:
        logger.debug("Chroma health-check failed: %s", exc)
        return False


def _count_active_tasks() -> int:
    """Count tasks with status 'pending' or 'running'."""
    try:
        with db_session() as conn:
            row = conn.execute(
                "SELECT COUNT(*) FROM tasks WHERE status IN ('pending', 'running')"
            ).fetchone()
            return row[0] if row else 0
    except Exception as exc:
        logger.debug("DB active-task count failed: %s", exc)
        return -1


@router.get(
    "/health",
    summary="Health check",
    description=(
        "Returns live status of ChromaDB, Ollama, circuit breaker state, "
        "and the number of currently active background tasks."
    ),
)
async def health_check() -> JSONResponse:
    chroma_ok    = _check_chroma()
    ollama_ok    = await _check_ollama()
    active_tasks = _count_active_tasks()

    if chroma_ok and ollama_ok:
        status = "ok"
    elif not chroma_ok and not ollama_ok:
        status = "offline"
    else:
        status = "degraded"

    # Circuit breaker status (imported lazily to avoid circular issues)
    cb_status: dict = {}
    try:
        from services.circuit_breaker import get_ollama_breaker
        cb_status = get_ollama_breaker().status_dict()
    except Exception:
        pass

    return JSONResponse(content={
        "status":          status,
        "chroma":          chroma_ok,
        "ollama":          ollama_ok,
        "active_tasks":    active_tasks,
        "circuit_breaker": cb_status,
        "version":         "3.7.0",
    })
