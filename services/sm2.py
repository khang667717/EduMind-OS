"""
services/sm2.py — EduMind OS v3.7
SM-2 spaced-repetition algorithm (Wozniak 1987).

Algorithm
---------
  For each recall attempt:
    1. Grade quality q ∈ {0,1,2,3,4,5}
         5 = perfect, 4 = correct with hesitation, 3 = correct with difficulty
         2 = incorrect (easy recall), 1 = incorrect (hard recall), 0 = blackout

    2. Calculate new interval I(n):
         n == 0  → I = 1 day
         n == 1  → I = 6 days
         n  > 1  → I = round( I_prev × EF )

    3. Update easiness factor EF:
         EF' = EF + 0.1 − (5 − q) × (0.08 + (5 − q) × 0.02)
         EF' = max(1.3, EF')

    4. If q < 3 (recall failed):
         Reset  n = 0,  I = 1
         (EF is still updated — SM-2 always adjusts EF)

Correctness mapping (used by routes/quiz.py)
--------------------------------------------
  correct = True  → grade 4  (right answer chosen, some hesitation)
  correct = False → grade 1  (wrong answer; correct answer will be revealed)

This module is pure Python (no FastAPI dependency) and can be unit-tested
in isolation.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Optional

from database import db_session

logger = logging.getLogger(__name__)

# Default SM-2 parameters (per spec / database default)
DEFAULT_EASINESS   = 2.5
DEFAULT_INTERVAL   = 1
DEFAULT_REPETITIONS = 0
MIN_EASINESS       = 1.3    # lower bound guaranteed by algorithm


@dataclass(frozen=True)
class SM2Result:
    """Immutable result of a single SM-2 calculation step."""
    easiness:      float
    interval_days: int
    repetitions:   int
    next_review:   date

    def to_dict(self) -> dict:
        return {
            "easiness":      self.easiness,
            "interval_days": self.interval_days,
            "repetitions":   self.repetitions,
            "next_review":   self.next_review.isoformat(),
        }


# ── Core algorithm ─────────────────────────────────────────────────────────────

def calculate_sm2(
    easiness:      float,
    interval_days: int,
    repetitions:   int,
    grade:         int,
) -> SM2Result:
    """
    Apply one SM-2 step.

    Args:
        easiness:      Current EF (easiness factor).  Default = 2.5, min = 1.3.
        interval_days: Current inter-repetition interval in days.
        repetitions:   Number of consecutive correct repetitions so far.
        grade:         Quality of recall, 0–5.

    Returns:
        SM2Result with updated values and the next review date.
    """
    grade = max(0, min(5, grade))   # clamp to [0, 5]

    # ── Update EF (always, regardless of pass/fail) ────────────────────────────
    new_ef = easiness + 0.1 - (5 - grade) * (0.08 + (5 - grade) * 0.02)
    new_ef = max(MIN_EASINESS, round(new_ef, 4))

    # ── Update interval & repetitions ─────────────────────────────────────────
    if grade < 3:
        # Failed: start over
        new_repetitions = 0
        new_interval    = 1
    else:
        # Passed
        if repetitions == 0:
            new_interval = 1
        elif repetitions == 1:
            new_interval = 6
        else:
            new_interval = max(1, math.ceil(interval_days * easiness))
        new_repetitions = repetitions + 1

    next_review = date.today() + timedelta(days=new_interval)

    return SM2Result(
        easiness=      new_ef,
        interval_days= new_interval,
        repetitions=   new_repetitions,
        next_review=   next_review,
    )


def grade_from_correct(correct: bool) -> int:
    """
    Map a simple binary quiz result to an SM-2 grade.

      correct=True  → 4  (hesitation expected in a multiple-choice setting)
      correct=False → 1  (wrong answer, will see correct after submission)
    """
    return 4 if correct else 1


# ── Database helpers ───────────────────────────────────────────────────────────

def update_concept_sm2(concept_id: str, grade: int) -> Optional[SM2Result]:
    """
    Load the concept's current SM-2 state, apply the algorithm, and persist.
    Also inserts a row into quiz_results.

    Args:
        concept_id: UUID of the concept to update.
        grade:      SM-2 quality rating 0–5.

    Returns:
        SM2Result with updated values, or None if concept not found.
    """
    with db_session() as conn:
        row = conn.execute(
            """
            SELECT easiness, interval_days, repetitions
              FROM concepts
             WHERE id = ?
            """,
            (concept_id,),
        ).fetchone()

        if row is None:
            logger.warning("SM-2 update: concept '%s' not found.", concept_id)
            return None

        result = calculate_sm2(
            easiness=      row["easiness"],
            interval_days= row["interval_days"],
            repetitions=   row["repetitions"],
            grade=         grade,
        )

        # Persist SM-2 state
        conn.execute(
            """
            UPDATE concepts
               SET easiness      = ?,
                   interval_days = ?,
                   repetitions   = ?,
                   next_review   = ?,
                   last_review   = CURRENT_TIMESTAMP,
                   updated_at    = CURRENT_TIMESTAMP
             WHERE id = ?
            """,
            (
                result.easiness,
                result.interval_days,
                result.repetitions,
                result.next_review.isoformat(),
                concept_id,
            ),
        )

        # Record quiz result (correct if grade >= 3)
        conn.execute(
            "INSERT INTO quiz_results (concept_id, correct) VALUES (?, ?)",
            (concept_id, 1 if grade >= 3 else 0),
        )

    logger.info(
        "SM-2  concept='%s'  grade=%d → "
        "EF=%.4f  interval=%d day(s)  reps=%d  next=%s",
        concept_id, grade,
        result.easiness, result.interval_days,
        result.repetitions, result.next_review.isoformat(),
    )
    return result
