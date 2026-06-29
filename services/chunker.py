"""
services/chunker.py — EduMind OS v3.7
Sentence-aware text chunker with abbreviation-safe splitting.

Algorithm
---------
1. Protect known abbreviations by replacing their trailing period with a
   NUL-byte placeholder (\\x00), preventing false sentence boundaries.
2. Split protected text on [.!?] + whitespace + uppercase letter.
3. Restore placeholders.
4. Slide a window of ~CHUNK_WORDS over the sentence list, carrying
   ~CHUNK_OVERLAP_WORDS of overlap from the previous chunk.

Abbreviations handled (per spec + extras)
------------------------------------------
  Titles   : Dr, Mr, Ms, Mrs, Jr, Sr, Prof, Rev, Hon
  Gov/Mil  : Gov, Sen, Rep, Gen, Col, Capt, Lt, Sgt
  Common   : vs, etc, al, fig, Fig, St, Ave, Dept, Vol, vol,
             pp, ed, Ed, No, Sec, Eq
  Academic : e.g, i.e, cf, viz
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

from config import CHUNK_WORDS, CHUNK_OVERLAP_SENTENCES
from services.extractor import ExtractedPage

logger = logging.getLogger(__name__)

# ── Constants ──────────────────────────────────────────────────────────────────

#: Placeholder character that replaces protected periods during splitting.
_PLACEHOLDER = '\x00'

#: All abbreviations whose trailing period must NOT trigger a sentence split.
#: Entries that already contain a dot (e.g. 'e.g') represent the full form
#: without the trailing period (i.e. the regex will match 'e.g.').
ABBREVIATIONS: frozenset[str] = frozenset({
    # Titles & honorifics
    'Dr', 'Mr', 'Ms', 'Mrs', 'Jr', 'Sr', 'Prof', 'Rev', 'Hon',
    # Government & military
    'Gov', 'Sen', 'Rep', 'Gen', 'Col', 'Capt', 'Lt', 'Sgt',
    # Common English
    'vs', 'etc', 'al', 'fig', 'Fig', 'St', 'Ave', 'Dept',
    'Vol', 'vol', 'pp', 'ed', 'Ed', 'No', 'Sec', 'Eq',
    # Latin / academic (internal dot already present)
    'e.g', 'i.e', 'cf', 'viz',
})

# Pre-compile one pattern per abbreviation at module load time for speed.
_ABBREV_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r'(?<!\w)' + re.escape(abbrev) + r'\.')
    for abbrev in ABBREVIATIONS
]

# Sentence boundary: punctuation followed by whitespace + uppercase letter.
_SENTENCE_BOUNDARY = re.compile(r'(?<=[.!?])\s+(?=[A-Z\u00C0-\u024F])')


# ── Data structures ────────────────────────────────────────────────────────────

@dataclass
class Chunk:
    """A single text chunk ready for embedding."""
    text:       str
    page_num:   int         # approximate page of the first sentence
    start_word: int = 0     # word offset from document start
    end_word:   int = 0


# ── Internal helpers ───────────────────────────────────────────────────────────

def _protect_abbreviations(text: str) -> str:
    """
    Replace the trailing period of each known abbreviation with _PLACEHOLDER.
    Uses pre-compiled patterns for speed.
    """
    for pattern in _ABBREV_PATTERNS:
        # Replace the last char of the match (the '.') with placeholder.
        text = pattern.sub(lambda m: m.group()[:-1] + _PLACEHOLDER, text)
    return text


def _restore_abbreviations(text: str) -> str:
    """Undo _protect_abbreviations."""
    return text.replace(_PLACEHOLDER, '.')


def _split_sentences(text: str) -> list[str]:
    """
    Split *text* into sentences while respecting abbreviations.

    Steps:
      1. Protect known abbreviation periods.
      2. Split on sentence-boundary regex.
      3. Also split on double newlines (paragraph breaks).
      4. Restore placeholders.
      5. Filter empty strings.
    """
    if not text.strip():
        return []

    protected = _protect_abbreviations(text)

    # Primary split: punctuation + whitespace + uppercase
    parts = _SENTENCE_BOUNDARY.split(protected)

    # Secondary split: paragraph breaks within each part
    sentences: list[str] = []
    for part in parts:
        sub_parts = re.split(r'\n{2,}', part)
        sentences.extend(sub_parts)

    # Restore and clean
    cleaned = [_restore_abbreviations(s).strip() for s in sentences]
    return [s for s in cleaned if s]


def _word_count(text: str) -> int:
    return len(re.findall(r'\w+', text))


# ── Public API ─────────────────────────────────────────────────────────────────

def build_chunks(
    pages: list[ExtractedPage],
    chunk_words: int = CHUNK_WORDS,
    overlap_sentences: int = CHUNK_OVERLAP_SENTENCES,
) -> list[Chunk]:
    """
    Build sentence-aware chunks from a list of ExtractedPage objects.

    Args:
        pages:             Per-page extracted text (page_num is 1-indexed).
        chunk_words:       Target chunk size in words (~500 by default).
        overlap_sentences: Overlap size in sentences carried from the previous chunk.

    Returns:
        Ordered list of Chunk objects with approximate page numbers.
    """
    # ── Step 1: Flatten all sentences with their source page number ────────────
    # Each entry: (sentence_text, page_num)
    all_sentences: list[tuple[str, int]] = []
    for page in pages:
        for sent in _split_sentences(page.text):
            all_sentences.append((sent, page.page_num))

    if not all_sentences:
        logger.warning("Chunker received no sentences — returning empty list.")
        return []

    # ── Step 2: Sliding window ─────────────────────────────────────────────────
    chunks: list[Chunk] = []
    i = 0                   # current sentence index
    word_offset = 0         # cumulative word offset for the whole document

    while i < len(all_sentences):
        chunk_sents: list[tuple[str, int]] = []
        current_words = 0
        chunk_start_page = all_sentences[i][1]

        # Accumulate sentences until we reach chunk_words target
        j = i
        while j < len(all_sentences) and current_words < chunk_words:
            sent_text, page_num = all_sentences[j]
            w = _word_count(sent_text)
            chunk_sents.append((sent_text, page_num))
            current_words += w
            j += 1

        if not chunk_sents:
            break  # safety — should not happen

        chunk_text = ' '.join(t for t, _ in chunk_sents)

        chunks.append(Chunk(
            text=chunk_text,
            page_num=chunk_start_page,
            start_word=word_offset,
            end_word=word_offset + current_words,
        ))

        if j == len(all_sentences):
            break

        # ── Step 3: Compute next start position with overlap ───────────────────
        # Step back by overlap_sentences, but ensure we don't go backwards from current i
        sentences_to_rewind = min(len(chunk_sents) - 1, overlap_sentences)
        
        if sentences_to_rewind <= 0:
            sentences_to_rewind = 0
            next_i = j
            overlap_accumulated = 0
        else:
            next_i = j - sentences_to_rewind
            overlap_accumulated = sum(_word_count(t) for t, _ in chunk_sents[-sentences_to_rewind:])

        # Safety guard: always advance by at least one sentence to avoid
        # an infinite loop when a single sentence > chunk_words.
        if next_i <= i:
            next_i = i + 1
            overlap_accumulated = 0  # cannot overlap if we didn't advance

        word_offset += current_words - overlap_accumulated
        i = next_i

    logger.info(
        "Chunker produced %d chunk(s) from %d sentence(s).",
        len(chunks), len(all_sentences),
    )
    return chunks
