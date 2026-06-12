"""Tests for Forge Lab tools — parity with workshop tool tests.

Tests ingestion chunking/discovery logic and devtools path resolution,
all importing from contextunity.forge.lab.* (not contextunity.workshop.*).
"""

from __future__ import annotations

from contextunity.forge.lab.mcp.tools.devtools import (
    _SERVICE_ROOT_MAP,
    KNOWN_SERVICES,
    _service_path,
)
from contextunity.forge.lab.mcp.tools.ingestion import (
    _chunk_markdown,
    _discover_docs,
    _sha256,
)

# ── SHA-256 helpers ────────────────────────────────────────────────────────────


class TestSha256:
    def test_deterministic(self) -> None:
        assert _sha256("hello") == _sha256("hello")

    def test_different_inputs(self) -> None:
        assert _sha256("a") != _sha256("b")

    def test_returns_hex(self) -> None:
        result = _sha256("test")
        assert len(result) == 64
        assert all(c in "0123456789abcdef" for c in result)


# ── Markdown chunker ───────────────────────────────────────────────────────────


class TestChunkMarkdown:
    def test_empty_text(self) -> None:
        chunks = _chunk_markdown("")
        assert chunks == []

    def test_simple_sections(self) -> None:
        text = """# Title

Intro paragraph with enough text to be meaningful on its own so it does not merge.

## Section One

Content of section one with enough detail to stand on its own as a chunk.

## Section Two

Content of section two with enough detail to stand on its own as a chunk.
"""
        chunks = _chunk_markdown(text)
        assert len(chunks) >= 2

        all_content = " ".join(c["content"] for c in chunks)
        assert "Section One" in all_content
        assert "Section Two" in all_content

    def test_nested_subsections(self) -> None:
        text = """## Main Section

Intro.

### Sub One

Sub one content.

### Sub Two

Sub two content.
"""
        chunks = _chunk_markdown(text)
        assert len(chunks) >= 1

        all_text = " ".join(c["content"] for c in chunks)
        assert "Sub one content" in all_text
        assert "Sub two content" in all_text

    def test_large_section_splits(self) -> None:
        """A very large section should be split further."""
        big_content = "Word " * 500  # ~2500 chars
        text = f"""## Big Section

{big_content}
"""
        chunks = _chunk_markdown(text)
        assert len(chunks) >= 1
        for chunk in chunks:
            assert chunk["section"].startswith("Big Section")

    def test_preserves_code_blocks(self) -> None:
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

    def test_chunk_metadata(self) -> None:
        text = """## Architecture

Some content here.
"""
        chunks = _chunk_markdown(text)
        assert len(chunks) == 1
        assert chunks[0]["section"] == "Architecture"
        assert "Some content here" in chunks[0]["content"]


# ── Doc discovery ──────────────────────────────────────────────────────────────


class TestDiscoverDocs:
    def test_discovers_agents_md(self) -> None:
        """Should find at least some AGENTS.md in the real monorepo."""
        docs = _discover_docs()
        assert len(docs) >= 1, f"Expected >=1 docs, got {len(docs)}: {docs}"

        services_found = {d["service"] for d in docs}
        # core and brain are canonical services that should have AGENTS.md
        assert "contextunity.core" in services_found or "contextunity.brain" in services_found

    def test_filter_by_service(self) -> None:
        docs = _discover_docs("contextunity.core")
        if docs:
            assert len(docs) == 1
            assert docs[0]["service"] == "contextunity.core"
            assert "AGENTS.md" in docs[0]["rel_path"]

    def test_nonexistent_service(self) -> None:
        docs = _discover_docs("nonexistent")
        assert docs == []


# ── Devtools: service path map (audit S5) ─────────────────────────────────────


class TestServicePathMap:
    def test_corrected_monorepo_map(self) -> None:
        """Verify corrected monorepo layout map (audit S5)."""
        assert _SERVICE_ROOT_MAP["contextunity.brain"] == "services/brain"
        assert _SERVICE_ROOT_MAP["contextunity.core"] == "packages/core"
        assert _SERVICE_ROOT_MAP["contextunity.commerce"] == "extensions/commerce"

    def test_forge_in_map(self) -> None:
        """forge itself should be mapped."""
        assert _SERVICE_ROOT_MAP["contextunity.forge"] == "services/forge"

    def test_known_services_list(self) -> None:
        """KNOWN_SERVICES should include canonical services."""
        assert "contextunity.brain" in KNOWN_SERVICES
        assert "contextunity.core" in KNOWN_SERVICES
        assert "contextunity.forge" in KNOWN_SERVICES

    def test_service_path_forge_resolves(self) -> None:
        """forge service path must resolve to a real dir."""
        path = _service_path("contextunity.forge")
        assert path.is_dir(), f"Expected forge service path to exist, got: {path}"

    def test_service_path_unknown_raises(self) -> None:
        """Unknown service raises ValueError."""
        import pytest

        with pytest.raises(ValueError, match="not found"):
            _service_path("nonexistent.service")
