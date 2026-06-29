"""
tests/test_rag.py — Unit tests for RAG pipeline.
"""

import pytest
from unittest.mock import AsyncMock, patch, MagicMock
from services.rag import answer, _is_vietnamese, _build_rag_prompt
from models import QAResponse


class TestRAGHelpers:
    def test_is_vietnamese(self):
        assert _is_vietnamese("Xin chào bạn") is True
        assert _is_vietnamese("Hello world") is False
        assert _is_vietnamese("Cảm ơn") is True
        assert _is_vietnamese("12345") is False

    def test_build_rag_prompt_vietnamese(self):
        hits = [
            MagicMock(filename="doc1.pdf", page_num=5, text="Nội dung về AI"),
            MagicMock(filename="doc2.pdf", page_num=10, text="Nội dung về Machine Learning"),
        ]
        prompt = _build_rag_prompt("AI là gì?", hits, is_vietnamese=True)
        assert "NGỮ CẢNH" in prompt
        assert "CÂU HỎI: AI là gì?" in prompt
        assert "[Source 1 — doc1.pdf, p. 5]" in prompt

    def test_build_rag_prompt_english(self):
        hits = [MagicMock(filename="doc.pdf", page_num=3, text="Content about AI")]
        prompt = _build_rag_prompt("What is AI?", hits, is_vietnamese=False)
        assert "CONTEXT" in prompt
        assert "QUESTION: What is AI?" in prompt
        assert "[Source 1 — doc.pdf, p. 3]" in prompt


@pytest.mark.asyncio
class TestRAGAnswer:
    @patch("services.rag.VectorStore.get")
    @patch("services.rag.Embedder.get")
    @patch("services.rag.get_llm_client")
    async def test_answer_with_context(self, mock_llm_client, mock_embedder, mock_vector_store):
        # Mock embedder
        mock_embed = MagicMock()
        mock_embed.encode_one.return_value = [0.1, 0.2, 0.3]
        mock_embedder.return_value = mock_embed

        # Mock vector store search
        mock_search_result = MagicMock()
        mock_hit = MagicMock()
        mock_hit.document_id = "doc1"
        mock_hit.filename = "test.pdf"
        mock_hit.page_num = 2
        mock_hit.text = "Paris is the capital of France."
        mock_hit.score = 0.95
        mock_search_result.hits = [mock_hit]
        mock_search_result.is_empty = False
        mock_vector_store.return_value.search.return_value = mock_search_result

        # Mock LLM
        mock_llm = AsyncMock()
        mock_llm.generate = AsyncMock(return_value="Paris is the capital of France. [p. 2]")
        mock_llm_client.return_value = mock_llm

        response = await answer("What is the capital of France?")
        assert isinstance(response, QAResponse)
        assert "Paris" in response.answer
        assert len(response.sources) == 1
        assert response.sources[0].page == 2

    @patch("services.rag.VectorStore.get")
    @patch("services.rag.Embedder.get")
    async def test_answer_no_context(self, mock_embedder, mock_vector_store):
        mock_embed = MagicMock()
        mock_embed.encode_one.return_value = [0.1]
        mock_embedder.return_value = mock_embed

        mock_search_result = MagicMock()
        mock_search_result.is_empty = True
        mock_vector_store.return_value.search.return_value = mock_search_result

        response = await answer("Unknown question")
        assert "No relevant content found" in response.answer
        assert response.sources == []

    @patch("services.rag.VectorStore.get")
    @patch("services.rag.Embedder.get")
    @patch("services.rag.get_llm_client")
    async def test_citation_extraction(self, mock_llm_client, mock_embedder, mock_vector_store):
        mock_embed = MagicMock()
        mock_embed.encode_one.return_value = [0.1]
        mock_embedder.return_value = mock_embed

        mock_hit = MagicMock()
        mock_hit.document_id = "doc1"
        mock_hit.filename = "doc.pdf"
        mock_hit.page_num = 3
        mock_hit.text = "Text with info."
        mock_search_result = MagicMock()
        mock_search_result.hits = [mock_hit, mock_hit]
        mock_search_result.is_empty = False
        mock_vector_store.return_value.search.return_value = mock_search_result

        mock_llm = AsyncMock()
        mock_llm.generate = AsyncMock(return_value="Answer with [p. 3] citation.")
        mock_llm_client.return_value = mock_llm

        response = await answer("Question")
        assert response.sources[0].page == 3