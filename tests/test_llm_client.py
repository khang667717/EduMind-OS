"""
tests/test_llm_client.py — Unit tests for LLM client with circuit breaker.
"""

import pytest
from unittest.mock import AsyncMock, patch, MagicMock
from services.llm_client import LLMClient
from services.circuit_breaker import CircuitBreaker, CircuitOpenError


@pytest.mark.asyncio
class TestLLMClient:
    @patch("services.llm_client.httpx.AsyncClient")
    async def test_generate_success(self, mock_client):
        mock_response = AsyncMock()
        mock_response.status_code = 200
        mock_response.json = MagicMock(return_value={"response": "Hello, world!"})
        mock_client.return_value.__aenter__.return_value.post = AsyncMock(return_value=mock_response)

        client = LLMClient(breaker=CircuitBreaker(threshold=1, reset_seconds=1))
        result = await client.generate("Test prompt")
        assert result == "Hello, world!"

    @patch("services.llm_client.httpx.AsyncClient")
    async def test_generate_json_success(self, mock_client):
        mock_response = AsyncMock()
        mock_response.status_code = 200
        mock_response.json = MagicMock(return_value={"response": '{"key": "value"}'})
        mock_client.return_value.__aenter__.return_value.post = AsyncMock(return_value=mock_response)

        client = LLMClient()
        result = await client.generate_json("Prompt", expected_type=dict)
        assert result == {"key": "value"}

    async def test_circuit_open_error(self):
        breaker = CircuitBreaker(threshold=1, reset_seconds=60)
        # Force open circuit
        for _ in range(2):
            try:
                await breaker.execute(AsyncMock(side_effect=Exception("Fake")))
            except Exception:
                pass

        client = LLMClient(breaker=breaker)
        with pytest.raises(CircuitOpenError):
            await client.generate("Test")

    @patch("services.llm_client.httpx.AsyncClient")
    async def test_json_extraction_markdown_fence(self, mock_client):
        mock_response = AsyncMock()
        mock_response.status_code = 200
        mock_response.json = MagicMock(return_value={"response": "```json\n{\"key\": \"value\"}\n```"})
        mock_client.return_value.__aenter__.return_value.post = AsyncMock(return_value=mock_response)

        client = LLMClient()
        result = await client.generate_json("Prompt")
        assert result == {"key": "value"}