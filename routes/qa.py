"""
routes/qa.py — EduMind OS v3.7

POST /qa
  Body  : QARequest  (question, document_id?, top_k?, session_id?)
  200   : QAResponse (answer, sources, cached, session_id)

GET /qa/sessions
GET /qa/sessions/{session_id}
DELETE /qa/sessions/{session_id}
"""

from __future__ import annotations

import logging
import uuid
import json
import sqlite3

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse

from models import QARequest, QAResponse, QASessionListOut, QASessionOut, QAMessageOut, QASource
from database import db_session
from services.circuit_breaker import CircuitOpenError
from services.rag import answer as rag_answer

logger = logging.getLogger(__name__)
router = APIRouter(tags=["q&a"])


@router.get("/qa/sessions", response_model=QASessionListOut)
def list_sessions():
    """Get all Q&A sessions, newest first."""
    with db_session() as conn:
        rows = conn.execute("SELECT * FROM qa_sessions ORDER BY updated_at DESC").fetchall()
        items = []
        for row in rows:
            items.append(QASessionOut.model_validate(dict(row)))
        return {"items": items}


@router.get("/qa/sessions/{session_id}", response_model=list[QAMessageOut])
def get_session_messages(session_id: str):
    """Get all messages for a specific session, oldest first."""
    with db_session() as conn:
        row = conn.execute("SELECT id FROM qa_sessions WHERE id = ?", (session_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Session not found")
        
        rows = conn.execute("SELECT * FROM qa_messages WHERE session_id = ? ORDER BY created_at ASC", (session_id,)).fetchall()
        messages = []
        for r in rows:
            sources = []
            if r["sources"]:
                try:
                    sources_dict = json.loads(r["sources"])
                    sources = [QASource(**s) for s in sources_dict]
                except Exception:
                    pass
            messages.append(QAMessageOut(
                id=r["id"],
                session_id=r["session_id"],
                role=r["role"],
                content=r["content"],
                sources=sources,
                created_at=r["created_at"]
            ))
        return messages


@router.delete("/qa/sessions/{session_id}")
def delete_session(session_id: str):
    """Delete a session and all its messages."""
    with db_session() as conn:
        conn.execute("DELETE FROM qa_sessions WHERE id = ?", (session_id,))
    return {"message": "Session deleted"}


@router.post(
    "/qa",
    response_model=QAResponse,
    summary="Ask a question about your documents (RAG)",
)
async def qa_endpoint(request: QARequest) -> QAResponse:
    session_id = request.session_id
    history_for_rag = []

    with db_session() as conn:
        if not session_id:
            # Create a new session
            session_id = str(uuid.uuid4())
            title = request.question[:30] + ("..." if len(request.question) > 30 else "")
            conn.execute("INSERT INTO qa_sessions (id, title) VALUES (?, ?)", (session_id, title))
        else:
            # Fetch recent history for this session (last 6 messages)
            rows = conn.execute(
                "SELECT role, content FROM qa_messages WHERE session_id = ? ORDER BY created_at DESC LIMIT 6",
                (session_id,)
            ).fetchall()
            history_for_rag = [{"role": r["role"], "content": r["content"]} for r in reversed(rows)]
            conn.execute("UPDATE qa_sessions SET updated_at = CURRENT_TIMESTAMP WHERE id = ?", (session_id,))

        # Save user message
        user_msg_id = str(uuid.uuid4())
        conn.execute(
            "INSERT INTO qa_messages (id, session_id, role, content, sources) VALUES (?, ?, 'user', ?, ?)",
            (user_msg_id, session_id, request.question, None)
        )

    try:
        response = await rag_answer(
            question=request.question,
            document_id=request.document_id,
            top_k=request.top_k,
            chat_history=history_for_rag if history_for_rag else None
        )
        
        # Save assistant message
        with db_session() as conn:
            asst_msg_id = str(uuid.uuid4())
            sources_json = json.dumps([s.model_dump() for s in response.sources]) if response.sources else None
            conn.execute(
                "INSERT INTO qa_messages (id, session_id, role, content, sources) VALUES (?, ?, 'assistant', ?, ?)",
                (asst_msg_id, session_id, response.answer, sources_json)
            )

        response.session_id = session_id
        return response

    except CircuitOpenError as exc:
        logger.warning("Q&A blocked by circuit breaker: %s", exc)
        raise HTTPException(status_code=503, detail="LLM temporarily unavailable, please try again later.")
    except ValueError as exc:
        logger.warning("Q&A value error: %s", exc)
        raise HTTPException(status_code=422, detail=str(exc))
    except sqlite3.IntegrityError as exc:
        logger.warning("Session was likely deleted during Q&A processing. Skipping DB insert. Error: %s", exc)
        return response
    except Exception as exc:
        logger.exception("Q&A unexpected error: %s", exc)
        raise HTTPException(status_code=500, detail=f"An unexpected error occurred: {type(exc).__name__}")
