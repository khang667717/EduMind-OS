import asyncio
from services.vector_store import VectorStore
from services.embedder import Embedder

async def main():
    vec = Embedder.get().encode_one("Neural Network là gì?")
    res = VectorStore.get().search(query_embedding=vec, n_results=5)
    for i, hit in enumerate(res.hits):
        print(f"--- Hit {i+1} (Score: {hit.score:.3f}, file: {hit.filename}, page: {hit.page_num}) ---")
        print(hit.text[:200])
        print()

asyncio.run(main())
