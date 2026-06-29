"""
routes/tasks.py — EduMind OS v3.7
Endpoints for managing background tasks.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import JSONResponse

from database import db_session
from services.task_manager import request_cancellation

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/tasks", tags=["tasks"])


def _row_to_dict(row: Any) -> dict:
    return dict(row)


@router.get(
    "",
    summary="List tasks",
    description="Returns all background tasks (paginated).",
)
async def list_tasks(
    limit:  int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0,  ge=0),
) -> JSONResponse:

    with db_session() as conn:
        total = conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
        rows  = conn.execute(
            "SELECT * FROM tasks ORDER BY created_at DESC LIMIT ? OFFSET ?",
            (limit, offset),
        ).fetchall()

    return JSONResponse(content={
        "total":  total,
        "limit":  limit,
        "offset": offset,
        "items":  [_row_to_dict(r) for r in rows],
    })


@router.get(
    "/{task_id}",
    summary="Get task status",
    description="Returns the status of a specific background task.",
)
async def get_task_status(task_id: str) -> JSONResponse:
    with db_session() as conn:
        row = conn.execute(
            "SELECT * FROM tasks WHERE id = ?", (task_id,)
        ).fetchone()

    if row is None:
        raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found.")

    task = _row_to_dict(row)
    import json
    if task.get('result'):
        try:
            task['result'] = json.loads(task['result'])
        except (json.JSONDecodeError, TypeError):
            pass

    return JSONResponse(content={"task": task})


@router.post(
    "/{task_id}/cancel",
    summary="Cancel a task",
    description="Signals a running background task to cancel via asyncio.Event.",
)
async def cancel_task(task_id: str) -> JSONResponse:
    with db_session() as conn:
        row = conn.execute(
            "SELECT status FROM tasks WHERE id = ?", (task_id,)
        ).fetchone()

    if row is None:
        raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found.")
    
    if row["status"] in ("completed", "failed", "cancelled"):
        return JSONResponse(
            status_code=400,
            content={"message": f"Task '{task_id}' is already {row['status']}."},
        )

    was_cancelled = request_cancellation(task_id)

    return JSONResponse(content={
        "message": "Task cancellation requested.",
        "task_id": task_id,
        "cancelled": was_cancelled,
    })
