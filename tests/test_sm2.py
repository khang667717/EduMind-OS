"""
tests/test_sm2.py — Unit tests for SM-2 spaced repetition algorithm.
"""

from datetime import date, timedelta
import pytest
from services.sm2 import calculate_sm2, grade_from_correct, update_concept_sm2
from database import db_session


class TestSM2Core:
    def test_first_correct_grade_4(self):
        """First correct recall (grade 4) → interval 1 day, repetitions=1."""
        result = calculate_sm2(easiness=2.5, interval_days=1, repetitions=0, grade=4)
        assert result.easiness == 2.5
        assert result.repetitions == 1
        assert result.interval_days == 1
        assert result.next_review == date.today() + timedelta(days=1)

    def test_second_correct_grade_5(self):
        """Second correct recall with perfect grade → interval 6 days."""
        result = calculate_sm2(easiness=2.5, interval_days=1, repetitions=1, grade=5)
        assert result.repetitions == 2
        assert result.interval_days == 6
        # EF should increase: EF' = 2.5 + 0.1 - (5-5)*(0.08+0.02) = 2.6
        assert result.easiness == 2.6

    def test_third_correct_grade_3(self):
        """Third correct recall with difficulty → interval = round(prev_interval * EF)."""
        # After second correct, interval=6, easiness=2.6, repetitions=2
        result = calculate_sm2(easiness=2.6, interval_days=6, repetitions=2, grade=3)
        assert result.repetitions == 3
        # interval = ceil(6 * 2.6) = ceil(15.6) = 16
        assert result.interval_days == 16
        # EF should decrease a bit: EF' = 2.6 + 0.1 - (5-3)*(0.08+0.02*2) = 2.7 - 2*0.12 = 2.46
        assert result.easiness == 2.46

    def test_fail_reset(self):
        """Failed recall (grade 1) → reset repetitions, interval=1, EF decreases."""
        result = calculate_sm2(easiness=2.5, interval_days=6, repetitions=2, grade=1)
        assert result.repetitions == 0
        assert result.interval_days == 1
        assert result.easiness < 2.5
        assert result.easiness >= 1.3

    def test_grade_mapping(self):
        assert grade_from_correct(True) == 4
        assert grade_from_correct(False) == 1

    def test_invalid_grade_clamp(self):
        result = calculate_sm2(2.5, 1, 0, grade=10)
        assert result.easiness == 2.6  # grade clamped to 5 -> EF increases by 0.1
        result = calculate_sm2(2.5, 1, 0, grade=-5)
        assert result.easiness == 1.7  # grade clamped to 0 -> EF decreases to 1.7

    def test_min_easiness(self):
        """EF should not go below 1.3."""
        result = calculate_sm2(1.3, 1, 0, grade=0)
        assert result.easiness == 1.3
        result = calculate_sm2(1.3, 1, 0, grade=1)
        assert result.easiness == 1.3


class TestSM2Database:
    @pytest.fixture
    def sample_concept_id(self):
        from database import db_session
        import uuid
        concept_id = str(uuid.uuid4())
        with db_session() as conn:
            conn.execute(
                "INSERT INTO concepts (id, name, document_ids, easiness, interval_days, repetitions, next_review) "
                "VALUES (?, ?, ?, ?, ?, ?, date('now'))",
                (concept_id, "Test Concept", "[]", 2.5, 1, 0)
            )
        yield concept_id
        # Cleanup
        with db_session() as conn:
            conn.execute("DELETE FROM concepts WHERE id = ?", (concept_id,))

    def test_update_concept_sm2_success(self, sample_concept_id):
        result = update_concept_sm2(sample_concept_id, grade=4)
        assert result is not None
        assert result.repetitions == 1
        assert result.interval_days == 1

        # Verify database updated
        from database import db_session
        with db_session() as conn:
            row = conn.execute("SELECT repetitions, interval_days FROM concepts WHERE id = ?", (sample_concept_id,)).fetchone()
            assert row["repetitions"] == 1
            assert row["interval_days"] == 1

    def test_update_concept_not_found(self):
        result = update_concept_sm2("non-existent-id", grade=4)
        assert result is None

    def test_quiz_result_inserted(self, sample_concept_id):
        update_concept_sm2(sample_concept_id, grade=4)
        from database import db_session
        with db_session() as conn:
            row = conn.execute("SELECT correct FROM quiz_results WHERE concept_id = ?", (sample_concept_id,)).fetchone()
            assert row is not None
            assert row["correct"] == 1  # grade >=3 => correct=1
