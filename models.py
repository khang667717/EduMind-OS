"""
models.py — EduMind OS v3.7
Pydantic v2 schemas for request/response validation and serialisation.
"""

from __future__ import annotations

from datetime import date, datetime
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field, ConfigDict


# ── Shared helpers ─────────────────────────────────────────────────────────────

class _Base(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,   # allow building from ORM/sqlite3.Row objects
        populate_by_name=True,
    )


# ── Enums ──────────────────────────────────────────────────────────────────────

class DocumentStatus(str, Enum):
    pending    = "pending"
    processing = "processing"
    ready      = "ready"
    failed     = "failed"


class TaskType(str, Enum):
    embed  = "embed"
    quiz   = "quiz"
    export = "export"


class TaskStatus(str, Enum):
    pending   = "pending"
    running   = "running"
    completed = "completed"
    failed    = "failed"
    cancelled = "cancelled"


# ── Document ───────────────────────────────────────────────────────────────────

class DocumentOut(_Base):
    id:          str
    filename:    str
    file_type:   str
    size_bytes:  int
    page_count:  int
    chunk_count: int
    status:      DocumentStatus
    error_msg:   Optional[str] = None
    created_at:  Optional[datetime] = None
    updated_at:  Optional[datetime] = None


# ── Concept / SM-2 ─────────────────────────────────────────────────────────────

class ConceptOut(_Base):
    id:             str
    name:           str
    document_ids:   list[str] = Field(default_factory=list)
    easiness:       float
    interval_days:  int
    repetitions:    int
    next_review:    Optional[date] = None
    last_review:    Optional[datetime] = None
    pending_quizzes: int = 0
    created_at:     Optional[datetime] = None
    updated_at:     Optional[datetime] = None


class SM2ReviewIn(_Base):
    """Payload for submitting a review answer (grade 0-5, SM-2 scale)."""
    concept_id: str
    grade:      int = Field(..., ge=0, le=5, description="SM-2 quality rating 0-5")
    correct:    bool


# ── Tasks ──────────────────────────────────────────────────────────────────────

class TaskOut(_Base):
    id:            str
    type:          TaskType
    status:        TaskStatus
    progress:      float = 0.0
    error_message: Optional[str] = None
    result:        Optional[Any] = None
    document_id:   Optional[str] = None
    created_at:    Optional[datetime] = None
    updated_at:    Optional[datetime] = None


class TaskListOut(_Base):
    total:  int
    limit:  int
    offset: int
    items:  list[TaskOut]


# ── Quiz ───────────────────────────────────────────────────────────────────────

class QuizOption(_Base):
    key:     str          # 'A' | 'B' | 'C' | 'D'
    text:    str
    correct: bool = False


class QuizQuestion(_Base):
    question:    str
    options:     list[QuizOption] = Field(..., min_length=4, max_length=4)
    explanation: str
    concept_id:  Optional[str] = None
    source_page: Optional[int] = None


class QuizResultIn(_Base):
    concept_id: str
    correct:    bool


# ── Q&A ────────────────────────────────────────────────────────────────────────

class QARequest(_Base):
    question:    str = Field(..., min_length=1)
    document_id: Optional[str] = None   # scope search to one document
    top_k:       int = Field(default=15, ge=1, le=30)
    session_id:  Optional[str] = None


class QASource(_Base):
    document_id: str
    filename:    str
    page:        Optional[int] = None
    snippet:     str


class QAResponse(_Base):
    answer:     str
    sources:    list[QASource] = Field(default_factory=list)
    cached:     bool = False
    session_id: Optional[str] = None


class QAMessageOut(_Base):
    id:         str
    session_id: str
    role:       str
    content:    str
    sources:    Optional[list[QASource]] = None
    created_at: Optional[datetime] = None


class QASessionOut(_Base):
    id:         str
    title:      str
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class QASessionListOut(_Base):
    items: list[QASessionOut]


# ── Health ─────────────────────────────────────────────────────────────────────

class HealthResponse(_Base):
    status:       str        # 'ok' | 'degraded' | 'offline'
    chroma:       bool
    ollama:       bool
    active_tasks: int
    version:      str = "3.7.0"


# ── Generic responses ──────────────────────────────────────────────────────────

class MessageResponse(_Base):
    message: str


class ErrorResponse(_Base):
    detail: str
