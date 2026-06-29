"""
services/rag.py — EduMind OS v3.7
Retrieval-Augmented Generation pipeline.

Flow
----
  1. Encode the question into a vector (sentence-transformers).
  2. Search ChromaDB for top_k nearest chunks (optionally filtered by document).
  3. Detect whether the question is written in Vietnamese.
  4. Build a structured RAG prompt that instructs the LLM to:
       a. Answer ONLY from the provided context.
       b. Use [p. X] inline citations.
       c. Respond in the same language as the question.
  5. Call Ollama via LLMClient.generate() (circuit-breaker protected).
  6. Parse citations from the answer to attach source metadata.
  7. Return a QAResponse with answer + sources list.

Citation format
---------------
  The LLM is instructed to write citations as:  [p. 3]  or  [p.3]
  The source list is built from ChromaDB hits whose page_num matches.
"""

from __future__ import annotations

import logging
import re
from typing import Optional

from models import QAResponse, QASource
from services.circuit_breaker import CircuitOpenError
from services.embedder import Embedder
from services.llm_client import get_llm_client
from services.vector_store import SearchHit, VectorStore
from config import RAG_MAX_CHUNK_CHARS

logger = logging.getLogger(__name__)


# ── Vietnamese detection ───────────────────────────────────────────────────────

# Comprehensive set of Vietnamese-specific diacritical characters
_VN_PATTERN = re.compile(
    r"[àáạảãâầấậẩẫăằắặẳẵ"
    r"èéẹẻẽêềếệểễ"
    r"ìíịỉĩ"
    r"òóọỏõôồốộổỗơờớợởỡ"
    r"ùúụủũưừứựửữ"
    r"ỳýỵỷỹ"
    r"đ"
    r"ÀÁẠẢÃÂẦẤẬẨẪĂẰẮẶẲẴ"
    r"ÈÉẸẺẼÊỀẾỆỂỄ"
    r"ÌÍỊỈĨ"
    r"ÒÓỌỎÕÔỒỐỘỔỖƠỜỚỢỞỠ"
    r"ÙÚỤỦŨƯỪỨỰỬỮ"
    r"ỲÝỴỶỸĐ]",
    re.UNICODE,
)


def _is_vietnamese(text: str) -> bool:
    """Return True if the text contains Vietnamese diacritical characters."""
    return bool(_VN_PATTERN.search(text))


# ── Prompt builder ─────────────────────────────────────────────────────────────

# Characters per chunk shown in context (prevent prompt overflowing token limit)
_MAX_CHUNK_CHARS = RAG_MAX_CHUNK_CHARS


def _build_rag_prompt(
    question: str,
    hits: list[SearchHit],
    is_vietnamese: bool,
    chat_history: Optional[list[dict]] = None,
) -> str:
    """
    Build a complete RAG prompt for the LLM.

    Each context block is prefixed with a source label that includes
    the filename and page number, so the LLM can produce correct [p. X] citations.
    """
    # ── Context blocks ─────────────────────────────────────────────────────────
    context_blocks: list[str] = []
    for idx, hit in enumerate(hits, start=1):
        page_label = f"p. {hit.page_num}" if hit.page_num > 0 else "unknown page"
        snippet    = hit.text[:_MAX_CHUNK_CHARS].strip()
        context_blocks.append(
            f"[Source {idx} — {hit.filename}, {page_label}]\n{snippet}"
        )

    context = "\n\n" + "\n\n---\n\n".join(context_blocks) + "\n"

    history_blocks = ""
    if chat_history:
        history_blocks = "\n\nLỊCH SỬ TRÒ CHUYỆN GẦN ĐÂY:\n" if is_vietnamese else "\n\nRECENT CHAT HISTORY:\n"
        for msg in chat_history:
            role = "User" if msg.get("role") == "user" else "Assistant"
            history_blocks += f"{role}: {msg.get('content')}\n"

    # ── Full prompt ────────────────────────────────────────────────────────────
    if is_vietnamese:
        prompt = f"""\
Bạn là một trợ lý học tập chuyên nghiệp. Hãy ƯU TIÊN trả lời câu hỏi DỰA VÀO phần NGỮ CẢNH được cung cấp bên dưới.

QUY TẮC QUAN TRỌNG:
1. NẾU NGỮ CẢNH CÓ THÔNG TIN: Hãy trả lời hoàn toàn dựa vào ngữ cảnh và MỌI thông tin đưa ra phải kèm theo trích dẫn đúng định dạng [p. X] (X là số trang ở nhãn nguồn).
2. NẾU NGỮ CẢNH KHÔNG CÓ THÔNG TIN: Bắt buộc mở đầu câu trả lời bằng: "Tài liệu bạn tải lên không chứa thông tin này, nhưng theo kiến thức chung: " sau đó trả lời bằng kiến thức của bạn. TUYỆT ĐỐI KHÔNG dùng trích dẫn [p. X].
3. KHÔNG BAO GIỜ trộn lẫn cả hai cách trên trong cùng một câu trả lời. Chỉ chọn 1 trong 2.
4. Trả lời bằng tiếng Việt một cách tự nhiên.{history_blocks}

NGỮ CẢNH:
{context}
CÂU HỎI: {question}

CÂU TRẢ LỜI (sử dụng trích dẫn [p. X]):"""
    else:
        prompt = f"""\
You are a focused study assistant. Answer the question PRIMARILY using the information provided in the context below.

IMPORTANT RULES:
1. IF CONTEXT HAS INFO: Answer strictly based on the context and include an inline citation [p. X] for every claim.
2. IF CONTEXT LACKS INFO: You MUST start your answer with "The uploaded document does not contain this information, but based on general knowledge: " and then use your own knowledge. DO NOT use [p. X] citations.
3. NEVER mix both approaches in a single response. Choose only one.
4. Respond in English.{history_blocks}

CONTEXT:
{context}
QUESTION: {question}

ANSWER (use [p. X] citations):"""

    return prompt


# ── Answer post-processing ─────────────────────────────────────────────────────

# Match citations like [p. 3], [p.3], [p. 12]
_CITATION_RE = re.compile(r"\[p\.?\s*(\d+)\]", re.IGNORECASE)


def _extract_cited_pages(answer: str) -> set[int]:
    """Extract all page numbers cited in the LLM answer."""
    return {int(m) for m in _CITATION_RE.findall(answer)}


def _build_sources(
    hits:        list[SearchHit],
    cited_pages: set[int],
    answer_text: str,
) -> list[QASource]:
    """
    Build the QASource list.

    If the LLM used the General Knowledge fallback, return no sources.
    Otherwise, return only the sources that were cited.
    """
    # Detect if the LLM used the general knowledge fallback
    fallback_vi = "tài liệu bạn tải lên không chứa thông tin này"
    fallback_en = "the uploaded document does not contain this information"
    if fallback_vi in answer_text.lower() or fallback_en in answer_text.lower():
        return []

    seen: set[str] = set()   # deduplicate by (document_id, page)
    sources: list[QASource] = []

    # If no pages were cited and it's not a fallback, we still return empty sources
    # because the context wasn't explicitly used.
    candidates = [h for h in hits if h.page_num in cited_pages]

    for hit in candidates:
        key = f"{hit.document_id}:{hit.page_num}"
        if key in seen:
            continue
        seen.add(key)
        sources.append(
            QASource(
                document_id=hit.document_id,
                filename=hit.filename,
                page=hit.page_num if hit.page_num > 0 else None,
                snippet=hit.text[:200].strip(),
            )
        )
    return sources


# ── Public API ─────────────────────────────────────────────────────────────────

async def _normalize_query(question: str) -> str:
    """
    Disabled: Immediately return the input question to prevent hallucinations
    where proper nouns are translated into common words, and to reduce latency.
    """
    return question


async def answer(
    question:     str,
    document_id:  Optional[str] = None,
    top_k:        int           = 5,
    chat_history: Optional[list[dict]] = None,
) -> QAResponse:
    """
    Full RAG pipeline: retrieve → prompt → generate → return QAResponse.

    Args:
        question:    The user's question (any language).
        document_id: If provided, restrict search to this document only.
        top_k:       Number of chunks to retrieve from ChromaDB.

    Raises:
        CircuitOpenError: Ollama circuit is OPEN → caller should return 503.
        ValueError:       ChromaDB is empty (no documents uploaded yet).
        RuntimeError:     LLM or embedding failure.
    """
    # ── Step 0: Normalize query ────────────────────────────────────────────────
    normalized_question = await _normalize_query(question)
    if normalized_question.lower() != question.lower():
        logger.info("RAG: query normalized: '%s' -> '%s'", question, normalized_question)

    # ── Step 1: Embed the question ─────────────────────────────────────────────
    logger.debug("RAG: encoding question (%d chars)", len(normalized_question))
    query_vec = Embedder.get().encode_one(normalized_question)

    # ── Step 2: Retrieve relevant chunks ──────────────────────────────────────
    where_filter = {"document_id": document_id} if document_id else None
    search_result = VectorStore.get().search(
        query_embedding=query_vec,
        n_results=top_k,
        where=where_filter,
    )

    if search_result.is_empty:
        msg = (
            "Không tìm thấy nội dung liên quan trong tài liệu."
            if _is_vietnamese(normalized_question)
            else "No relevant content found in the uploaded documents."
        )
        return QAResponse(
            answer=msg,
            sources=[],
            cached=False,
        )

    hits = search_result.hits
    logger.info(
        "RAG: retrieved %d chunk(s) (best score=%.3f)",
        len(hits), hits[0].score if hits else 0,
    )

    # ── Step 3: Detect language ────────────────────────────────────────────────
    is_vi = _is_vietnamese(normalized_question)
    logger.debug("RAG: question language → %s", "Vietnamese" if is_vi else "English")

    # ── Step 4: Build prompt ───────────────────────────────────────────────────
    prompt = _build_rag_prompt(normalized_question, hits, is_vi, chat_history)
    logger.debug("RAG: prompt length = %d chars", len(prompt))

    # ── Step 5: Generate answer ────────────────────────────────────────────────
    # CircuitOpenError propagates to the route layer → HTTP 503
    llm    = get_llm_client()
    answer_text = await llm.generate(prompt)

    logger.info(
        "RAG: answer generated (%d chars).", len(answer_text),
    )

    # ── Step 6: Extract citations & build sources ──────────────────────────────
    cited_pages = _extract_cited_pages(answer_text)
    sources     = _build_sources(hits, cited_pages, answer_text)

    return QAResponse(
        answer=answer_text.strip(),
        sources=sources,
        cached=False,
    )
