"""
tests/test_quiz_generator.py — Unit tests for quiz generator with mocked LLM.
"""

import pytest
from unittest.mock import AsyncMock, patch
from services.quiz_generator import generate_quiz, _validate_question, _build_prompt
from models import QuizQuestion


class TestQuizGeneratorValidation:
    def test_validate_valid_question(self):
        raw = {
            "question": "What is 2+2?",
            "options": [
                {"key": "A", "text": "3", "correct": False},
                {"key": "B", "text": "4", "correct": True},
                {"key": "C", "text": "5", "correct": False},
                {"key": "D", "text": "6", "correct": False},
            ],
            "explanation": "Because math.",
        }
        result = _validate_question(raw, concept_id="test")
        assert isinstance(result, QuizQuestion)
        assert result.question == "What is 2+2?"
        assert len(result.options) == 4
        assert result.options[1].correct is True  # Option B

    def test_validate_missing_correct_option_fixes(self):
        raw = {
            "question": "Test",
            "options": [
                {"key": "A", "text": "Wrong1", "correct": False},
                {"key": "B", "text": "Wrong2", "correct": False},
                {"key": "C", "text": "Wrong3", "correct": False},
                {"key": "D", "text": "Wrong4", "correct": False},
            ],
            "explanation": "Fix",
        }
        result = _validate_question(raw, concept_id=None)
        # Should set first option as correct
        assert result.options[0].correct is True

    def test_validate_multiple_correct_fixes(self):
        raw = {
            "question": "Test",
            "options": [
                {"key": "A", "text": "Correct1", "correct": True},
                {"key": "B", "text": "Correct2", "correct": True},
                {"key": "C", "text": "Wrong", "correct": False},
                {"key": "D", "text": "Wrong", "correct": False},
            ],
            "explanation": "Fix",
        }
        result = _validate_question(raw, concept_id=None)
        correct_count = sum(1 for opt in result.options if opt.correct)
        assert correct_count == 1
        assert result.options[0].correct is True  # Keep first correct

    def test_validate_invalid_returns_none(self):
        raw = {"question": "", "options": []}  # Invalid
        result = _validate_question(raw, concept_id=None)
        assert result is None


@pytest.mark.asyncio
class TestQuizGeneratorAsync:
    @patch("services.quiz_generator.get_llm_client")
    @patch("services.vector_store.VectorStore.get_texts_by_document")
    @patch("services.quiz_generator.get_quiz_cache")
    async def test_generate_quiz_success(self, mock_cache, mock_get_texts, mock_llm_client):
        # Mock cache miss
        mock_cache.return_value.get.return_value = None
        # Mock Chroma texts
        mock_get_texts.return_value = ["This is a test context for quiz generation."]

        # Mock LLM response
        mock_llm = AsyncMock()
        mock_llm.generate_json = AsyncMock(return_value={
            "questions": [
                {
                    "question": "What is the capital of France?",
                    "options": [
                        {"key": "A", "text": "Berlin", "correct": False},
                        {"key": "B", "text": "Paris", "correct": True},
                        {"key": "C", "text": "London", "correct": False},
                        {"key": "D", "text": "Madrid", "correct": False},
                    ],
                    "explanation": "Paris is the capital.",
                }
            ]
        })
        mock_llm_client.return_value = mock_llm

        questions, from_cache = await generate_quiz(
            document_id="doc123",
            num_questions=1,
            force_refresh=True
        )
        assert len(questions) == 1
        assert questions[0].question == "What is the capital of France?"
        assert from_cache is False

    @patch("services.quiz_generator.get_llm_client")
    @patch("services.vector_store.VectorStore.get_texts_by_document")
    async def test_generate_quiz_empty_context(self, mock_get_texts, mock_llm_client):
        mock_get_texts.return_value = []
        with pytest.raises(ValueError, match="No content found"):
            await generate_quiz(document_id="doc123")

    @patch("services.quiz_generator.get_llm_client")
    @patch("services.vector_store.VectorStore.get_texts_by_document")
    @patch("services.quiz_generator.get_quiz_cache")
    async def test_generate_quiz_cache_hit(self, mock_cache, mock_get_texts, mock_llm_client):
        cached_data = [
            {
                "question": "Cached question",
                "options": [
                    {"key": "A", "text": "OptA", "correct": True},
                    {"key": "B", "text": "OptB", "correct": False},
                    {"key": "C", "text": "OptC", "correct": False},
                    {"key": "D", "text": "OptD", "correct": False},
                ],
                "explanation": "Cached",
            }
        ]
        mock_cache.return_value.get.return_value = cached_data
        questions, from_cache = await generate_quiz(document_id="doc123", force_refresh=False)
        assert len(questions) == 1
        assert from_cache is True
        assert questions[0].question == "Cached question"
        # LLM should not be called
        mock_llm_client.assert_not_called()
