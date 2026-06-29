"""
sync_documents.py — EduMind OS v3.7
Quét thư mục data/documents để đồng bộ tự động với SQLite và ChromaDB.
"""

import os
# Đặt biến môi trường chạy offline cho Hugging Face để tránh request mạng kiểm tra cập nhật HEAD
os.environ["HF_HUB_OFFLINE"] = "1"

import uuid
import shutil
import logging
from pathlib import Path
from config import DATA_DIR
from database import db_session, init_db
from routes.documents import _process_document

# Cấu hình logging ra terminal
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S"
)
logger = logging.getLogger("sync_documents")

def is_valid_uuid(uuid_to_test):
    """Kiểm tra chuỗi có phải là UUID hợp lệ hay không."""
    try:
        uuid.UUID(str(uuid_to_test))
        return True
    except ValueError:
        return False

def sync():
    logger.info("Bắt đầu quét và đồng bộ tài liệu...")
    init_db()
    
    docs_dir = DATA_DIR / "documents"
    docs_dir.mkdir(parents=True, exist_ok=True)
    
    # 1. Lấy tất cả các tài liệu đã sẵn sàng trong SQLite DB
    existing_db_ids = set()
    with db_session() as conn:
        rows = conn.execute("SELECT id FROM documents WHERE status = 'ready'").fetchall()
        for r in rows:
            existing_db_ids.add(r['id'])
            
    logger.info(f"Đang có {len(existing_db_ids)} tài liệu sẵn sàng trong database.")
    
    # 2. Quét thư mục data/documents
    loose_files = []
    structured_files = [] # list of (uuid, file_path, filename)
    
    for root, dirs, files in os.walk(str(docs_dir)):
        root_path = Path(root)
        
        # Lấy đường dẫn tương đối so với data/documents
        rel_to_docs = root_path.relative_to(docs_dir)
        parts = rel_to_docs.parts
        
        for file in files:
            # Bỏ qua file ẩn hoặc file không đúng định dạng
            if file.startswith('.') or Path(file).suffix.lower() not in {'.pdf', '.txt'}:
                continue
                
            file_path = root_path / file
            
            # Nếu file nằm đúng cấu trúc thư mục data/documents/<uuid>/
            if len(parts) == 1 and is_valid_uuid(parts[0]):
                structured_files.append((parts[0], file_path, file))
            else:
                # Các file nằm ngoài cấu trúc chuẩn (file rời rạc)
                loose_files.append(file_path)

    logger.info(f"Tìm thấy {len(structured_files)} file đúng cấu trúc và {len(loose_files)} file rời rạc cần xử lý.")

    processed_count = 0

    # 3. Đăng ký & xử lý các file đúng cấu trúc nhưng chưa có trong Database
    for doc_id, file_path, filename in structured_files:
        if doc_id in existing_db_ids:
            continue
            
        logger.info(f"Phát hiện tài liệu chưa đăng ký: {filename} (ID: {doc_id})")
        size_bytes = file_path.stat().st_size
        
        # Đưa vào SQLite dưới trạng thái pending
        with db_session() as conn:
            exists = conn.execute("SELECT 1 FROM documents WHERE id = ?", (doc_id,)).fetchone()
            if not exists:
                conn.execute(
                    """
                    INSERT INTO documents (id, filename, file_type, size_bytes, status)
                    VALUES (?, ?, ?, ?, 'pending')
                    """,
                    (doc_id, filename, file_path.suffix.lstrip('.').lower(), size_bytes),
                )
        
        # Chạy pipeline xử lý dữ liệu (trích xuất, chunking, embeddings, lưu ChromaDB)
        try:
            _process_document(
                document_id=doc_id,
                file_path=file_path,
                filename=filename,
                task_id=None
            )
            
            # Kiểm tra trạng thái trong DB để xác nhận thành công
            with db_session() as conn:
                status_row = conn.execute("SELECT status, error_msg FROM documents WHERE id = ?", (doc_id,)).fetchone()
                if status_row and status_row['status'] == 'ready':
                    processed_count += 1
                    logger.info(f"Đã xử lý xong: {filename}")
                else:
                    err = status_row['error_msg'] if status_row else "Không rõ lỗi"
                    logger.error(f"Lỗi khi xử lý file {filename}: {err}")
        except Exception as e:
            logger.error(f"Lỗi hệ thống khi xử lý file {filename}: {e}")

    # 4. Gom các file rời rạc vào đúng cấu trúc data/documents/<new_uuid>/<filename> và xử lý
    for file_path in loose_files:
        filename = file_path.name
        new_id = str(uuid.uuid4())
        new_dir = docs_dir / new_id
        new_dir.mkdir(parents=True, exist_ok=True)
        
        dest_path = new_dir / filename
        logger.info(f"Đang chuẩn hóa file '{filename}' -> lưu vào '{new_dir.name}'")
        
        try:
            shutil.move(str(file_path), str(dest_path))
        except Exception as e:
            logger.error(f"Không thể di chuyển file {file_path} tới {dest_path}: {e}")
            continue
            
        size_bytes = dest_path.stat().st_size
        
        # Ghi nhận vào SQLite
        with db_session() as conn:
            conn.execute(
                """
                INSERT INTO documents (id, filename, file_type, size_bytes, status)
                VALUES (?, ?, ?, ?, 'pending')
                """,
                (new_id, filename, dest_path.suffix.lstrip('.').lower(), size_bytes),
            )
            
        # Chạy pipeline xử lý
        try:
            _process_document(
                document_id=new_id,
                file_path=dest_path,
                filename=filename,
                task_id=None
            )
            
            # Kiểm tra trạng thái trong DB để xác nhận thành công
            with db_session() as conn:
                status_row = conn.execute("SELECT status, error_msg FROM documents WHERE id = ?", (new_id,)).fetchone()
                if status_row and status_row['status'] == 'ready':
                    processed_count += 1
                    logger.info(f"Đã xử lý xong: {filename}")
                else:
                    err = status_row['error_msg'] if status_row else "Không rõ lỗi"
                    logger.error(f"Lỗi khi xử lý file {filename}: {err}")
        except Exception as e:
            logger.error(f"Lỗi hệ thống khi xử lý file {filename}: {e}")

    # 5. Dọn dẹp các thư mục con rỗng không chứa file
    for root, dirs, files in os.walk(str(docs_dir), topdown=False):
        root_path = Path(root)
        if root_path == docs_dir:
            continue
            
        if not os.listdir(root):
            try:
                root_path.rmdir()
                logger.info(f"Đã xóa thư mục rỗng: {root_path.name}")
            except Exception:
                pass

    logger.info(f"Đồng bộ hoàn tất! Đã xử lý thêm {processed_count} tài liệu mới.")

    # Giải phóng bộ nhớ GPU/RAM của Embedder sau khi hoàn thành đồng bộ để giảm Wired Memory trên Mac
    try:
        from services.embedder import Embedder
        embedder = Embedder._instance
        if embedder:
            embedder.unload_model()
    except Exception as e:
        logger.warning(f"Không thể giải phóng bộ nhớ Embedder: {e}")

if __name__ == "__main__":
    sync()
