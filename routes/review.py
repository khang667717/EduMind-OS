"""
routes/review.py — EduMind OS v3.7

Spaced-repetition review management.

Endpoints
---------
  GET  /review/today              Concepts due for review today or overdue
  GET  /concepts                  All concepts (paginated)
  GET  /concepts/{concept_id}     Concept detail with SM-2 params + doc IDs
  POST /concepts/{concept_id}/review  Submit SM-2 review (grade 0-5)

SM-2 context
------------
  - next_review <= today  →  due for review
  - pending_quizzes: count of cached quiz questions for the concept's primary document
  - document_ids: JSON-array column, parsed here into a Python list
"""

from __future__ import annotations

import json
import logging
from datetime import date
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from database import db_session
from models import SM2ReviewIn
from services.quiz_cache import get_quiz_cache
from services.sm2 import grade_from_correct, update_concept_sm2

logger = logging.getLogger(__name__)
router = APIRouter(tags=["review"])


# ── Helpers ────────────────────────────────────────────────────────────────────

def _parse_doc_ids(raw: Any) -> list[str]:
    """Parse the document_ids JSON column into a Python list."""
    if isinstance(raw, list):
        return raw
    try:
        parsed = json.loads(raw or "[]")
        return parsed if isinstance(parsed, list) else []
    except (json.JSONDecodeError, TypeError):
        return []


def _pending_quiz_count(doc_ids: list[str]) -> int:
    """Return number of cached quiz questions for the concept's primary document."""
    if not doc_ids:
        return 0
    cached = get_quiz_cache().get(doc_ids[0])
    return len(cached) if cached else 0


def _concept_row_to_dict(row: Any) -> dict:
    """Convert a sqlite3.Row from the concepts table to a clean dict."""
    d = dict(row)
    for k, v in d.items():
        if hasattr(v, "isoformat"):
            d[k] = v.isoformat()
    doc_ids = _parse_doc_ids(d.get("document_ids"))
    d["document_ids"]    = doc_ids
    d["pending_quizzes"] = _pending_quiz_count(doc_ids)
    return d


def _get_concept_or_404(concept_id: str) -> dict:
    with db_session() as conn:
        row = conn.execute(
            "SELECT * FROM concepts WHERE id = ?", (concept_id,)
        ).fetchone()
    if row is None:
        raise HTTPException(
            status_code=404,
            detail=f"Concept '{concept_id}' not found.",
        )
    return _concept_row_to_dict(row)


# ── GET /review/today ──────────────────────────────────────────────────────────

@router.get(
    "/review/today",
    summary="Concepts due for review today (SM-2)",
    description=(
        "Returns all concepts whose next_review date is today or earlier. "
        "Sorted ascending by next_review (most overdue first). "
        "Each concept includes its SM-2 parameters and pending quiz count."
    ),
)
async def review_today() -> JSONResponse:
    today = date.today().isoformat()

    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT *
              FROM concepts
             WHERE next_review IS NULL
                OR next_review <= ?
             ORDER BY next_review ASC
            """,
            (today,),
        ).fetchall()

    concepts = [_concept_row_to_dict(r) for r in rows]

    logger.info("Review today: %d concept(s) due (date=%s).", len(concepts), today)

    return JSONResponse(content={
        "date":     today,
        "count":    len(concepts),
        "concepts": concepts,
    })


# ── GET /concepts ──────────────────────────────────────────────────────────────

@router.get(
    "/concepts",
    summary="List all concepts",
    description="Returns all concepts with SM-2 state, paginated.",
)
async def list_concepts(
    limit:  int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0,  ge=0),
) -> JSONResponse:

    with db_session() as conn:
        total = conn.execute("SELECT COUNT(*) FROM concepts").fetchone()[0]
        rows  = conn.execute(
            "SELECT * FROM concepts ORDER BY next_review ASC LIMIT ? OFFSET ?",
            (limit, offset),
        ).fetchall()

    return JSONResponse(content={
        "total":    total,
        "limit":    limit,
        "offset":   offset,
        "concepts": [_concept_row_to_dict(r) for r in rows],
    })


# ── GET /concepts/{concept_id} ─────────────────────────────────────────────────

@router.get(
    "/concepts/{concept_id}",
    summary="Get concept details",
    description=(
        "Returns a single concept with its SM-2 parameters "
        "(easiness, interval_days, repetitions, next_review) "
        "and the list of associated document IDs."
    ),
)
async def get_concept(concept_id: str) -> JSONResponse:
    concept = _get_concept_or_404(concept_id)
    return JSONResponse(content={"concept": concept})


# ── POST /concepts/{concept_id}/review ────────────────────────────────────────

class ReviewSubmitRequest(BaseModel):
    grade:   int  = Field(..., ge=0, le=5, description="SM-2 quality rating 0-5.")
    correct: bool = Field(..., description="Whether the recall was correct (grade >= 3).")


@router.post(
    "/concepts/{concept_id}/review",
    summary="Submit an SM-2 review grade",
    description=(
        "Submit a grade (0–5) for manual SM-2 review. "
        "Updates easiness factor, interval, and schedules next_review. "
        "Also records a quiz_result row."
    ),
)
async def submit_review(concept_id: str, body: ReviewSubmitRequest) -> JSONResponse:

    result = update_concept_sm2(concept_id, body.grade)
    if result is None:
        raise HTTPException(
            status_code=404,
            detail=f"Concept '{concept_id}' not found.",
        )

    logger.info(
        "Review submitted: concept=%s  grade=%d  next=%s",
        concept_id, body.grade, result.next_review,
    )

    # Return the full updated concept
    updated = _get_concept_or_404(concept_id)

    return JSONResponse(content={
        "message":  "Review recorded.",
        "grade":    body.grade,
        "sm2":      result.to_dict(),
        "concept":  updated,
    })
