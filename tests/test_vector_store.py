"""
tests/test_vector_store.py — Unit tests for ChromaDB wrapper.
"""

import pytest
from unittest.mock import patch, MagicMock
from services.vector_store import VectorStore, SearchHit, SearchResult


@pytest.fixture
def mock_chroma():
    VectorStore._instance = None
    with patch("chromadb.PersistentClient") as mock_client_cls:
        mock_collection = MagicMock()
        mock_client = MagicMock()
        mock_client.get_or_create_collection.return_value = mock_collection
        mock_client_cls.return_value = mock_client
        yield mock_collection


def test_singleton():
    vs1 = VectorStore.get()
    vs2 = VectorStore.get()
    assert vs1 is vs2


def test_add(mock_chroma):
    vs = VectorStore.get()
    vs.add(
        ids=["id1", "id2"],
        embeddings=[[0.1, 0.2], [0.3, 0.4]],
        documents=["doc1", "doc2"],
        metadatas=[{"doc_id": "a"}, {"doc_id": "b"}]
    )
    mock_chroma.upsert.assert_called_once()


def test_search_empty(mock_chroma):
    mock_chroma.count.return_value = 0
    vs = VectorStore.get()
    result = vs.search([0.1, 0.2])
    assert result.is_empty is True
    assert result.hits == []


def test_search_with_results(mock_chroma):
    mock_chroma.count.return_value = 2
    mock_chroma.query.return_value = {
        "ids": [["chunk1", "chunk2"]],
        "documents": [["text1", "text2"]],
        "metadatas": [[{"document_id": "d1", "filename": "f1", "page_num": 1}, {"document_id": "d2", "filename": "f2", "page_num": 2}]],
        "distances": [[0.1, 0.2]]
    }
    vs = VectorStore.get()
    result = vs.search([0.1, 0.2], n_results=2)
    assert len(result.hits) == 2
    assert result.hits[0].score == 0.9
    assert result.hits[0].page_num == 1


def test_delete_by_document(mock_chroma):
    mock_chroma.get.return_value = {"ids": ["chunk1", "chunk2"]}
    vs = VectorStore.get()
    deleted = vs.delete_by_document("doc123")
    assert deleted == 2
    mock_chroma.delete.assert_called_once_with(ids=["chunk1", "chunk2"])


def test_get_texts_by_document(mock_chroma):
    mock_chroma.get.return_value = {"documents": ["text1", "text2"]}
    vs = VectorStore.get()
    texts = vs.get_texts_by_document("doc123", limit=2)
    assert texts == ["text1", "text2"]