"""
database.py — EduMind OS v3.7
SQLite schema + connection helpers (sync, using standard library sqlite3).

Tables
------
  documents    — uploaded documents metadata
  concepts     — SM-2 concepts extracted from documents
  tasks        — background task tracking & persistence
  quiz_results — per-answer quiz history (for chart + streak)
"""

import sqlite3
import logging
from pathlib import Path
from contextlib import contextmanager

from config import SQLITE_PATH

logger = logging.getLogger(__name__)


# ── DDL ───────────────────────────────────────────────────────────────────────

DDL = """
-- ── Documents ────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS documents (
    id           TEXT PRIMARY KEY,
    filename     TEXT NOT NULL,
    file_type    TEXT NOT NULL,           -- 'pdf' | 'txt'
    size_bytes   INTEGER NOT NULL,
    page_count   INTEGER DEFAULT 0,
    chunk_count  INTEGER DEFAULT 0,
    status       TEXT NOT NULL DEFAULT 'pending',
                                          -- pending | processing | ready | failed
    error_msg    TEXT,
    created_at   DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at   DATETIME DEFAULT CURRENT_TIMESTAMP
);

-- ── Concepts (SM-2 nodes) ────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS concepts (
    id             TEXT PRIMARY KEY,
    name           TEXT NOT NULL,
    document_ids   TEXT NOT NULL DEFAULT '[]',  -- JSON array of document ids
    -- SM-2 parameters
    easiness       REAL NOT NULL DEFAULT 2.5,
    interval_days  INTEGER NOT NULL DEFAULT 1,
    repetitions    INTEGER NOT NULL DEFAULT 0,
    next_review    DATE NOT NULL DEFAULT (date('now')),
    last_review    DATETIME,
    created_at     DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at     DATETIME DEFAULT CURRENT_TIMESTAMP
);

-- ── Background Tasks ─────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS tasks (
    id             TEXT PRIMARY KEY,
    type           TEXT NOT NULL,         -- 'embed' | 'quiz' | 'export'
    status         TEXT NOT NULL DEFAULT 'pending',
                                          -- pending | running | completed | failed | cancelled
    progress       REAL NOT NULL DEFAULT 0.0,  -- 0.0 – 100.0
    error_message  TEXT,
    result         TEXT,                  -- JSON blob with task output
    document_id    TEXT,                  -- optional reference
    created_at     DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at     DATETIME DEFAULT CURRENT_TIMESTAMP
);

-- ── Quiz Results ─────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS quiz_results (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    concept_id  TEXT NOT NULL,
    correct     INTEGER NOT NULL DEFAULT 0,   -- 0 | 1
    timestamp   DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (concept_id) REFERENCES concepts(id) ON DELETE CASCADE
);

-- ── Q&A Sessions ─────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS qa_sessions (
    id             TEXT PRIMARY KEY,
    title          TEXT NOT NULL,
    created_at     DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at     DATETIME DEFAULT CURRENT_TIMESTAMP
);

-- ── Q&A Messages ─────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS qa_messages (
    id             TEXT PRIMARY KEY,
    session_id     TEXT NOT NULL,
    role           TEXT NOT NULL,         -- 'user' | 'assistant'
    content        TEXT NOT NULL,
    sources        TEXT,                  -- JSON string of sources
    created_at     DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (session_id) REFERENCES qa_sessions(id) ON DELETE CASCADE
);

-- ── Indices for common query patterns ───────────────────────────────────────
CREATE INDEX IF NOT EXISTS idx_tasks_status        ON tasks (status);
CREATE INDEX IF NOT EXISTS idx_tasks_document_id   ON tasks (document_id);
CREATE INDEX IF NOT EXISTS idx_concepts_next_review ON concepts (next_review);
CREATE INDEX IF NOT EXISTS idx_quiz_results_ts     ON quiz_results (timestamp);
CREATE INDEX IF NOT EXISTS idx_quiz_results_concept ON quiz_results (concept_id);
CREATE INDEX IF NOT EXISTS idx_qa_messages_session ON qa_messages (session_id);
"""


def get_connection() -> sqlite3.Connection:
    """Return a new SQLite connection with WAL mode and foreign-key support."""
    conn = sqlite3.connect(
        str(SQLITE_PATH),
        detect_types=sqlite3.PARSE_DECLTYPES | sqlite3.PARSE_COLNAMES,
    )
    conn.row_factory = sqlite3.Row          # column-name access
    conn.execute("PRAGMA journal_mode=WAL") # safe concurrent reads
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=5000")  # ms to wait on locked DB
    return conn


@contextmanager
def db_session():
    """Context manager that yields a connection and auto-commits/rolls back."""
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    """
    Create all tables (idempotent).
    Called once at application startup.
    """
    logger.info("Initialising SQLite database at %s", SQLITE_PATH)
    with db_session() as conn:
        conn.executescript(DDL)
    logger.info("Database ready.")



