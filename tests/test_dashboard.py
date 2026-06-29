import pytest
from datetime import date, timedelta
from routes.dashboard import _calculate_streak

class MockConnection:
    def __init__(self, rows):
        self._rows = rows
        
    def execute(self, query):
        class MockCursor:
            def __init__(self, rows):
                self.rows = rows
            def fetchall(self):
                return self.rows
        return MockCursor(self._rows)

def test_streak_continuous_not_played_today():
    today = date.today()
    rows = [
        {"quiz_date": (today - timedelta(days=1)).isoformat()},
        {"quiz_date": (today - timedelta(days=2)).isoformat()},
        {"quiz_date": (today - timedelta(days=3)).isoformat()},
    ]
    conn = MockConnection(rows)
    assert _calculate_streak(conn) == 3

def test_streak_continuous_played_today():
    today = date.today()
    rows = [
        {"quiz_date": today.isoformat()},
        {"quiz_date": (today - timedelta(days=1)).isoformat()},
        {"quiz_date": (today - timedelta(days=2)).isoformat()},
    ]
    conn = MockConnection(rows)
    assert _calculate_streak(conn) == 3

def test_streak_gap():
    today = date.today()
    rows = [
        {"quiz_date": today.isoformat()},
        {"quiz_date": (today - timedelta(days=2)).isoformat()},
    ]
    conn = MockConnection(rows)
    assert _calculate_streak(conn) == 1

def test_streak_gap_past():
    today = date.today()
    rows = [
        {"quiz_date": (today - timedelta(days=1)).isoformat()},
        {"quiz_date": (today - timedelta(days=3)).isoformat()},
        {"quiz_date": (today - timedelta(days=4)).isoformat()},
    ]
    conn = MockConnection(rows)
    assert _calculate_streak(conn) == 1

def test_no_quizzes():
    conn = MockConnection([])
    assert _calculate_streak(conn) == 0

def test_missed_both_today_and_yesterday():
    today = date.today()
    rows = [
        {"quiz_date": (today - timedelta(days=2)).isoformat()},
    ]
    conn = MockConnection(rows)
    assert _calculate_streak(conn) == 0
