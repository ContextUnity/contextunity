"""Tests for Forge documentation hashing and Markdown chunking."""

from __future__ import annotations

from contextunity.forge.documentation.sources import chunk_markdown, sha256_text

_chunk_markdown = chunk_markdown
_sha256 = sha256_text


class TestSha256:
    def test_known_sha256_vector(self) -> None:
        expected = "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824"
        assert _sha256("hello") == expected


class TestChunkMarkdown:
    def test_empty_text(self) -> None:
        assert _chunk_markdown("") == []

    def test_simple_sections(self) -> None:
        text = """# Title

Intro paragraph with enough text to be meaningful on its own so it does not merge.

## Section One

Content of section one with enough detail to stand on its own as a chunk.

## Section Two

Content of section two with enough detail to stand on its own as a chunk.
"""
        chunks = _chunk_markdown(text)
        assert [chunk["section"] for chunk in chunks] == [
            "Introduction",
            "Section One",
            "Section Two",
        ]
        assert "".join(chunk["content"] for chunk in chunks) == text

    def test_nested_subsections(self) -> None:
        parent = "parent " * 800
        text = f"""## Main Section

{parent}

### Child Section

Child content.
"""
        chunks = _chunk_markdown(text)
        parent_chunks = [chunk for chunk in chunks if chunk["section"] == "Main Section"]
        child_chunks = [chunk for chunk in chunks if "Child content." in chunk["content"]]

        assert parent_chunks
        assert child_chunks
        assert all(chunk["section"] == "Main Section > Child Section" for chunk in child_chunks)
        assert [chunk["section"] for chunk in chunks] == ["Main Section"] * len(parent_chunks) + [
            "Main Section > Child Section"
        ] * len(child_chunks)
        assert "".join(chunk["content"] for chunk in chunks) == text

    def test_large_section_splits(self) -> None:
        big_content = "Word " * 1_000
        text = f"## Big Section\n\n{big_content}\n"
        chunks = _chunk_markdown(text)

        assert chunks
        assert all(chunk["section"] == "Big Section" for chunk in chunks)
        assert "".join(chunk["content"] for chunk in chunks) == text

    def test_oversized_single_paragraph_is_split_without_loss(self) -> None:
        paragraph = "x" * 4_200
        chunks = _chunk_markdown(paragraph)

        assert chunks
        assert all(len(chunk["content"]) <= 4_096 for chunk in chunks)
        assert "".join(chunk["content"] for chunk in chunks) == paragraph

    def test_split_boundary_delimiter_never_exceeds_chunk_limit(self) -> None:
        paragraph = ("x" * 4_096) + "\nrest"
        chunks = _chunk_markdown(paragraph)

        assert "".join(chunk["content"] for chunk in chunks) == paragraph
        assert all(len(chunk["content"]) <= 4_096 for chunk in chunks)

    def test_oversized_paragraph_prefers_complete_lines_then_words(self) -> None:
        lines = [f"line {index} " + ("word " * 500) + "end\n" for index in range(4)]
        contents = [chunk["content"] for chunk in _chunk_markdown("".join(lines))]

        assert "".join(contents) == "".join(lines)
        assert all(len(content) <= 4_096 for content in contents)
        assert all(content.endswith(("\n", " ", "end")) for content in contents)
        assert all(not content.endswith("wor") for content in contents)

    def test_preserves_whitespace_and_indented_markdown_exactly(self) -> None:
        text = "  preamble  \n\n    indented code  \n\n## Section\ncontent  \n"
        chunks = _chunk_markdown(text)

        assert "".join(chunk["content"] for chunk in chunks) == text

    def test_does_not_merge_small_chunks_across_sections(self) -> None:
        text = "## First\nA\n## Second\nB\n"
        chunks = _chunk_markdown(text)

        assert [chunk["section"] for chunk in chunks] == ["First", "Second"]
        assert "".join(chunk["content"] for chunk in chunks) == text

    def test_preserves_code_blocks(self) -> None:
        text = """## Code Example

```python
def hello():
    print("world")
```

Some text after code.
"""
        chunks = _chunk_markdown(text)
        assert [chunk["section"] for chunk in chunks] == ["Code Example"]
        assert "".join(chunk["content"] for chunk in chunks) == text

    def test_chunk_metadata(self) -> None:
        chunks = _chunk_markdown("## Architecture\n\nSome content here.\n")

        assert len(chunks) == 1
        assert chunks[0]["section"] == "Architecture"
        assert "Some content here" in chunks[0]["content"]
