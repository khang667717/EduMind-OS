# Stage 1: Builder (cài đặt dependencies cần compiler)
FROM python:3.11-slim AS builder

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
  gcc \
  g++ \
  libjpeg-dev \
  zlib1g-dev \
  && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Stage 2: Runtime (chỉ copy những gì cần)
FROM python:3.11-slim

# Cài đặt runtime libraries và curl (cho healthcheck)
RUN apt-get update && apt-get install -y --no-install-recommends \
  curl \
  libjpeg62-turbo \
  && rm -rf /var/lib/apt/lists/*

# Tạo user không root
RUN useradd --create-home --shell /bin/bash edumind

WORKDIR /app

# Copy Python packages từ builder
COPY --from=builder /usr/local/lib/python3.11/site-packages /usr/local/lib/python3.11/site-packages
COPY --from=builder /usr/local/bin /usr/local/bin

# Copy source code
COPY . .

# Tạo thư mục cần thiết và tải frontend libs về local
RUN mkdir -p data static/icons logs && \
  python download.py && \
  chown -R edumind:edumind /app

# Chuyển sang user không root
USER edumind

EXPOSE 8000

# Healthcheck
HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
  CMD curl -f http://localhost:8000/health || exit 1

CMD ["python", "main.py"]