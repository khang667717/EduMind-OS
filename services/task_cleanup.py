"""
services/task_cleanup.py — EduMind OS v3.7
Startup cleanup logic for background tasks.
"""

from __future__ import annotations

import logging

from database import db_session

logger = logging.getLogger(__name__)


def recover_stranded_tasks() -> int:
    """
    On startup, mark any tasks still in 'pending' or 'running' state as
    'failed' with the message "Server restarted".
    Returns the number of tasks updated.
    """
    msg = "Server restarted"
    with db_session() as conn:
        cur = conn.execute(
            """
            UPDATE tasks
               SET status        = 'failed',
                   error_message = ?,
                   updated_at    = CURRENT_TIMESTAMP
             WHERE status IN ('pending', 'running')
            """,
            (msg,),
        )
        count = cur.rowcount

    if count:
        logger.warning(
            "Recovered %d stranded task(s) → marked as failed.", count
        )
    return count
