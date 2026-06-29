"""
tests/test_task_manager.py — Unit tests for background task management.
"""

import pytest
import asyncio
from services.task_manager import (
    create_task, update_task_progress, check_cancelled, request_cancellation,
    register_task_event, unregister_task_event, TaskCancelledError
)
from database import db_session, init_db


@pytest.fixture(autouse=True)
def setup_db():
    init_db()
    yield
    with db_session() as conn:
        conn.execute("DELETE FROM tasks")


def test_create_task():
    task_id = create_task("embed", document_id="doc123")
    assert task_id is not None
    with db_session() as conn:
        row = conn.execute("SELECT type, document_id, status FROM tasks WHERE id = ?", (task_id,)).fetchone()
        assert row["type"] == "embed"
        assert row["document_id"] == "doc123"
        assert row["status"] == "pending"


def test_update_task_progress():
    task_id = create_task("embed")
    update_task_progress(task_id, 50.0, status="running")
    with db_session() as conn:
        row = conn.execute("SELECT progress, status FROM tasks WHERE id = ?", (task_id,)).fetchone()
        assert row["progress"] == 50.0
        assert row["status"] == "running"


def test_check_cancelled_no_event():
    task_id = create_task("embed")
    # Should not raise
    check_cancelled(task_id)


def test_check_cancelled_raises():
    task_id = create_task("embed")
    register_task_event(task_id)
    request_cancellation(task_id)
    with pytest.raises(TaskCancelledError):
        check_cancelled(task_id)
    unregister_task_event(task_id)


def test_request_cancellation_updates_db():
    task_id = create_task("embed")
    result = request_cancellation(task_id)
    assert result is True
    with db_session() as conn:
        row = conn.execute("SELECT status FROM tasks WHERE id = ?", (task_id,)).fetchone()
        assert row["status"] == "cancelled"


def test_cancel_already_completed_task():
    task_id = create_task("embed")
    update_task_progress(task_id, 100, status="completed")
    result = request_cancellation(task_id)
    assert result is False