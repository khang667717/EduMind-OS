"""
services/extractor.py — EduMind OS v3.7
Extract raw text from PDF and TXT uploads.

Rules (per spec)
----------------
- TXT: read as UTF-8; on UnicodeDecodeError fall back to latin-1 (ISO-8859-1).
- PDF: use PyMuPDF (fitz). If total extracted text < MIN_TEXT_LENGTH chars,
  raise ValueError with the "scanned PDF" message.
- Returns an ExtractionResult with per-page text so the chunker can track
  approximate page numbers.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

from config import MIN_TEXT_LENGTH

logger = logging.getLogger(__name__)


# ── Data structures ────────────────────────────────────────────────────────────

@dataclass
class ExtractedPage:
    """Text content of a single page (or the whole file for TXT)."""
    page_num: int    # 1-indexed
    text: str


@dataclass
class ExtractionResult:
    """Result returned by every extract_* function."""
    pages:      list[ExtractedPage]
    full_text:  str
    page_count: int
    char_count: int = field(init=False)

    def __post_init__(self) -> None:
        self.char_count = len(self.full_text.strip())


# ── Internal helpers ───────────────────────────────────────────────────────────

def _clean_text(text: str) -> str:
    """
    Light-touch noise removal:
    - Collapse runs of 3+ blank lines to 2.
    - Strip trailing whitespace per line.
    - Remove null bytes (sometimes produced by PDFs).
    """
    text = text.replace('\x00', '')
    # Normalise Windows line endings
    text = text.replace('\r\n', '\n').replace('\r', '\n')
    # Collapse excess blank lines
    text = re.sub(r'\n{3,}', '\n\n', text)
    # Strip trailing spaces per line
    text = '\n'.join(line.rstrip() for line in text.split('\n'))
    return text.strip()


# ── Public extractors ──────────────────────────────────────────────────────────

def extract_txt(path: Path) -> ExtractionResult:
    """
    Read a plain-text file.
    Encoding: UTF-8 first; falls back to latin-1 (ISO-8859-1) on decode error.
    """
    try:
        raw = path.read_text(encoding='utf-8')
        logger.debug("'%s' read as UTF-8 (%d chars).", path.name, len(raw))
    except UnicodeDecodeError:
        logger.warning(
            "'%s': UTF-8 decode failed — retrying as latin-1.", path.name
        )
        raw = path.read_text(encoding='latin-1')
        logger.debug("'%s' read as latin-1 (%d chars).", path.name, len(raw))

    text = _clean_text(raw)
    page = ExtractedPage(page_num=1, text=text)
    return ExtractionResult(pages=[page], full_text=text, page_count=1)


def extract_pdf(path: Path) -> ExtractionResult:
    """
    Extract text from a PDF using PyMuPDF.
    Each PDF page maps to one ExtractedPage.
    """
    try:
        import fitz  # PyMuPDF
    except ImportError as exc:
        raise RuntimeError(
            "PyMuPDF is not installed. Run: pip install PyMuPDF"
        ) from exc

    doc = fitz.open(str(path))
    pages: list[ExtractedPage] = []

    for page_idx in range(len(doc)):
        page = doc.load_page(page_idx)
        raw_text = page.get_text("text")          # plain text extraction
        cleaned  = _clean_text(raw_text)
        pages.append(ExtractedPage(page_num=page_idx + 1, text=cleaned))

    doc.close()

    full_text = '\n\n'.join(p.text for p in pages if p.text)
    return ExtractionResult(
        pages=pages,
        full_text=full_text,
        page_count=len(pages),
    )


def extract(path: Path) -> ExtractionResult:
    """
    Dispatch to the correct extractor based on file extension.
    Raises ValueError for unsupported types or scanned/empty PDFs.
    """
    suffix = path.suffix.lower()

    if suffix == '.txt':
        result = extract_txt(path)
    elif suffix == '.pdf':
        result = extract_pdf(path)
    else:
        raise ValueError(
            f"Unsupported file type '{suffix}'. Only .pdf and .txt are accepted."
        )

    # Guard: scanned / image-only document
    if result.char_count < MIN_TEXT_LENGTH:
        raise ValueError(
            "PDF appears to be scanned or image-based. "
            "OCR is not supported in this version. "
            "Consider pre-processing with OCRmyPDF first."
        )

    logger.info(
        "Extracted '%s': %d page(s), %d chars.",
        path.name, result.page_count, result.char_count,
    )
    return result
