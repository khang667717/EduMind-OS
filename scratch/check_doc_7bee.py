import asyncio
import sys
import os
import json

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database import db_session
from services.vector_store import VectorStore

def check_sqlite():
    print("--- SQLite Info ---")
    with db_session() as conn:
        doc = conn.execute(
            "SELECT * FROM documents WHERE id = ?",
            ("7bee9825-d0f5-4553-8f2d-ceb1ae53effd",)
        ).fetchone()
        if doc:
            print(dict(doc))
        else:
            print("Document not found in SQLite")

def check_chroma():
    print("--- Chroma Info ---")
    texts = VectorStore.get().get_texts_by_document("7bee9825-d0f5-4553-8f2d-ceb1ae53effd", limit=5)
    print(f"Total chunks retrieved: {len(texts)}")
    for i, t in enumerate(texts):
        print(f"\nChunk {i+1}:")
        print(t[:300])

if __name__ == "__main__":
    check_sqlite()
    check_chroma()
