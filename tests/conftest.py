import sys
import os
from pathlib import Path

# Thêm thư mục gốc của dự án vào PYTHONPATH
sys.path.insert(0, str(Path(__file__).parent.parent))

# Kích hoạt chế độ kiểm thử để sử dụng database riêng biệt (edumind_test.db)
os.environ["TESTING"] = "true"