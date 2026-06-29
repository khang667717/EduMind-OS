"""
routes/dashboard.py — EduMind OS v3.7
Dashboard statistics endpoint.
"""

from __future__ import annotations

import logging
from datetime import date, timedelta

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from database import db_session

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/dashboard", tags=["dashboard"])


def _calculate_streak(conn) -> int:
    """Calculate current consecutive daily streak of taking quizzes."""
    rows = conn.execute(
        """
        SELECT DISTINCT DATE(timestamp, 'localtime') as quiz_date
          FROM quiz_results
         ORDER BY quiz_date DESC
        """
    ).fetchall()

    if not rows:
        return 0

    streak = 0
    expected_date = date.today()

    for row in rows:
        quiz_date_str = row["quiz_date"]
        try:
            quiz_date = date.fromisoformat(quiz_date_str)
        except ValueError:
            continue

        if streak == 0 and quiz_date == expected_date - timedelta(days=1):
            # User hasn't played today, but played yesterday. Start the streak.
            streak += 1
            expected_date = quiz_date - timedelta(days=1)
        elif quiz_date == expected_date:
            streak += 1
            expected_date = quiz_date - timedelta(days=1)
        else:
            # Missing a day, streak is broken
            break

    return streak


@router.get(
    "/stats",
    summary="Get dashboard statistics",
    description="Returns streak, total documents, total quizzes, and average score over the last 7 days.",
)
async def get_dashboard_stats() -> JSONResponse:
    with db_session() as conn:
        # Total documents
        total_documents = conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0]

        # Total quizzes
        total_quizzes = conn.execute("SELECT COUNT(*) FROM quiz_results").fetchone()[0]

        # Avg score 7 days & Historical chart data
        seven_days_ago = (date.today() - timedelta(days=6))
        
        # Initialize 7 days array with 0
        chart_data = []
        for d in range(7):
            day = seven_days_ago + timedelta(days=d)
            chart_data.append({"date": day.isoformat(), "score": 0.0, "count": 0})
            
        rows_7d = conn.execute(
            """
            SELECT DATE(timestamp, 'localtime') as q_date, correct
              FROM quiz_results
             WHERE timestamp >= ?
            """,
            (seven_days_ago.isoformat(),),
        ).fetchall()
        
        total_correct = 0
        total_answered = 0
        
        for r in rows_7d:
            q_date = r["q_date"]
            total_correct += r["correct"]
            total_answered += 1
            for item in chart_data:
                if item["date"] == q_date:
                    item["score"] += r["correct"]
                    item["count"] += 1
                    break
                    
        # Calculate percentage for each day
        chart_values = []
        for item in chart_data:
            if item["count"] > 0:
                chart_values.append(round((item["score"] / item["count"]) * 100, 1))
            else:
                chart_values.append(0.0)

        avg_score = (total_correct / total_answered) if total_answered > 0 else 0.0

        # Streak
        streak = _calculate_streak(conn)

    return JSONResponse(content={
        "total_documents": total_documents,
        "total_quizzes": total_quizzes,
        "avg_score_7_days": round(avg_score * 100, 1),
        "streak_days": streak,
        "chart_data": chart_values,
        "chart_labels": [d["date"][5:] for d in chart_data] # MM-DD
    })
