import json
from database import db_session

with db_session() as conn:
    # Lấy toàn bộ concepts hiện tại để phân tích
    rows = conn.execute("SELECT id, name, document_ids FROM concepts").fetchall()
    
    for r in rows:
        try:
            doc_ids = json.loads(r["document_ids"])
        except Exception:
            doc_ids = []
            
        # Nếu concept liên kết với document "7bee9825-d0f5-4553-8f2d-ceb1ae53effd", ta đổi ID thành "61781b7a-248f-41d2-bb37-0233fef2ec5d"
        if "7bee9825-d0f5-4553-8f2d-ceb1ae53effd" in doc_ids:
            conn.execute("UPDATE concepts SET id = ? WHERE id = ?", ("61781b7a-248f-41d2-bb37-0233fef2ec5d", r["id"]))
            print(f"Khôi phục thành công ID cho Thiên Mệnh (doc 7bee9825...)")
            
        # Nếu concept liên kết với document "6a31621d-98c7-44d4-aa22-92825559f9af", ta đổi ID thành "1d3a41d3-8562-461d-b22b-6757a6b5d5fd"
        elif "6a31621d-98c7-44d4-aa22-92825559f9af" in doc_ids:
            conn.execute("UPDATE concepts SET id = ? WHERE id = ?", ("1d3a41d3-8562-461d-b22b-6757a6b5d5fd", r["id"]))
            print(f"Khôi phục thành công ID cho KTCT (doc 6a31621d...)")
