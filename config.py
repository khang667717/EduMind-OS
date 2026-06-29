"""
config.py — EduMind OS v3.7
Centralised configuration. Override any value via environment variables.
"""

import os
from pathlib import Path

# ── Base directories ──────────────────────────────────────────────────────────
BASE_DIR   = Path(__file__).parent
DATA_DIR   = BASE_DIR / "data"
STATIC_DIR = BASE_DIR / "static"
ICONS_DIR  = STATIC_DIR / "icons"

# ── SQLite ────────────────────────────────────────────────────────────────────
if os.getenv("TESTING") == "true":
    SQLITE_PATH = DATA_DIR / "edumind_test.db"
else:
    SQLITE_PATH = DATA_DIR / "edumind.db"

# ── ChromaDB ──────────────────────────────────────────────────────────────────
CHROMA_PERSIST_DIR   = str(DATA_DIR / "chroma")
CHROMA_COLLECTION    = "edu_os"

# ── Embedding model ───────────────────────────────────────────────────────────
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2")

# ── Ollama ────────────────────────────────────────────────────────────────────
OLLAMA_BASE_URL   = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
OLLAMA_MODEL      = os.getenv("OLLAMA_MODEL", "qwen2.5")
OLLAMA_TIMEOUT    = int(os.getenv("OLLAMA_TIMEOUT", "360"))

# ── Circuit-breaker ───────────────────────────────────────────────────────────
CIRCUIT_BREAKER_THRESHOLD = 3          # consecutive failures before tripping
CIRCUIT_BREAKER_RESET_SEC = 120        # seconds before auto-retry

# ── Document pipeline ─────────────────────────────────────────────────────────
MAX_UPLOAD_BYTES       = 45 * 1024 * 1024   # 45 MB
SMALL_FILE_BYTES       = 5  * 1024 * 1024   # 5 MB  → sync processing
MIN_TEXT_LENGTH        = 100                # chars; below → "scanned PDF" error
CHUNK_WORDS              = 400
CHUNK_OVERLAP_SENTENCES  = 3
RAG_MAX_CHUNK_CHARS      = 3000

# ── Quiz cache ────────────────────────────────────────────────────────────────
QUIZ_CACHE_TTL_SECONDS = 3600   # 1 hour

# ── Task pagination ───────────────────────────────────────────────────────────
DEFAULT_TASK_LIMIT = 50

# ── App server ────────────────────────────────────────────────────────────────
APP_HOST = os.getenv("APP_HOST", "0.0.0.0")
APP_PORT  = int(os.getenv("APP_PORT", "8000"))
APP_RELOAD = os.getenv("APP_RELOAD", "true").lower() == "true"
ALLOWED_ORIGINS = os.getenv("ALLOWED_ORIGINS", "http://localhost:8000,http://127.0.0.1:8000").split(",")

# ── Database Whitelists ───────────────────────────────────────────────────────
ALLOWED_DOC_FIELDS = {"filename", "file_type", "size_bytes", "page_count", "chunk_count", "status", "error_msg"}
ALLOWED_TASK_FIELDS = {"type", "status", "progress", "error_message", "result", "document_id"}

# ── Ensure critical directories exist on import ───────────────────────────────
for _dir in (DATA_DIR, STATIC_DIR, ICONS_DIR):
    _dir.mkdir(parents=True, exist_ok=True)
