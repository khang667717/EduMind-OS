"""
services/llm_client.py — EduMind OS v3.7
Async Ollama client with circuit-breaker protection and retry logic.

Design
------
- Uses httpx.AsyncClient for all Ollama calls (non-blocking).
- Every call goes through the shared CircuitBreaker for Ollama.
- `generate()` retries once on empty/failed responses before propagating.
- `generate_json()` retries once on JSON parse failure, logs raw response.
- JSON extraction handles markdown code fences (```json ... ```) that
  small models like phi3:mini sometimes emit.

Ollama API used
---------------
  POST /api/generate
    body : {"model": str, "prompt": str, "stream": false}
    resp : {"response": str, "done": bool, ...}

  GET  /api/tags          ← health/ping only (via routes/health.py)
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import threading
from typing import Optional, Any

import httpx

from config import OLLAMA_BASE_URL, OLLAMA_MODEL, OLLAMA_TIMEOUT
from services.circuit_breaker import CircuitBreaker, CircuitOpenError, get_ollama_breaker

logger = logging.getLogger(__name__)

# ── JSON fence pattern  (```json ... ``` or ``` ... ```) ──────────────────────
_JSON_FENCE   = re.compile(r"```(?:json)?\s*([\s\S]*?)\s*```", re.MULTILINE)
_JSON_EXTRACT = re.compile(r"(\{[\s\S]*\}|\[[\s\S]*\])")   # first {...} or [...]


# ═════════════════════════════════════════════════════════════════════════════
# LLMClient
# ═════════════════════════════════════════════════════════════════════════════

class LLMClient:
    """
    Async wrapper around the Ollama /api/generate endpoint.
    Internally protected by a CircuitBreaker.
    Use `get_llm_client()` to obtain the shared singleton.
    """

    def __init__(self, breaker: Optional[CircuitBreaker] = None) -> None:
        self._breaker = breaker or get_ollama_breaker()

    # ── Low-level HTTP call ────────────────────────────────────────────────────

    async def _do_generate(self, prompt: str, model: str, response_format: Optional[str] = None, temperature: float = 0.3) -> str:
        """
        Single attempt at /api/generate.
        Returns the raw response text from Ollama.
        Raises httpx exceptions on network/HTTP errors.
        """
        timeout = httpx.Timeout(
            connect=10.0,
            read=float(OLLAMA_TIMEOUT),
            write=10.0,
            pool=5.0,
        )
        async with httpx.AsyncClient(timeout=timeout) as client:
            payload = {
                "model":  model,
                "prompt": prompt,
                "stream": False,
                "keep_alive": "1m",  # Giải phóng mô hình khỏi RAM/GPU sau 1 phút không hoạt động để giảm Wired Memory trên Mac
                "options": {
                    "temperature": temperature,
                    "num_predict": 2048,  # max output tokens (increased to prevent truncation)
                    "num_ctx": 4096,      # cap context window to save RAM and speed up processing
                },
            }
            if response_format == "json":
                payload["format"] = "json"

            resp = await client.post(
                f"{OLLAMA_BASE_URL}/api/generate",
                json=payload,
            )
            resp.raise_for_status()
            data = resp.json()
            return data.get("response", "")

    # ── generate() — free-text ─────────────────────────────────────────────────

    async def generate(
        self,
        prompt: str,
        model: Optional[str] = None,
    ) -> str:
        """
        Generate free-text response from Ollama.
        Retries up to 3 times on empty or very short response.
        Entire operation is protected by the circuit breaker.

        Raises:
            CircuitOpenError: Circuit is OPEN (→ HTTP 503).
            httpx.HTTPError:  Network / HTTP failure after retry.
        """
        _model = model or OLLAMA_MODEL

        async def _protected() -> str:
            last_exc: Optional[Exception] = None
            last_text: str = ""

            for attempt in range(3):    # up to 3 attempts
                try:
                    text = await self._do_generate(prompt, _model)
                    if text.strip():
                        return text
                    # Empty response
                    logger.warning(
                        "[LLM] Empty response on attempt %d/3 — %s",
                        attempt + 1, "retrying…" if attempt < 2 else "giving up.",
                    )
                    last_text = text
                except Exception as exc:
                    exc_name = type(exc).__name__
                    exc_msg = str(exc).strip()
                    exc_detail = f"{exc_name}: {exc_msg}" if exc_msg else exc_name
                    logger.warning(
                        "[LLM] Error on attempt %d/3: %s — %s",
                        attempt + 1, exc_detail,
                        "retrying…" if attempt < 2 else "re-raising.",
                    )
                    last_exc = exc
                    if attempt == 2:
                        raise
                        
                if attempt < 2:
                    delay = min(16.0, 2.0 ** attempt)
                    await asyncio.sleep(delay)

            # Both attempts gave empty text (no exception)
            logger.error("[LLM] generate() returned empty after retries.")
            return last_text

        return await self._breaker.execute(_protected)

    # ── generate_json() — structured output ───────────────────────────────────

    async def generate_json(
        self,
        prompt: str,
        model: Optional[str] = None,
        expected_type: Optional[type] = None,
        temperature: float = 0.3,
    ) -> Any:
        """
        Generate and parse a JSON response from Ollama.
        Retries up to 3 times on JSON parse failure; logs raw response on failure.

        Raises:
            CircuitOpenError: Circuit is OPEN.
            ValueError: JSON could not be parsed after retry.
            httpx.HTTPError: Network/HTTP failure.
        """
        _model = model or OLLAMA_MODEL

        async def _protected() -> Any:
            raw_text: str = ""
            current_format = "json"
            for attempt in range(3):
                try:
                    raw_text = await self._do_generate(prompt, _model, response_format=current_format, temperature=temperature)
                    result   = self._extract_json(raw_text)
                    if expected_type and not isinstance(result, expected_type):
                        if expected_type is list and isinstance(result, dict):
                            result = [result]
                        else:
                            raise ValueError(f"Expected {expected_type.__name__}, got {type(result).__name__}")
                    return result

                except httpx.HTTPStatusError as exc:
                    if exc.response.status_code == 400 and current_format == "json":
                        logger.warning("[LLM] 400 Bad Request with format='json'. Falling back to free-text.")
                        current_format = None
                        
                    logger.warning("[LLM] HTTP error on attempt %d/3: %s", attempt + 1, exc)
                    if attempt == 2:
                        raise
                        
                except (json.JSONDecodeError, ValueError) as parse_err:
                    if attempt < 2:
                        logger.warning(
                            "[LLM] JSON parse failed (attempt %d/3): %s — retrying…\n"
                            "  raw (first 300 chars): %s",
                            attempt + 1, parse_err, raw_text[:300],
                        )
                    else:
                        logger.error(
                            "[LLM] JSON parse failed after retries.\n"
                            "  raw response: %s", raw_text[:800],
                        )
                        raise ValueError(
                            f"Ollama returned malformed JSON after retries: {parse_err}"
                        ) from parse_err

                except Exception as exc:
                    exc_name = type(exc).__name__
                    exc_msg = str(exc).strip()
                    exc_detail = f"{exc_name}: {exc_msg}" if exc_msg else exc_name
                    logger.warning(
                        "[LLM] Error on attempt %d/3: %s — %s",
                        attempt + 1, exc_detail,
                        "retrying…" if attempt < 2 else "re-raising.",
                    )
                    if attempt == 2:
                        raise
                        
                if attempt < 2:
                    delay = min(16.0, 2.0 ** attempt)
                    await asyncio.sleep(delay)

            return {}

        return await self._breaker.execute(_protected)

    # ── JSON extraction helpers ────────────────────────────────────────────────

    @staticmethod
    def _extract_json(text: str) -> Any:
        """
        Parse JSON from LLM output, handling several common formats:
          1. Plain JSON string.
          2. Markdown code fence: ```json ... ```.
          3. JSON object/array embedded in prose.
        """
        text = text.strip()

        # 1. Direct parse
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass

        # 2. Markdown code fence
        fence_match = _JSON_FENCE.search(text)
        if fence_match:
            try:
                return json.loads(fence_match.group(1))
            except json.JSONDecodeError:
                pass

        # 3. Extract first {...} or [...]
        obj_match = _JSON_EXTRACT.search(text)
        if obj_match:
            try:
                return json.loads(obj_match.group(1))
            except json.JSONDecodeError:
                pass

        raise ValueError("No valid JSON object found in LLM response.")


# ── Module-level singleton ─────────────────────────────────────────────────────

_client: Optional[LLMClient] = None
_client_lock: threading.Lock  = threading.Lock()


def get_llm_client() -> LLMClient:
    """Return the shared LLMClient instance (lazy init, thread-safe)."""
    global _client
    if _client is None:
        with _client_lock:
            if _client is None:
                _client = LLMClient()
                logger.info(
                    "LLMClient created (model=%s, timeout=%ds, base=%s).",
                    OLLAMA_MODEL, OLLAMA_TIMEOUT, OLLAMA_BASE_URL,
                )
    return _client
