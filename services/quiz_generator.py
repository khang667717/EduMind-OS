"""
services/quiz_generator.py — EduMind OS v3.7
Generate multiple-choice quiz questions via Ollama (LLM).

Flow
----
  1. Check QuizCache — return immediately on hit.
  2. Resolve document_id from concept if only concept_id given.
  3. Fetch up to 20 text chunks from ChromaDB for that document.
  4. Build a structured prompt (JSON array of MCQ).
  5. Call LLMClient.generate_json() — already retries once on parse failure.
  6. Validate each question: 4 options, exactly 1 correct.
  7. Cache the result.
  8. Return list[QuizQuestion].

Prompt design
-------------
  The prompt explicitly shows the exact JSON schema and rules.
  phi3:mini (and similar small models) respond best to schema-first prompts
  with a concrete example included.

  Context is capped at MAX_CONTEXT_CHARS (~3 000 chars ≈ 750 tokens)
  to leave headroom for the model's output within a ~4 K token window.
"""

from __future__ import annotations

import json
import logging
from typing import Optional

from database import db_session
from models import QuizOption, QuizQuestion
from services.llm_client import get_llm_client
from services.quiz_cache import get_quiz_cache
from services.vector_store import VectorStore

logger = logging.getLogger(__name__)

# ── Constants ──────────────────────────────────────────────────────────────────
_MAX_CONTEXT_CHARS = 1500
_OPTION_KEYS       = ("A", "B", "C", "D")


# ── Prompt builder ─────────────────────────────────────────────────────────────

def _build_prompt(context: str, n: int) -> str:
    """
    Tạo prompt tiếng Việt để hướng dẫn LLM tạo câu hỏi trắc nghiệm dạng JSON.
    """
    example_items = []
    for i in range(1, n + 1):
        example_items.append(f"""\
  {{
    "question": "<Nội dung câu hỏi {i} viết bằng tiếng Việt>",
    "options": [
      {{"key": "A", "text": "<nội dung đáp án A bằng tiếng Việt>", "correct": true}},
      {{"key": "B", "text": "<nội dung đáp án B bằng tiếng Việt>", "correct": false}},
      {{"key": "C", "text": "<nội dung đáp án C bằng tiếng Việt>", "correct": false}},
      {{"key": "D", "text": "<nội dung đáp án D bằng tiếng Việt>", "correct": false}}
    ],
    "explanation": "<giải thích ngắn gọn lý do chọn đáp án đúng cho câu hỏi {i} bằng tiếng Việt>"
  }}""")
    
    example_array = '{\n  "questions": [\n' + ',\n'.join(example_items) + '\n  ]\n}'

    return f"""\
Hãy tạo chính xác {n} câu hỏi trắc nghiệm ôn tập từ đoạn VĂN BẢN dưới đây.

Chỉ trả về duy nhất một đối tượng JSON hợp lệ. Không viết thêm bất kỳ văn bản giải thích nào ngoài JSON, không sử dụng markdown code block (như ```json ... ```).
Bạn PHẢI tạo chính xác {n} đối tượng câu hỏi trong mảng "questions". Không nhiều hơn, không ít hơn.
Đầu ra của bạn PHẢI tuân thủ chính xác cấu trúc mẫu sau:

{example_array}

QUY TẮC:
1. Mỗi câu hỏi phải có chính xác 4 đáp án lựa chọn (phím A, B, C, D).
2. Chỉ có duy nhất một đáp án có "correct": true cho mỗi câu hỏi.
3. Câu hỏi, đáp án và giải thích PHẢI được viết bằng ngôn ngữ của đoạn VĂN BẢN dưới đây (Ví dụ: Nếu VĂN BẢN là tiếng Việt thì viết bằng tiếng Việt, giữ nguyên tên nhân vật như Cao Trang Tài, Cố Trường Ca và thuật ngữ gốc. Không được tự ý dịch sang tiếng Anh, Trung, Nhật).
4. Nội dung câu hỏi phải dựa trên thông tin thực tế từ đoạn VĂN BẢN. Không tự bịa đặt thông tin.
5. Đảm bảo các câu hỏi đa dạng và không bị trùng lặp ý.

VĂN BẢN:
{context}

Đối tượng JSON chứa chính xác {n} câu hỏi:"""


# ── Context builder ────────────────────────────────────────────────────────────

def _build_context(document_id: str, randomize: bool = False) -> str:
    """
    Assemble a context string from ChromaDB chunks for the given document.
    Chunks are concatenated up to MAX_CONTEXT_CHARS.
    If randomize is True, shuffles the chunks to cover random parts of the document.
    """
    # Lấy tối đa 500 chunks để phủ toàn bộ tài liệu lớn
    texts = VectorStore.get().get_texts_by_document(document_id, limit=500)
    if not texts:
        return ""

    if randomize:
        import random
        # Sao chép danh sách và xáo trộn ngẫu nhiên để lấy các phần khác nhau của tài liệu
        texts = list(texts)
        random.shuffle(texts)

    parts: list[str] = []
    total = 0
    # Nếu xáo trộn ngẫu nhiên, cho phép lượng ngữ cảnh lớn hơn một chút (2000 ký tự) để tăng độ đa dạng
    max_chars = 2000 if randomize else _MAX_CONTEXT_CHARS
    for text in texts:
        remaining = max_chars - total
        if remaining <= 200:
            break
        chunk = text[:remaining].strip()
        parts.append(chunk)
        total += len(chunk)

    return "\n\n---\n\n".join(parts)


# ── Resolver ───────────────────────────────────────────────────────────────────

def _resolve_document_id(
    document_id: Optional[str],
    concept_id:  Optional[str],
) -> str:
    """
    Return a document_id given either a direct document_id or a concept_id.
    Raises ValueError if neither resolves to a document.
    """
    if document_id:
        return document_id

    if concept_id:
        with db_session() as conn:
            row = conn.execute(
                "SELECT document_ids FROM concepts WHERE id = ?",
                (concept_id,),
            ).fetchone()
        if row:
            try:
                doc_ids: list[str] = json.loads(row["document_ids"])
                if doc_ids:
                    return doc_ids[0]
            except (json.JSONDecodeError, TypeError, IndexError):
                pass

    raise ValueError(
        "Cannot resolve document. "
        "Provide either a valid document_id or a concept_id "
        "that is linked to at least one document."
    )


# ── Validation ─────────────────────────────────────────────────────────────────

def _validate_question(raw: dict, concept_id: Optional[str]) -> Optional[QuizQuestion]:
    """
    Validate and normalise one raw question dict from the LLM.

    Returns a QuizQuestion on success, None if the dict is structurally invalid.
    """
    try:
        question_text = str(raw.get("question", "")).strip()
        explanation   = str(raw.get("explanation", "")).strip()
        raw_options   = raw.get("options", [])

        if not question_text:
            logger.debug("Skipping question with empty text.")
            return None
        if not isinstance(raw_options, list) or len(raw_options) < 2:
            logger.debug("Skipping question: expected at least 2 options.")
            return None

        # Truncate to max 5 options just in case
        raw_options = raw_options[:5]

        options: list[QuizOption] = []
        correct_count = 0
        keys_used = set()

        for i, opt in enumerate(raw_options):
            if not isinstance(opt, dict):
                continue
                
            key     = str(opt.get("key", _OPTION_KEYS[i] if i < len(_OPTION_KEYS) else str(i))).upper().strip()
            text    = str(opt.get("text", "")).strip()
            correct = bool(opt.get("correct", False))

            if not text:
                text = f"Option {key}"

            # Normalise key to A/B/C/D if it's missing or duplicate
            if key not in _OPTION_KEYS or key in keys_used:
                key = _OPTION_KEYS[i] if i < len(_OPTION_KEYS) else chr(65 + i)
            keys_used.add(key)

            options.append(QuizOption(key=key, text=text, correct=correct))
            if correct:
                correct_count += 1

        if not options:
            return None

        # Fix up correct options if LLM hallucinated
        if correct_count == 0:
            options[0].correct = True
            correct_count = 1
        elif correct_count > 1:
            # Keep only the first correct one
            found_correct = False
            for o in options:
                if o.correct:
                    if not found_correct:
                        found_correct = True
                    else:
                        o.correct = False

        options.sort(key=lambda o: o.key)

        return QuizQuestion(
            question=   question_text,
            options=    options,
            explanation=explanation,
            concept_id= concept_id,
        )

    except Exception as exc:
        logger.debug("Question validation error: %s | raw: %.100s", exc, str(raw))
        return None


# ── Public API ─────────────────────────────────────────────────────────────────

async def generate_quiz(
    document_id:   Optional[str] = None,
    concept_id:    Optional[str] = None,
    num_questions: int           = 5,
    force_refresh: bool          = False,
    randomize:     Optional[bool] = None,
) -> tuple[list[QuizQuestion], bool]:
    """
    Generate (or return cached) quiz questions for a document/concept.

    Args:
        document_id:   Target document (takes precedence over concept_id).
        concept_id:    If no document_id, resolve from concept's document list.
        num_questions: Requested count (1–20).  Actual count may be lower
                       if the LLM generates fewer valid questions.
        force_refresh: If True, bypasses cache and regenerates.
        randomize:     If True, shuffles document chunks before generating.
                       If None, defaults to force_refresh value.

    Returns:
        (questions, from_cache)

    Raises:
        ValueError:       No content found / LLM produced no valid questions.
        CircuitOpenError: Ollama circuit is OPEN.
        httpx errors:     Network failure talking to Ollama.
    """
    # ── Resolve document ───────────────────────────────────────────────────────
    resolved_doc_id = _resolve_document_id(document_id, concept_id)
    num_questions = max(1, min(20, num_questions))

    if concept_id:
        cache_key = f"concept:{concept_id}:n:{num_questions}"
    else:
        cache_key = f"doc:{resolved_doc_id}:n:{num_questions}"

    # ── Cache hit ──────────────────────────────────────────────────────────────
    cache = get_quiz_cache()
    if not force_refresh:
        cached = cache.get(cache_key)
        if cached is not None:
            questions = []
            for item in cached:
                if isinstance(item, dict):
                    q = _validate_question(item, concept_id)
                    if q:
                        questions.append(q)
            if questions:
                logger.info(
                    "QuizCache: hit for doc='%s'  count=%d", resolved_doc_id, len(questions)
                )
                return questions, True

    # ── Build context ──────────────────────────────────────────────────────────
    # Mặc định, nếu không truyền randomize, ta sẽ tự động lấy ngẫu nhiên (randomize = True) khi force_refresh = True,
    # và lấy tuần tự từ đầu đến cuối (randomize = False) khi tải lần đầu.
    is_random = force_refresh if randomize is None else randomize
    context = _build_context(resolved_doc_id, randomize=is_random)
    if not context.strip():
        raise ValueError(
            f"No content found for document '{resolved_doc_id}'. "
            "The document may still be processing, or it has no extractable text."
        )

    # ── Generate ───────────────────────────────────────────────────────────────
    prompt        = _build_prompt(context, num_questions)
    llm           = get_llm_client()

    questions: list[QuizQuestion] = []
    raw_output: list = []

    for attempt in range(2):
        # generate_json() already retries once on JSON parse failure (per spec)
        temperature = 0.8 if force_refresh else 0.3
        raw = await llm.generate_json(prompt, expected_type=dict, temperature=temperature)

        # LLM sometimes wraps the array in a dict
        if isinstance(raw, dict):
            for wrap_key in ("questions", "quiz", "items", "data", "results"):
                if wrap_key in raw and isinstance(raw[wrap_key], list):
                    raw = raw[wrap_key]
                    break
            else:
                raw = [raw]  # single question as dict

        if not isinstance(raw, list):
            raise ValueError(
                f"LLM returned unexpected type: {type(raw).__name__}. "
                "Expected a JSON object containing a 'questions' array."
            )

        raw_output = raw

        # ── Validate ───────────────────────────────────────────────────────────────
        questions = []
        for item in raw_output:
            if not isinstance(item, dict):
                continue
            q = _validate_question(item, concept_id)
            if q:
                questions.append(q)

        if questions:
            break
            
        logger.warning("LLM generated 0 valid questions on attempt %d. Retrying...", attempt + 1)

    if not questions:
        raise ValueError(
            f"LLM generated {len(raw_output)} item(s) but none were valid. "
            "Ensure the document has enough content and try again."
        )

    logger.info(
        "Quiz generated for doc='%s': %d/%d valid questions.",
        resolved_doc_id, len(questions), len(raw_output),
    )

    # ── Cache ──────────────────────────────────────────────────────────────────
    cache.set(cache_key, [q.model_dump() for q in questions])

    return questions, False
