"""
services/task_manager.py — EduMind OS v3.7
Background task registry and cancellation management.
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from typing import Any, Callable, Coroutine, Dict, Optional

from database import db_session

logger = logging.getLogger(__name__)

# Global registry mapping task_id to asyncio.Event for cancellation
_cancellation_events: Dict[str, asyncio.Event] = {}


class TaskCancelledError(Exception):
    """Raised internally when a task detects it has been cancelled."""
    pass


def create_task(task_type: str, document_id: Optional[str] = None) -> str:
    """
    Persist a new task in the database and return its ID.
    Status starts as 'pending'.
    """
    task_id = str(uuid.uuid4())
    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO tasks (id, type, status, progress, document_id)
            VALUES (?, ?, 'pending', 0.0, ?)
            """,
            (task_id, task_type, document_id),
        )
    logger.info("Created background task %s (type=%s)", task_id, task_type)
    return task_id


def update_task_progress(task_id: str, progress: float, status: str = "running", result: Optional[dict] = None) -> None:
    """
    Update a task's progress (0-100) and status.
    If result is provided, it is JSON-serialised.
    """
    cols = []
    vals = []
    
    cols.append("progress = ?")
    vals.append(max(0.0, min(100.0, progress)))
    
    if status:
        cols.append("status = ?")
        vals.append(status)
        
    if result is not None:
        cols.append("result = ?")
        vals.append(json.dumps(result))
        
    cols.append("updated_at = CURRENT_TIMESTAMP")
    
    vals.append(task_id)
    
    with db_session() as conn:
        conn.execute(
            f"UPDATE tasks SET {', '.join(cols)} WHERE id = ?",
            vals,
        )


def check_cancelled(task_id: str) -> None:
    """
    Check if the task has been cancelled via asyncio.Event.
    If cancelled, raises TaskCancelledError.
    Should be called periodically within long-running tasks.
    """
    if not task_id:
        return

    event = _cancellation_events.get(task_id)
    if event and event.is_set():
        raise TaskCancelledError("Task was cancelled by the user.")
        
    # Phase 1 fix: Also check the database status in case event was not registered
    if task_id:
        with db_session() as conn:
            row = conn.execute("SELECT status FROM tasks WHERE id = ?", (task_id,)).fetchone()
            if row and row['status'] == 'cancelled':
                raise TaskCancelledError("Task was cancelled by the user (via DB).")


def mark_task_failed(task_id: str, error_msg: str) -> None:
    with db_session() as conn:
        conn.execute(
            """
            UPDATE tasks
               SET status = 'failed',
                   error_message = ?,
                   updated_at = CURRENT_TIMESTAMP
             WHERE id = ?
            """,
            (error_msg, task_id),
        )


def mark_task_cancelled(task_id: str) -> None:
    with db_session() as conn:
        conn.execute(
            """
            UPDATE tasks
               SET status = 'cancelled',
                   updated_at = CURRENT_TIMESTAMP
             WHERE id = ?
            """,
            (task_id,),
        )


def request_cancellation(task_id: str) -> bool:
    """
    Set the cancellation event for the task.
    Returns True if the task was currently active and signal sent, False otherwise.
    """
    # Always update DB first to be safe
    with db_session() as conn:
        cur = conn.execute(
            """
            UPDATE tasks
               SET status = 'cancelled',
                   updated_at = CURRENT_TIMESTAMP
             WHERE id = ? AND status IN ('pending', 'running')
            """,
            (task_id,),
        )
        db_updated = cur.rowcount > 0

    event = _cancellation_events.get(task_id)
    if event:
        event.set()
        return True
        
    return db_updated


def register_task_event(task_id: str) -> asyncio.Event:
    event = asyncio.Event()
    _cancellation_events[task_id] = event
    return event


def unregister_task_event(task_id: str) -> None:
    _cancellation_events.pop(task_id, None)



