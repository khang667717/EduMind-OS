"""
scratch/restore_db_from_chroma.py
Khôi phục bảng documents và concepts trong SQLite từ dữ liệu có sẵn của ChromaDB.
"""

import os
import uuid
import json
import logging
from pathlib import Path
from config import DATA_DIR
from database import db_session, init_db
from services.vector_store import VectorStore

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("restore_db")

def restore():
    init_db()
    
    logger.info("Đang đọc dữ liệu từ ChromaDB...")
    try:
        vs = VectorStore.get()
        col = vs._col
        # Lấy tất cả metadata hiện có trong ChromaDB
        results = col.get(include=["metadatas"])
    except Exception as e:
        logger.error(f"Không thể kết nối hoặc đọc ChromaDB: {e}")
        return

    metadatas = results.get("metadatas", []) or []
    if not metadatas:
        logger.warning("ChromaDB trống, không có gì để khôi phục.")
        return

    logger.info(f"Đọc thành công {len(metadatas)} chunks từ ChromaDB. Bắt đầu phân tích...")

    # Gom nhóm thông tin theo document_id
    docs_info = {}
    for meta in metadatas:
        if not meta:
            continue
        doc_id = meta.get("document_id")
        filename = meta.get("filename")
        page_num = meta.get("page_num", 1)
        
        if not doc_id or not filename:
            continue
            
        if doc_id not in docs_info:
            docs_info[doc_id] = {
                "filename": filename,
                "chunk_count": 0,
                "max_page": 1
            }
            
        docs_info[doc_id]["chunk_count"] += 1
        if isinstance(page_num, int):
            docs_info[doc_id]["max_page"] = max(docs_info[doc_id]["max_page"], page_num)

    logger.info(f"Tìm thấy {len(docs_info)} tài liệu độc bản trong ChromaDB.")

    restored_docs = 0
    restored_concepts = 0

    with db_session() as conn:
        for doc_id, info in docs_info.items():
            filename = info["filename"]
            chunk_count = info["chunk_count"]
            page_count = info["max_page"]
            file_type = Path(filename).suffix.lstrip('.').lower()
            
            # Tìm kích thước file trên đĩa cứng
            file_path = DATA_DIR / "documents" / doc_id / filename
            size_bytes = 0
            if file_path.exists():
                size_bytes = file_path.stat().st_size
            else:
                # Nếu không tìm thấy file, tìm xem có file nào tương tự không hoặc để mặc định
                doc_subfolder = DATA_DIR / "documents" / doc_id
                if doc_subfolder.exists():
                    files = [f for f in doc_subfolder.iterdir() if f.is_file()]
                    if files:
                        file_path = files[0]
                        filename = file_path.name
                        size_bytes = file_path.stat().st_size
            
            # 1. Ghi nhận tài liệu vào SQLite
            # Kiểm tra xem tài liệu đã có trong SQLite chưa
            exists = conn.execute("SELECT status FROM documents WHERE id = ?", (doc_id,)).fetchone()
            if not exists:
                conn.execute(
                    """
                    INSERT INTO documents (id, filename, file_type, size_bytes, page_count, chunk_count, status)
                    VALUES (?, ?, ?, ?, ?, ?, 'ready')
                    """,
                    (doc_id, filename, file_type, size_bytes, page_count, chunk_count)
                )
                restored_docs += 1
                logger.info(f"Khôi phục tài liệu: {filename} (Chunks: {chunk_count}, Pages: {page_count})")
            elif exists["status"] != "ready":
                conn.execute(
                    "UPDATE documents SET status = 'ready', page_count = ?, chunk_count = ? WHERE id = ?",
                    (page_count, chunk_count, doc_id)
                )
                logger.info(f"Cập nhật trạng thái ready cho tài liệu: {filename}")

            # 2. Khôi phục Concept cho tài liệu
            # Tên concept là tên file bỏ đuôi
            concept_name = Path(filename).stem
            # Kiểm tra xem có concept nào chứa doc_id này chưa
            concept_row = conn.execute(
                "SELECT id, document_ids FROM concepts"
            ).fetchall()
            
            concept_exists = False
            for row in concept_row:
                try:
                    doc_ids = json.loads(row["document_ids"])
                except Exception:
                    doc_ids = []
                if doc_id in doc_ids:
                    concept_exists = True
                    break
            
            if not concept_exists:
                # Tạo một concept mới nối với document này
                concept_id = str(uuid.uuid4())
                conn.execute(
                    """
                    INSERT INTO concepts (id, name, document_ids)
                    VALUES (?, ?, ?)
                    """,
                    (concept_id, concept_name, json.dumps([doc_id]))
                )
                restored_concepts += 1
                logger.info(f"Khôi phục Concept '{concept_name}' cho document '{doc_id}'")

    logger.info(f"Hoàn tất! Khôi phục xong {restored_docs} tài liệu và {restored_concepts} Concepts.")

if __name__ == "__main__":
    restore()
