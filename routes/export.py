"""
routes/export.py — EduMind OS v3.7
Data export endpoint.
"""

from __future__ import annotations

import logging
import os
import shutil
import tempfile
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks
from fastapi.responses import FileResponse

from config import DATA_DIR

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/export", tags=["export"])


def _remove_file(path: str) -> None:
    try:
        os.remove(path)
        logger.info("Cleaned up export archive: %s", path)
    except Exception as exc:
        logger.warning("Failed to clean up export archive '%s': %s", path, exc)


import zipfile

@router.get(
    "",
    summary="Export all data",
    description="Creates a ZIP archive of the entire ./data directory and returns it as a download.",
)
async def export_data(background_tasks: BackgroundTasks) -> FileResponse:
    logger.info("Exporting data directory: %s", DATA_DIR)
    
    temp_dir = tempfile.mkdtemp(prefix="edumind_export_")
    archive_path = Path(temp_dir) / "edumind_data_export.zip"
    
    data_dir_real = os.path.realpath(str(DATA_DIR))
    
    with zipfile.ZipFile(str(archive_path), 'w', zipfile.ZIP_DEFLATED) as zipf:
        for root, dirs, files in os.walk(data_dir_real):
            for file in files:
                file_path = os.path.join(root, file)
                real_file_path = os.path.realpath(file_path)
                
                # Check if file is actually inside DATA_DIR
                if real_file_path.startswith(data_dir_real):
                    arcname = os.path.relpath(real_file_path, data_dir_real)
                    zipf.write(real_file_path, arcname)
                else:
                    logger.warning("Skipping file outside DATA_DIR: %s", real_file_path)
    
    background_tasks.add_task(_remove_file, str(archive_path))
    background_tasks.add_task(lambda: shutil.rmtree(temp_dir, ignore_errors=True))
    
    return FileResponse(
        path=str(archive_path),
        media_type="application/zip",
        filename="edumind_data_export.zip",
    )
