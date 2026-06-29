"""
services/circuit_breaker.py — EduMind OS v3.7

Thread-safe 3-state circuit breaker for Ollama.

States
------
  CLOSED    Normal operation — all calls pass through.
  OPEN      Tripped — calls are rejected immediately with CircuitOpenError.
            After reset_seconds, transitions to HALF_OPEN automatically.
  HALF_OPEN Testing — one call is allowed through.
            Success → CLOSED.  Failure → OPEN again.

Transitions
-----------
  CLOSED  →  OPEN       : failure_count reaches threshold (default 3)
  OPEN    →  HALF_OPEN  : reset_seconds (default 120) have elapsed
  HALF_OPEN → CLOSED    : test call succeeds
  HALF_OPEN → OPEN      : test call fails

Logging
-------
  Every state transition is logged at WARNING or INFO level.
  Failure count is logged at DEBUG level.
"""

from __future__ import annotations

import logging
import threading
import time
from enum import Enum
from typing import Any, Callable, Coroutine, Optional, TypeVar

from config import CIRCUIT_BREAKER_RESET_SEC, CIRCUIT_BREAKER_THRESHOLD

logger = logging.getLogger(__name__)

T = TypeVar("T")


# ── Enums & Exceptions ─────────────────────────────────────────────────────────

class CircuitState(str, Enum):
    CLOSED    = "closed"
    OPEN      = "open"
    HALF_OPEN = "half_open"


class CircuitOpenError(Exception):
    """
    Raised when the circuit breaker is OPEN and rejects a call.
    Callers should translate this to HTTP 503.
    """


# ── Circuit Breaker ────────────────────────────────────────────────────────────

class CircuitBreaker:
    """
    Thread-safe circuit breaker using threading.Lock for state management.
    The `execute` method is an async wrapper so it works naturally in FastAPI.
    """

    def __init__(
        self,
        name: str = "default",
        threshold: int = CIRCUIT_BREAKER_THRESHOLD,
        reset_seconds: float = float(CIRCUIT_BREAKER_RESET_SEC),
    ) -> None:
        self.name          = name
        self._threshold    = threshold
        self._reset_sec    = reset_seconds

        self._state:         CircuitState   = CircuitState.CLOSED
        self._failure_count: int            = 0
        self._opened_at:     Optional[float] = None   # monotonic timestamp
        self._lock:          threading.RLock = threading.RLock()

    # ── Public properties ──────────────────────────────────────────────────────

    @property
    def state(self) -> CircuitState:
        with self._lock:
            self._maybe_transition_to_half_open()
            return self._state

    @property
    def failure_count(self) -> int:
        with self._lock:
            return self._failure_count

    @property
    def seconds_until_retry(self) -> float:
        """Remaining seconds before the circuit will try to reset (OPEN only)."""
        with self._lock:
            if self._state != CircuitState.OPEN or self._opened_at is None:
                return 0.0
            elapsed = time.monotonic() - self._opened_at
            return max(0.0, self._reset_sec - elapsed)

    # ── Core execute method ────────────────────────────────────────────────────

    async def execute(
        self,
        async_func: Callable[..., Coroutine[Any, Any, T]],
        *args: Any,
        **kwargs: Any,
    ) -> T:
        """
        Execute *async_func* through the circuit breaker.

        Args:
            async_func: An async callable (coroutine function).
            *args/**kwargs: Forwarded to async_func.

        Raises:
            CircuitOpenError: If the circuit is currently OPEN.
            Any exception raised by async_func (after recording failure).
        """
        # ── Pre-call state check ───────────────────────────────────────────────
        with self._lock:
            self._maybe_transition_to_half_open()
            current = self._state

        if current == CircuitState.OPEN:
            remaining = self.seconds_until_retry
            raise CircuitOpenError(
                f"LLM temporarily unavailable, please try again later. "
                f"(Circuit '{self.name}' OPEN — retry in {remaining:.0f}s)"
            )

        # ── Call ───────────────────────────────────────────────────────────────
        try:
            result = await async_func(*args, **kwargs)
            self._on_success()
            return result
        except CircuitOpenError:
            raise   # pass-through — don't double-count
        except Exception:
            self._on_failure()
            raise

    # ── Internal state machine ─────────────────────────────────────────────────

    def _maybe_transition_to_half_open(self) -> None:
        """
        Called inside self._lock.
        Transitions OPEN → HALF_OPEN when the reset timer has elapsed.
        """
        if (
            self._state == CircuitState.OPEN
            and self._opened_at is not None
            and time.monotonic() - self._opened_at >= self._reset_sec
        ):
            self._state = CircuitState.HALF_OPEN
            logger.info(
                "[CB:%s] OPEN → HALF_OPEN (%.0fs elapsed, testing recovery)",
                self.name, self._reset_sec,
            )

    def _on_success(self) -> None:
        with self._lock:
            prev = self._state
            if prev == CircuitState.HALF_OPEN:
                self._state         = CircuitState.CLOSED
                self._failure_count = 0
                self._opened_at     = None
                logger.info("[CB:%s] HALF_OPEN → CLOSED (recovered ✔)", self.name)
            elif prev == CircuitState.CLOSED:
                # Reset counter on any success (prevents slow failure accumulation)
                if self._failure_count > 0:
                    logger.debug(
                        "[CB:%s] Success — reset failure count (%d → 0)",
                        self.name, self._failure_count,
                    )
                    self._failure_count = 0

    def _on_failure(self) -> None:
        with self._lock:
            prev = self._state
            self._failure_count += 1
            logger.debug(
                "[CB:%s] Failure recorded (count=%d, threshold=%d)",
                self.name, self._failure_count, self._threshold,
            )

            should_trip = (
                prev in (CircuitState.CLOSED, CircuitState.HALF_OPEN)
                and self._failure_count >= self._threshold
            )
            if should_trip:
                self._state     = CircuitState.OPEN
                self._opened_at = time.monotonic()
                logger.warning(
                    "[CB:%s] %s → OPEN  ⚡  (failures=%d, will reset in %.0fs)",
                    self.name, prev.value.upper(),
                    self._failure_count, self._reset_sec,
                )

    # ── Diagnostics ────────────────────────────────────────────────────────────

    def status_dict(self) -> dict:
        """Return a JSON-serialisable status snapshot (for /health endpoint)."""
        with self._lock:
            self._maybe_transition_to_half_open()
            return {
                "name":          self.name,
                "state":         self._state.value,
                "failure_count": self._failure_count,
                "threshold":     self._threshold,
                "reset_seconds": self._reset_sec,
                "retry_in":      round(self.seconds_until_retry),
            }


# ── Module-level singleton ─────────────────────────────────────────────────────

_ollama_breaker: Optional[CircuitBreaker] = None
_singleton_lock: threading.Lock           = threading.Lock()


def get_ollama_breaker() -> CircuitBreaker:
    """Return the shared CircuitBreaker for Ollama (lazy init, thread-safe)."""
    global _ollama_breaker
    if _ollama_breaker is None:
        with _singleton_lock:
            if _ollama_breaker is None:
                _ollama_breaker = CircuitBreaker(name="ollama")
                logger.info(
                    "Circuit breaker 'ollama' created "
                    "(threshold=%d, reset=%ds).",
                    CIRCUIT_BREAKER_THRESHOLD, CIRCUIT_BREAKER_RESET_SEC,
                )
    return _ollama_breaker
