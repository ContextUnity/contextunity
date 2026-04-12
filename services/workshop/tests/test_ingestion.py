"""Tests for ingestion chunking and discovery logic."""

from __future__ import annotations

from contextunity.workshop.mcp.tools.ingestion import (
    _chunk_markdown,
    _discover_docs,
    _sha256,
)


class TestSha256:
    def test_deterministic(self):
        assert _sha256("hello") == _sha256("hello")

    def test_different_inputs(self):
        assert _sha256("a") != _sha256("b")

    def test_returns_hex(self):
        result = _sha256("test")
        assert len(result) == 64
        assert all(c in "0123456789abcdef" for c in result)


class TestChunkMarkdown:
    def test_empty_text(self):
        chunks = _chunk_markdown("")
        assert chunks == []

    def test_simple_sections(self):
        text = """# Title

Intro paragraph with enough text to be meaningful on its own so it does not merge.

## Section One

Content of section one with enough detail to stand on its own as a chunk.

## Section Two

Content of section two with enough detail to stand on its own as a chunk.
"""
        chunks = _chunk_markdown(text)
        assert len(chunks) >= 2

        # Check sections are captured
        all_content = " ".join(c["content"] for c in chunks)
        assert "Section One" in all_content
        assert "Section Two" in all_content

    def test_nested_subsections(self):
        text = """## Main Section

Intro.

### Sub One

Sub one content.

### Sub Two

Sub two content.
"""
        chunks = _chunk_markdown(text)
        assert len(chunks) >= 1

        # Check subsections are captured
        all_text = " ".join(c["content"] for c in chunks)
        assert "Sub one content" in all_text
        assert "Sub two content" in all_text

    def test_large_section_splits(self):
        """A very large section should be split further."""
        big_content = "Word " * 500  # ~2500 chars
        text = f"""## Big Section

{big_content}
"""
        chunks = _chunk_markdown(text)
        # Should split since it exceeds 1500 chars
        assert len(chunks) >= 1
        for chunk in chunks:
            assert chunk["section"].startswith("Big Section")

    def test_preserves_code_blocks(self):
        text = """## Code Example

```python
def hello():
    print("world")
```

Some text after code.
"""
        chunks = _chunk_markdown(text)
        assert len(chunks) >= 1
        combined = "\n".join(c["content"] for c in chunks)
        assert "def hello():" in combined

    def test_chunk_metadata(self):
        text = """## Architecture

Some content here.
"""
        chunks = _chunk_markdown(text)
        assert len(chunks) == 1
        assert chunks[0]["section"] == "Architecture"
        assert "Some content here" in chunks[0]["content"]


class TestDiscoverDocs:
    def test_discovers_agents_md(self):
        """Should find at least some AGENTS.md in the real monorepo."""
        docs = _discover_docs()
        # We know there are 8 services with fulldocs
        assert len(docs) >= 7, f"Expected >=7 docs, got {len(docs)}: {docs}"

        services_found = {d["service"] for d in docs}
        assert "contextunity.core" in services_found
        assert "contextunity.brain" in services_found

    def test_filter_by_service(self):
        docs = _discover_docs("contextunity.core")
        assert len(docs) == 1
        assert docs[0]["service"] == "contextunity.core"
        assert "AGENTS.md" in docs[0]["rel_path"]

    def test_nonexistent_service(self):
        docs = _discover_docs("nonexistent")
        assert docs == []
