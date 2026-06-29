"""
tests/test_api.py — Integration tests for FastAPI endpoints using TestClient.
"""

import pytest
from fastapi.testclient import TestClient
from main import app
from database import db_session, init_db

client = TestClient(app)


@pytest.fixture(autouse=True)
def setup_db():
    """Ensure database is initialized before each test."""
    init_db()
    yield
    # Clean up after each test (optional)
    with db_session() as conn:
        conn.execute("DELETE FROM documents")
        conn.execute("DELETE FROM concepts")
        conn.execute("DELETE FROM tasks")
        conn.execute("DELETE FROM qa_sessions")
        conn.execute("DELETE FROM qa_messages")
        conn.execute("DELETE FROM quiz_results")


class TestHealth:
    def test_health_endpoint(self):
        response = client.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert "status" in data
        assert "version" in data
        assert data["version"] == "3.7.0"


class TestDocuments:
    def test_upload_empty_file(self):
        response = client.post(
            "/documents/upload",
            files={"file": ("empty.txt", b"", "text/plain")}
        )
        assert response.status_code == 400
        assert "empty" in response.text.lower()

    def test_upload_invalid_extension(self):
        response = client.post(
            "/documents/upload",
            files={"file": ("test.exe", b"fake", "application/octet-stream")}
        )
        assert response.status_code == 400
        assert "unsupported" in response.text.lower()

    def test_upload_small_txt_sync(self, tmp_path):
        content = b"This is a small text file used for testing synchronous processing. It needs to be longer than the minimum text length threshold of 100 characters to avoid being rejected as an empty or scanned document."
        response = client.post(
            "/documents/upload",
            files={"file": ("small.txt", content, "text/plain")}
        )
        assert response.status_code == 201
        data = response.json()
        assert data["async"] is False
        assert data["document"]["filename"] == "small.txt"
        assert data["document"]["status"] == "ready"

    def test_list_documents_empty(self):
        response = client.get("/documents")
        assert response.status_code == 200
        data = response.json()
        assert data["total"] == 0
        assert data["items"] == []

    def test_get_nonexistent_document(self):
        response = client.get("/documents/00000000-0000-0000-0000-000000000000")
        assert response.status_code == 404

    def test_delete_nonexistent_document(self):
        response = client.delete("/documents/00000000-0000-0000-0000-000000000000")
        assert response.status_code == 404


class TestReview:
    def test_review_today_empty(self):
        response = client.get("/review/today")
        assert response.status_code == 200
        data = response.json()
        assert data["count"] == 0
        assert data["concepts"] == []

    def test_concepts_list_empty(self):
        response = client.get("/concepts")
        assert response.status_code == 200
        data = response.json()
        assert data["total"] == 0


class TestQnA:
    def test_qa_without_session(self):
        payload = {"question": "What is AI?", "top_k": 5}
        response = client.post("/qa", json=payload)
        # Should still succeed (no documents, but LLM fallback)
        assert response.status_code in (200, 503)  # 503 if Ollama not running
        if response.status_code == 200:
            data = response.json()
            assert "answer" in data
            assert "session_id" in data

    def test_list_sessions_empty(self):
        response = client.get("/qa/sessions")
        assert response.status_code == 200
        assert response.json()["items"] == []


class TestQuiz:
    def test_generate_quiz_missing_params(self):
        payload = {"num_questions": 5}
        response = client.post("/quiz/generate", json=payload)
        assert response.status_code == 400
        assert "document_id' or 'concept_id" in response.text

    def test_answer_quiz_nonexistent_concept(self):
        payload = {"concept_id": "nonexistent", "correct": True}
        response = client.post("/quiz/answer", json=payload)
        assert response.status_code == 404


class TestDashboard:
    def test_dashboard_stats(self):
        response = client.get("/dashboard/stats")
        assert response.status_code == 200
        data = response.json()
        assert "total_documents" in data
        assert "total_quizzes" in data
        assert "streak_days" in data


class TestExport:
    def test_export_data(self):
        response = client.get("/export")
        assert response.status_code == 200
        assert response.headers["content-type"] == "application/zip"
        assert "edumind_data_export.zip" in response.headers["content-disposition"]
