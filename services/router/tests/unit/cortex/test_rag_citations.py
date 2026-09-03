"""Public RAG citation and selection contracts."""

from __future__ import annotations

from collections.abc import Callable
from typing import Literal

import pytest

from contextunity.router.modules.retrieval.rag.citations import build_citations
from contextunity.router.modules.retrieval.rag.formatting.citations import format_citations_to_ui
from contextunity.router.modules.retrieval.rag.mmr import mmr_select
from contextunity.router.modules.retrieval.rag.models import Citation, RetrievedDoc


class TestMmrSelect:
    """The public MMR selector preserves retrieval selection contracts."""

    def test_empty_candidates(self) -> None:
        assert mmr_select(query="test", candidates=[], k=5, lambda_mult=0.7) == []

    def test_k_greater_than_candidates_returns_all(self) -> None:
        documents = [
            RetrievedDoc(source_type="book", content="first"),
            RetrievedDoc(source_type="book", content="second"),
        ]

        assert mmr_select(query="test", candidates=documents, k=10, lambda_mult=0.7) == documents

    def test_selects_k_documents(self) -> None:
        documents = [
            RetrievedDoc(source_type="book", content=f"document {index} relevant test content")
            for index in range(5)
        ]

        assert (
            len(mmr_select(query="relevant test", candidates=documents, k=3, lambda_mult=0.7)) == 3
        )

    def test_diverse_selection(self) -> None:
        similar_a = RetrievedDoc(
            source_type="book", content="machine learning algorithms deep neural"
        )
        similar_b = RetrievedDoc(
            source_type="book", content="machine learning algorithms deep neural"
        )
        different = RetrievedDoc(source_type="book", content="quantum physics photon entanglement")

        result = mmr_select(
            query="machine learning",
            candidates=[similar_a, similar_b, different],
            k=2,
            lambda_mult=0.3,
        )

        assert different in result

    def test_relevance_selection(self) -> None:
        relevant = RetrievedDoc(
            source_type="book", content="machine learning algorithms research paper"
        )
        irrelevant = RetrievedDoc(source_type="book", content="cooking recipe pasta garlic bread")

        result = mmr_select(
            query="machine learning",
            candidates=[irrelevant, relevant],
            k=1,
            lambda_mult=1.0,
        )

        assert result == [relevant]


class TestFormatCitationsToUi:
    """The public formatter emits client-safe citation envelopes."""

    def test_video_citation_all_keys(self) -> None:
        cases = [
            (
                Citation(
                    source_type="video",
                    title="Lecture 1",
                    content="transcript",
                    video_id="v123",
                    video_url="https://yt.be/v123",
                    timestamp="01:30",
                    timestamp_seconds=90.0,
                    keywords=["ml"],
                    summary="A lecture",
                    relevance=0.85,
                ),
                {"type": "video", "videoId": "v123", "timestampSeconds": 90, "quote": "transcript"},
            ),
            (
                Citation(
                    source_type="book",
                    title="Fallback Title",
                    content="quote text",
                    book_title="Real Book",
                    chapter="Ch 3",
                    chapter_number=3,
                    page_start=42.0,
                    page_end=45.0,
                ),
                {"type": "book", "title": "Real Book", "pageStart": 42, "pageEnd": 45},
            ),
            (
                Citation(
                    source_type="qa",
                    title="Session Title",
                    content="answer text",
                    question="What is X?",
                    answer="X is Y",
                    session_title="Deep Dive",
                ),
                {"type": "qa", "title": "Deep Dive", "answer": "X is Y"},
            ),
            (
                Citation(
                    source_type="web",
                    title="Article",
                    content="body",
                    url="https://example.com",
                    summary="web summary",
                ),
                {"type": "web", "title": "Article", "summary": "web summary"},
            ),
        ]

        formatted = format_citations_to_ui([citation for citation, _ in cases])

        assert [citation.get("type") for citation in formatted] == [
            "video",
            "book",
            "qa",
            "web",
        ]
        for citation, expected in zip(formatted, (expected for _, expected in cases), strict=True):
            for key, value in expected.items():
                assert citation.get(key) == value

    def test_allowed_types_filter(self) -> None:
        citations = [
            Citation(source_type="video", title="Video", content="v"),
            Citation(source_type="book", title="Book", content="b"),
            Citation(source_type="qa", title="Question", content="q"),
        ]

        result = format_citations_to_ui(citations, allowed_types=["video", "qa"])

        assert [citation.get("type") for citation in result] == ["video", "qa"]

    @pytest.mark.parametrize(
        ("raw_text", "expected"),
        [
            ("It&#39;s a test &amp; more", "It's a test & more"),
            ("Hello ## world ## test", "Hello world test"),
            ("  hello   world  ", "hello world"),
        ],
    )
    def test_public_formatter_cleans_citation_text(self, raw_text: str, expected: str) -> None:
        result = format_citations_to_ui(
            [Citation(source_type="video", title=raw_text, content=raw_text)]
        )

        assert result[0].get("title") == expected
        assert result[0].get("quote") == expected

    @pytest.mark.parametrize(
        ("timestamp_seconds", "timestamp", "expected"),
        [
            (-1.0, None, None),
            (0.0, None, 0),
            (None, "01:30:00", 5400),
            (None, "not:a:timestamp", None),
        ],
    )
    def test_public_formatter_coerces_video_timestamps(
        self,
        timestamp_seconds: float | None,
        timestamp: str | None,
        expected: int | None,
    ) -> None:
        result = format_citations_to_ui(
            [
                Citation(
                    source_type="video",
                    title="Video",
                    content="transcript",
                    timestamp_seconds=timestamp_seconds,
                    timestamp=timestamp,
                )
            ]
        )

        assert result[0].get("timestampSeconds") == expected


class TestBuildCitations:
    """The public citation builder preserves provider evidence and limits."""

    def test_book_citation_built(self) -> None:
        documents = [
            RetrievedDoc(
                source_type="book",
                content="quote text",
                book_title="My Book",
                chapter="Ch 1",
                chapter_number=1,
                page_start=17.0,
                quote="explicit quote",
                keywords=["history"],
                metadata={"provider": "catalog", "evidence_ref": "book:17"},
            ),
            RetrievedDoc(
                source_type="video",
                content="transcript",
                video_id="v1",
                timestamp="01:30",
                summary="video summary",
            ),
            RetrievedDoc(source_type="qa", content="answer", question="Q?", answer="A"),
            RetrievedDoc(source_type="web", content="body", url="https://example.com"),
        ]

        citations = build_citations(documents)

        assert [citation.source_type for citation in citations] == ["book", "video", "qa", "web"]
        assert citations[0].page_start == 17.0
        assert citations[0].metadata == {"provider": "catalog", "evidence_ref": "book:17"}
        assert citations[0].content == "explicit quote"
        assert citations[1].summary == "video summary"
        assert citations[2].answer == "A"
        assert citations[3].url == "https://example.com"

    def test_web_citation_needs_url(self) -> None:
        citations = build_citations([RetrievedDoc(source_type="web", content="text")])

        assert citations == []

    def test_book_deduplication_by_title_and_page(self) -> None:
        documents = [
            RetrievedDoc(source_type="book", content="first", book_title="Book", page_start=10.0),
            RetrievedDoc(
                source_type="book", content="duplicate", book_title="Book", page_start=10.0
            ),
            RetrievedDoc(source_type="video", content="first", video_id="v1", timestamp="01:00"),
            RetrievedDoc(
                source_type="video", content="duplicate", video_id="v1", timestamp="01:00"
            ),
            RetrievedDoc(source_type="qa", content="first", question="What?"),
            RetrievedDoc(source_type="qa", content="duplicate", question="What?"),
            RetrievedDoc(source_type="web", content="first", url="https://a.com"),
            RetrievedDoc(source_type="web", content="duplicate", url="https://a.com"),
        ]

        citations = build_citations(documents)

        assert [citation.content for citation in citations] == ["first", "first", "first", "first"]

    def test_book_limit_enforced(self) -> None:
        documents = [
            RetrievedDoc(source_type="book", content="book", book_title="Book"),
            RetrievedDoc(source_type="video", content="video", video_id="v1"),
            RetrievedDoc(source_type="qa", content="qa", question="Q?"),
            RetrievedDoc(source_type="web", content="web", url="https://example.com"),
        ]

        citations = build_citations(
            documents,
            citations_books=0,
            citations_videos=0,
            citations_qa=0,
            citations_web=0,
        )

        assert citations == []

    def test_custom_builder(self) -> None:
        def build_provider_citation(document: RetrievedDoc) -> Citation | None:
            return Citation(
                source_type="knowledge",
                title="Provider record",
                content=document.content,
                metadata=document.metadata,
            )

        builders: dict[str, Callable[[RetrievedDoc], Citation | None]] = {
            "knowledge": build_provider_citation
        }
        citations = build_citations(
            [RetrievedDoc(source_type="knowledge", content="provider evidence")], builders=builders
        )

        assert citations == [
            Citation(source_type="knowledge", title="Provider record", content="provider evidence")
        ]

    def test_config_defaults_used_when_no_explicit_limits(self) -> None:
        documents = [
            RetrievedDoc(source_type="book", content=f"content {index}", book_title=f"Book {index}")
            for index in range(20)
        ]

        assert len(build_citations(documents)) == 10

    @pytest.mark.parametrize(
        ("source_type", "expected_limit"),
        [("video", 10), ("qa", 10), ("web", 3)],
    )
    def test_config_defaults_apply_to_each_provider_type(
        self, source_type: Literal["video", "qa", "web"], expected_limit: int
    ) -> None:
        if source_type == "video":
            documents = [
                RetrievedDoc(
                    source_type="video",
                    content=f"video {index}",
                    video_id=f"video-{index}",
                )
                for index in range(20)
            ]
        elif source_type == "qa":
            documents = [
                RetrievedDoc(source_type="qa", content=f"answer {index}", question=f"Q{index}")
                for index in range(20)
            ]
        else:
            documents = [
                RetrievedDoc(
                    source_type="web",
                    content=f"web {index}",
                    url=f"https://example.com/{index}",
                )
                for index in range(20)
            ]

        assert len(build_citations(documents)) == expected_limit

    def test_provider_defaults_preserve_empty_fields_and_metadata(self) -> None:
        citations = build_citations([RetrievedDoc(source_type="video", content="transcript")])

        assert citations[0].keywords == []
        assert citations[0].summary == ""
        assert citations[0].metadata == {}

    def test_web_snippet_field_is_used_when_content_and_summary_are_absent(self) -> None:
        citations = build_citations(
            [
                RetrievedDoc(
                    source_type="web",
                    content="",
                    snippet="provider snippet",
                    url="https://example.com/snippet",
                )
            ]
        )

        assert citations[0].summary == "provider snippet"

    def test_qa_missing_question_and_answer(self) -> None:
        documents = [
            RetrievedDoc(source_type="qa", content="answer"),
            RetrievedDoc(source_type="video", content="transcript"),
            RetrievedDoc(source_type="book", content="quote"),
            RetrievedDoc(source_type="web", content="snippet", url="https://example.com"),
        ]

        citations = build_citations(documents)

        assert [
            (citation.source_type, citation.title, citation.content) for citation in citations
        ] == [
            ("qa", "Q&A Session", "answer"),
            ("video", "Video", "transcript"),
            ("book", "Unknown Book", "quote"),
            ("web", "https://example.com", "snippet"),
        ]

        blank_answer = build_citations(
            [RetrievedDoc(source_type="qa", content="fallback answer", question="Q?", answer="   ")]
        )

        assert blank_answer[0].answer == "fallback answer"

    def test_unknown_source_type_skipped(self) -> None:
        citations = build_citations([RetrievedDoc(source_type="unknown", content="data")])

        assert citations == []


pytestmark = pytest.mark.ordinary
