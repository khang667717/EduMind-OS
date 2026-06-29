"""
main.py — EduMind OS v3.7
FastAPI application entry point.

Startup sequence
----------------
1. Ensure ./data and ./static/icons directories exist (config.py does this on import).
2. Initialise SQLite schema (idempotent).
3. Recover any stranded background tasks left over from a previous crash.
4. Mount /static for serving frontend assets (HTML, CSS, JS, icons, manifest, SW).
5. Register all API routers.

Run
---
  python main.py
  # or
  uvicorn main:app --host 0.0.0.0 --port 8000 --reload
"""

import logging
import sys
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

import config
from database import init_db
from services.task_cleanup import recover_stranded_tasks
from routes import (
    health_router, documents_router, qa_router, quiz_router, review_router,
    dashboard_router, export_router, tasks_router
)

from logging.handlers import RotatingFileHandler
from pathlib import Path

# Ensure logs directory exists
LOG_DIR = Path("logs")
LOG_DIR.mkdir(exist_ok=True)

# ── Logging ────────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[
        logging.StreamHandler(sys.stdout),
        RotatingFileHandler(
            LOG_DIR / "edumind.log",
            maxBytes=10_485_760,  # 10 MB
            backupCount=5,
            encoding="utf-8"
        )
    ],
)
logger = logging.getLogger("edumind")


# ── Lifespan ───────────────────────────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup / shutdown hooks."""
    logger.info("━━━ EduMind OS v3.7 starting up ━━━")

    # 1. Database
    init_db()

    # 2. Task recovery
    recovered = recover_stranded_tasks()
    if recovered:
        logger.warning("Marked %d stranded task(s) as failed.", recovered)

    logger.info("Ready at http://%s:%s", config.APP_HOST, config.APP_PORT)
    yield
    logger.info("EduMind OS shutting down — goodbye.")


# ── Application ────────────────────────────────────────────────────────────────
app = FastAPI(
    title="EduMind OS",
    description=(
        "Personal AI study assistant — RAG Q&A, quiz generation, "
        "SM-2 spaced repetition, all running locally."
    ),
    version="3.7.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

# ── CORS ───────────────────────────────────────────────────────────────────────
# Permissive for local dev; tighten for any remote deployment.
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Static files ───────────────────────────────────────────────────────────────
# Served at /static — this is where manifest.json, service-worker.js,
# icons, and the main frontend HTML/CSS/JS live.
app.mount(
    "/static",
    StaticFiles(directory=str(config.STATIC_DIR), html=False),
    name="static",
)


# ── API Routers ────────────────────────────────────────────────────────────────
app.include_router(health_router)
app.include_router(documents_router)
app.include_router(qa_router)
app.include_router(quiz_router)
app.include_router(review_router)
app.include_router(dashboard_router)
app.include_router(export_router)
app.include_router(tasks_router)


# ── Root redirect ──────────────────────────────────────────────────────────────
@app.get("/", include_in_schema=False)
async def root():
    """Serve the main dashboard HTML (index.html from /static)."""
    index_html = config.STATIC_DIR / "index.html"
    if index_html.exists():
        return FileResponse(str(index_html))
    return JSONResponse(
        status_code=200,
        content={
            "name":    "EduMind OS",
            "version": "3.7.0",
            "docs":    "/docs",
            "health":  "/health",
            "message": (
                "Backend running. Place your index.html in ./static/ "
                "to serve the frontend."
            ),
        },
    )


# ── Dev server entrypoint ──────────────────────────────────────────────────────
if __name__ == "__main__":
    uvicorn.run(
        "main:app",
        host=config.APP_HOST,
        port=config.APP_PORT,
        reload=config.APP_RELOAD,
        log_config=None,   # use our logging config above
    )
