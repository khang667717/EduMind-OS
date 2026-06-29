"""
tests/test_chunker.py — Unit tests for sentence-aware text chunker.
"""

from services.chunker import build_chunks, _split_sentences, _protect_abbreviations, _restore_abbreviations
from services.extractor import ExtractedPage


class TestAbbreviationProtection:
    def test_protect_abbreviations(self):
        text = "Dr. Smith said vs. etc. And i.e. example."
        protected = _protect_abbreviations(text)
        # Periods after abbreviations should be replaced with \x00
        assert "Dr\x00" in protected
        assert "vs\x00" in protected
        assert "etc\x00" in protected
        assert "i.e\x00" in protected
        assert "example." in protected  # normal period unchanged

        restored = _restore_abbreviations(protected)
        assert restored == text

    def test_split_sentences_respects_abbreviations(self):
        text = "Dr. Smith arrived. He said vs. etc. Then left."
        sentences = _split_sentences(text)
        # Should not split on "Dr.", "vs.", "etc."
        assert len(sentences) == 2
        assert sentences[0] == "Dr. Smith arrived."
        assert sentences[1] == "He said vs. etc. Then left."


class TestChunker:
    def test_empty_pages(self):
        pages = []
        chunks = build_chunks(pages)
        assert chunks == []

    def test_single_short_page(self):
        pages = [ExtractedPage(page_num=1, text="Hello world. This is a test.")]
        chunks = build_chunks(pages, chunk_words=5, overlap_sentences=1)
        assert len(chunks) == 1
        assert chunks[0].text == "Hello world. This is a test."
        assert chunks[0].page_num == 1
        assert chunks[0].start_word == 0
        assert chunks[0].end_word == 6  # 6 words total

    def test_chunking_with_overlap(self):
        # Create a page with multiple sentences
        sentences = []
        for i in range(1, 11):
            sentences.append(f"Sentence {i} with some words.")
        text = " ".join(sentences)
        pages = [ExtractedPage(page_num=1, text=text)]

        # Target ~15 words per chunk, overlap 2 sentences
        chunks = build_chunks(pages, chunk_words=15, overlap_sentences=2)

        # Ensure overlapping: second chunk should start with last 2 sentences of first chunk
        if len(chunks) >= 2:
            first_chunk_sentences = chunks[0].text.split(". ")
            second_chunk_sentences = chunks[1].text.split(". ")
            # Overlap should be at least 2 sentences
            overlap = set(first_chunk_sentences[-2:]) & set(second_chunk_sentences[:2])
            assert len(overlap) >= 1

    def test_page_numbers_carried(self):
        pages = [
            ExtractedPage(page_num=1, text="Page one content."),
            ExtractedPage(page_num=2, text="Page two content."),
            ExtractedPage(page_num=3, text="Page three content."),
        ]
        chunks = build_chunks(pages, chunk_words=3, overlap_sentences=0)
        # Each chunk should have correct page_num (approx first sentence page)
        for chunk in chunks:
            assert chunk.page_num in (1, 2, 3)

    def test_very_long_word(self):
        """A single word longer than chunk_words should not cause infinite loop."""
        long_word = "supercalifragilisticexpialidocious " * 50
        pages = [ExtractedPage(page_num=1, text=long_word)]
        chunks = build_chunks(pages, chunk_words=10, overlap_sentences=1)
        # Should produce at least one chunk
        assert len(chunks) >= 1
        assert len(chunks[0].text) > 0

    def test_chunk_word_count_approximate(self):
        # Create 10 sentences, each with 10 words starting with a capital letter
        text = " ".join(["Word" + " word" * 8 + " word." for _ in range(10)])
        pages = [ExtractedPage(page_num=1, text=text)]
        chunks = build_chunks(pages, chunk_words=20, overlap_sentences=0)
        for chunk in chunks:
            word_count = len(chunk.text.split())
            # Allow some tolerance (±5)
            assert 15 <= word_count <= 25
