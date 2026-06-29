"""
routes/quiz.py — EduMind OS v3.7

Endpoints
---------
  POST /quiz/generate   Generate quiz questions for a document or concept
  POST /quiz/answer     Submit an answer, update SM-2, record quiz_result
  GET  /quiz/cache      Quiz cache statistics
  DELETE /quiz/cache    Flush the entire quiz cache
"""

from __future__ import annotations

import logging
from typing import Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from models import QuizQuestion
from services.circuit_breaker import CircuitOpenError
from services.quiz_cache import get_quiz_cache
from services.quiz_generator import generate_quiz
from services.sm2 import grade_from_correct, update_concept_sm2

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/quiz", tags=["quiz"])


# ── Request / response schemas (route-specific, not in models.py) ──────────────

class QuizGenerateRequest(BaseModel):
    document_id:   Optional[str] = Field(
        default=None,
        description="Generate questions from this specific document.",
    )
    concept_id:    Optional[str] = Field(
        default=None,
        description="Resolve document from this concept (used if document_id not given).",
    )
    num_questions: int = Field(
        default=5, ge=1, le=20,
        description="Number of questions to generate (1–20).",
    )
    force_refresh: bool = Field(
        default=False,
        description="If True, bypasses the cache to generate fresh questions.",
    )
    randomize:     Optional[bool] = Field(
        default=None,
        description="If True, shuffles document chunks before generating. Defaults to force_refresh value.",
    )


class QuizAnswerRequest(BaseModel):
    concept_id: str = Field(..., description="UUID of the concept being reviewed.")
    correct:    bool = Field(..., description="Whether the user selected the correct option.")


# ── POST /quiz/generate ────────────────────────────────────────────────────────

@router.post(
    "/generate",
    summary="Generate quiz questions",
    description=(
        "Generate multiple-choice questions (4 options, 1 correct) from a document. "
        "Results are cached for 1 hour and returned immediately on cache hit. "
        "Provide either document_id or concept_id."
    ),
)
async def quiz_generate(request: QuizGenerateRequest) -> JSONResponse:

    if not request.document_id and not request.concept_id:
        raise HTTPException(
            status_code=400,
            detail="Provide either 'document_id' or 'concept_id'.",
        )

    logger.info(
        "Quiz generate: doc=%s  concept=%s  n=%d",
        request.document_id or "<from concept>",
        request.concept_id or "—",
        request.num_questions,
    )

    try:
        questions, from_cache = await generate_quiz(
            document_id=   request.document_id,
            concept_id=    request.concept_id,
            num_questions= request.num_questions,
            force_refresh= request.force_refresh,
            randomize=     request.randomize,
        )
    except CircuitOpenError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except Exception as exc:
        logger.exception("Quiz generation failed: %s", exc)
        raise HTTPException(
            status_code=500,
            detail=f"Quiz generation failed: {type(exc).__name__}",
        )

    return JSONResponse(content={
        "questions":    [q.model_dump() for q in questions],
        "count":        len(questions),
        "from_cache":   from_cache,
        "concept_id":   request.concept_id,
        "document_id":  request.document_id,
    })


# ── POST /quiz/answer ──────────────────────────────────────────────────────────

@router.post(
    "/answer",
    summary="Submit a quiz answer and update SM-2",
    description=(
        "Record whether the user answered correctly. "
        "Maps correct=True → SM-2 grade 4, correct=False → grade 1. "
        "Updates the concept's easiness factor, interval, and next review date."
    ),
)
async def quiz_answer(request: QuizAnswerRequest) -> JSONResponse:

    grade  = grade_from_correct(request.correct)
    result = update_concept_sm2(request.concept_id, grade)

    if result is None:
        raise HTTPException(
            status_code=404,
            detail=f"Concept '{request.concept_id}' not found.",
        )

    logger.info(
        "Quiz answer: concept=%s  correct=%s  grade=%d  next_review=%s",
        request.concept_id, request.correct, grade, result.next_review,
    )

    return JSONResponse(content={
        "message":  "Answer recorded and SM-2 state updated.",
        "correct":  request.correct,
        "grade":    grade,
        "sm2":      result.to_dict(),
    })


# ── GET /quiz/cache ────────────────────────────────────────────────────────────

@router.get(
    "/cache",
    summary="Quiz cache statistics",
)
async def quiz_cache_stats() -> JSONResponse:
    cache = get_quiz_cache()
    return JSONResponse(content={
        "active_entries": cache.size(),
        "ttl_seconds":    3600,
    })


# ── DELETE /quiz/cache ─────────────────────────────────────────────────────────

@router.delete(
    "/cache",
    summary="Flush the entire quiz cache",
    description="Removes all cached quiz questions. They will be regenerated on next request.",
)
async def quiz_cache_flush() -> JSONResponse:
    flushed = get_quiz_cache().flush()
    return JSONResponse(content={
        "message": f"Quiz cache flushed: {flushed} entry/entries removed.",
        "flushed": flushed,
    })
