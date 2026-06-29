# 🎓 EduMind-OS

<div align="center">
  <img src="https://img.shields.io/badge/Python-3.10+-blue.svg" alt="Python Version" />
  <img src="https://img.shields.io/badge/FastAPI-0.100+-00a393.svg" alt="FastAPI" />
  <img src="https://img.shields.io/badge/Ollama-Local_LLM-black.svg" alt="Ollama" />
  <img src="https://img.shields.io/badge/License-MIT-green.svg" alt="License" />
</div>

<br/>

> A personal AI study assistant featuring local RAG Q&A, automatic quiz generation, and SM-2 spaced repetition review, built with FastAPI and SQLite/ChromaDB.
---

## ✨ Tính Năng Nổi Bật

- 📄 **Quản Lý Tài Liệu Thông Minh**: Hỗ trợ upload PDF, TXT. Xử lý tài liệu lớn bất đồng bộ dưới background.
- 🧠 **Hỏi Đáp Tài Liệu (RAG)**: Tìm kiếm thông tin chính xác từ tài liệu của bạn nhờ sự kết hợp giữa **Ollama (Qwen2.5)** và **ChromaDB**.
- ✅ **Tự Động Sinh Quiz**: AI tự động trích xuất kiến thức và tạo câu hỏi trắc nghiệm tiếng Việt cực kỳ chuẩn xác.
- 🔁 **Luyện Tập Spaced Repetition**: Thuật toán SM-2 giúp bạn ôn tập đúng thời điểm, ghi nhớ dài hạn hiệu quả.
- 📊 **Dashboard & Thống Kê**: Theo dõi tiến độ học tập, duy trì chuỗi ngày học (streak) qua biểu đồ trực quan.
- 📱 **Progressive Web App (PWA)**: Cài đặt như một ứng dụng độc lập trên mọi thiết bị Desktop/Mobile.
- 🌙 **Giao Diện Hiện Đại**: Thiết kế mượt mà, hỗ trợ Dark Mode và Responsive với TailwindCSS.

---

## 🏗️ Kiến Trúc Hệ Thống

```text
+-----------------------+          +-----------------------------------+
|                       |   REST   |                                   |
|  Frontend (PWA/UI)    | <======> |         FastAPI Backend           |
|                       |   API    |                                   |
+-----------------------+          +-----------------------------------+
                                     |               |               |
+-------------------+                |               |               |
|    Ollama LLM     | <--------------+               |               |
| (Qwen2.5 / Llama) |    Prompting                   |               |
+-------------------+                                |               |
                                                     |               |
+-------------------+                                |               |
|     ChromaDB      | <------------------------------+               |
|  (Vector Store)   |    Embeddings                                  |
+-------------------+                                                |
                                                                     |
+-------------------+                                                |
|   SQLite (WAL)    | <----------------------------------------------+
| (Metadata / SM-2) |    CRUD / State                                
+-------------------+                                                
```

---

## 📂 Cấu Trúc Thư Mục

```text
edumind-os/
├── main.py                # Entry point của FastAPI
├── config.py              # Cấu hình biến môi trường và tham số hệ thống
├── database.py            # Kết nối và setup SQLite
├── routes/                # Xử lý các endpoint (API tài liệu, quiz, RAG)
├── services/              # Logic cốt lõi (LLM Client, Spaced Repetition, RAG)
├── static/                # Mã nguồn Frontend (HTML, CSS, JS, Tailwind)
├── tests/                 # Scripts kiểm thử Unit/Integration (Pytest)
├── data/                  # Nơi lưu trữ database SQLite và file tải lên
└── docker-compose.yml     # File cấu hình để chạy toàn bộ qua Docker
```

---

## ⚙️ Cấu Hình Hệ Thống

Dự án sử dụng file `config.py` để quản lý cấu hình. Bạn có thể thay đổi các thông số trực tiếp trong file này, bao gồm:
- `OLLAMA_BASE_URL`: Địa chỉ kết nối đến Ollama (mặc định: `http://localhost:11434`).
- `DEFAULT_MODEL`: Model LLM mặc định sử dụng (hiện tại: `qwen2.5:latest`).
- `UPLOAD_DIR`: Thư mục lưu file người dùng upload.

---

## 🚀 Cài Đặt & Khởi Chạy

Dự án hỗ trợ chạy trực tiếp trên máy tính (Native) hoặc thông qua Docker. **Khuyến khích sử dụng Docker** để môi trường ổn định nhất.

### Cách 1: Sử Dụng Docker (Khuyên dùng)

**Yêu cầu:** [Docker](https://docs.docker.com/get-docker/) và Docker Compose.

1. Clone repository:
   ```bash
   git clone https://github.com/yourusername/edumind-os.git
   cd edumind-os
   ```
2. Khởi chạy toàn bộ hệ thống (Backend + Database + Ollama):
   ```bash
   docker-compose up --build
   ```
3. Mở trình duyệt và truy cập: **`http://localhost:8000`**

### Cách 2: Chạy Trực Tiếp (Native)

**Yêu cầu:** 
- Python 3.10+
- [Ollama](https://ollama.com/) (đã cài đặt và đang chạy)

1. Clone repository:
   ```bash
   git clone https://github.com/yourusername/edumind-os.git
   cd edumind-os
   ```
2. Tải mô hình ngôn ngữ cho Ollama (Mặc định dùng `qwen2.5:latest`):
   ```bash
   ollama run qwen2.5
   ```
3. Chạy script setup tự động để tạo môi trường ảo và cài đặt thư viện:
   ```bash
   chmod +x setup.sh
   ./setup.sh
   ```
4. Khởi động Server:
   ```bash
   source .venv/bin/activate
   python main.py
   ```
5. Mở trình duyệt và truy cập: **`http://localhost:8000`**

---

## 📚 API Documentation

EduMind OS tự động tạo tài liệu API chuẩn OpenAPI. Sau khi server khởi chạy, bạn có thể truy cập:

- **Swagger UI** (Tương tác trực tiếp với API): [http://localhost:8000/docs](http://localhost:8000/docs)
- **ReDoc** (Tài liệu chi tiết): [http://localhost:8000/redoc](http://localhost:8000/redoc)

---

## 🧪 Chạy Kiểm Thử (Testing)

Dự án có sẵn bộ unit test và integration test được viết bằng `pytest` để đảm bảo độ ổn định.

```bash
# Đảm bảo bạn đã kích hoạt môi trường ảo (source .venv/bin/activate)
# Các thư viện test (pytest, pytest-asyncio, httpx...) đã có sẵn trong requirements.txt
pytest tests/ -v
```

---

## 🗺️ Roadmap (Định Hướng Tương Lai)

- [ ] 🎧 Tích hợp Whisper AI để nhận diện và phân tích file Audio/Video bài giảng.
- [ ] ✍️ Hỗ trợ sinh câu hỏi tự luận ngắn và AI tự động chấm điểm.
- [ ] 🌐 Hỗ trợ đa ngôn ngữ trực tiếp trên UI (I18n).
- [ ] ☁️ Tùy chọn kết nối thêm với Cloud LLM (OpenAI/Anthropic) qua API key.

---

## 🤝 Đóng Góp (Contributing)

Mọi đóng góp cho EduMind OS đều được chào đón! 
1. Fork dự án.
2. Tạo một nhánh mới (`git checkout -b feature/AmazingFeature`).
3. Commit những thay đổi của bạn (`git commit -m 'Add some AmazingFeature'`).
4. Push lên nhánh (`git push origin feature/AmazingFeature`).
5. Mở một Pull Request.

---
*Phát triển với ❤️ cho một môi trường học tập hiệu quả và bảo mật.*
