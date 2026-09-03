"""Tests for ingestion file loading utilities."""

from __future__ import annotations

from pathlib import Path

import pytest

from contextunity.brain.ingestion import (
    LoadedFile,
    iter_files,
    load_text_files,
    read_text_file,
)
from contextunity.brain.ingestion.plugins import QAPlugin, TextPlugin


class TestIterFiles:
    """Tests for iter_files function."""

    def test_returns_empty_for_nonexistent_directory(self) -> None:
        result = list(iter_files(Path("/nonexistent/path")))
        assert result == []

    def test_filters_by_extension(self, tmp_path: Path) -> None:
        # Create test files
        (tmp_path / "doc.txt").write_text("txt content")
        (tmp_path / "doc.md").write_text("md content")
        (tmp_path / "doc.json").write_text("{}")

        result = list(iter_files(tmp_path, extensions=(".txt", ".md")))
        names = {p.name for p in result}

        assert names == {"doc.txt", "doc.md"}

    def test_skips_ineligible_file_patterns_by_default(self, tmp_path: Path) -> None:
        for filename in (
            "~$document.txt",
            ".hidden.txt",
            "__pycache__.txt",
            "file.tmp",
            "file.bak",
            "file.swp",
        ):
            (tmp_path / filename).write_text("skip")
        for filename in ("document.txt", "readme.md", "data.json", "test_file.py"):
            (tmp_path / filename).write_text("keep")

        result = list(iter_files(tmp_path, extensions=(".txt", ".md", ".json", ".py")))
        names = {p.name for p in result}

        assert names == {"document.txt", "readme.md", "data.json", "test_file.py"}

    def test_includes_hidden_when_disabled(self, tmp_path: Path) -> None:
        (tmp_path / "visible.txt").write_text("content")
        (tmp_path / ".hidden.txt").write_text("hidden")

        result = list(iter_files(tmp_path, extensions=(".txt",), skip_hidden=False))
        names = {p.name for p in result}

        assert ".hidden.txt" in names

    def test_recursive_mode(self, tmp_path: Path) -> None:
        subdir = tmp_path / "subdir"
        subdir.mkdir()
        (tmp_path / "root.txt").write_text("root")
        (subdir / "nested.txt").write_text("nested")

        # Non-recursive
        result = list(iter_files(tmp_path, extensions=(".txt",), recursive=False))
        assert len(result) == 1
        assert result[0].name == "root.txt"

        # Recursive
        result = list(iter_files(tmp_path, extensions=(".txt",), recursive=True))
        names = {p.name for p in result}
        assert names == {"root.txt", "nested.txt"}

    def test_returns_sorted_paths(self, tmp_path: Path) -> None:
        (tmp_path / "c.txt").write_text("c")
        (tmp_path / "a.txt").write_text("a")
        (tmp_path / "b.txt").write_text("b")

        result = list(iter_files(tmp_path, extensions=(".txt",)))
        names = [p.name for p in result]

        assert names == ["a.txt", "b.txt", "c.txt"]


class TestReadTextFile:
    """Tests for read_text_file function."""

    def test_reads_utf8_file(self, tmp_path: Path) -> None:
        file_path = tmp_path / "utf8.txt"
        file_path.write_text("Hello 世界", encoding="utf-8")

        result = read_text_file(file_path)

        assert result is not None
        assert result.content == "Hello 世界"
        assert result.encoding == "utf-8"
        assert result.path == file_path

    def test_falls_back_to_cp1252(self, tmp_path: Path) -> None:
        file_path = tmp_path / "cp1252.txt"
        # Write bytes that are valid cp1252 but invalid utf-8
        file_path.write_bytes("Caf\xe9".encode("cp1252"))

        result = read_text_file(file_path)

        assert result is not None
        assert "Caf" in result.content
        assert result.encoding in ("cp1252", "utf-8+ignore")

    def test_returns_none_for_nonexistent_file(self, tmp_path: Path) -> None:
        result = read_text_file(tmp_path / "nonexistent.txt")
        assert result is None

    def test_custom_encodings(self, tmp_path: Path) -> None:
        file_path = tmp_path / "custom.txt"
        file_path.write_text("test", encoding="utf-8")

        result = read_text_file(file_path, encodings=("utf-8",))

        assert result is not None
        assert result.encoding == "utf-8"


class TestLoadTextFiles:
    """Tests for load_text_files function."""

    def test_loads_all_matching_files(self, tmp_path: Path) -> None:
        (tmp_path / "a.txt").write_text("content a")
        (tmp_path / "b.txt").write_text("content b")
        (tmp_path / "c.json").write_text("{}")

        result = load_text_files(tmp_path, extensions=(".txt",))

        assert len(result) == 2
        contents = {f.content for f in result}
        assert contents == {"content a", "content b"}

    def test_returns_empty_for_nonexistent_dir(self) -> None:
        result = load_text_files(Path("/nonexistent"))
        assert result == []

    def test_applies_transform_function(self, tmp_path: Path) -> None:
        (tmp_path / "test.txt").write_text("hello")

        def transform(loaded: LoadedFile) -> LoadedFile:
            return LoadedFile(
                path=loaded.path,
                content=loaded.content.upper(),
                encoding=loaded.encoding,
            )

        result = load_text_files(tmp_path, extensions=(".txt",), transform=transform)

        assert [loaded.content for loaded in result] == ["HELLO"]

    def test_skips_none_from_transform(self, tmp_path: Path) -> None:
        (tmp_path / "keep.txt").write_text("keep")
        (tmp_path / "skip.txt").write_text("skip")

        def transform(loaded: LoadedFile) -> LoadedFile | None:
            if "skip" in loaded.content:
                return None
            return loaded

        result = load_text_files(tmp_path, extensions=(".txt",), transform=transform)

        assert [loaded.content for loaded in result] == ["keep"]


class TestPublicPluginLoading:
    """Public plugin composition through the loader mixin."""

    def test_text_plugin_loads_normalized_visible_source(self, tmp_path: Path) -> None:
        (tmp_path / "source.txt").write_text("Kyiv\u2014Ukraine")
        (tmp_path / ".ignored.txt").write_text("ignored")

        result = TextPlugin().load(str(tmp_path))

        assert [(item.content, item.source_type, item.metadata) for item in result] == [
            ("Kyiv--Ukraine", "knowledge", {"title": "source"})
        ]

    @pytest.mark.parametrize(
        ("source_dir_name", "expected_content"),
        [
            ("qa", "primary transcript"),
            ("q&a", "fallback transcript"),
            (None, None),
        ],
    )
    def test_qa_plugin_loads_primary_or_fallback_source_without_mutating_missing_path(
        self,
        tmp_path: Path,
        source_dir_name: str | None,
        expected_content: str | None,
    ) -> None:
        if source_dir_name is not None:
            source_dir = tmp_path / source_dir_name
            source_dir.mkdir()
            _ = (source_dir / "session.txt").write_text(expected_content or "")

        result = QAPlugin().load(str(tmp_path / "qa"))

        if expected_content is None:
            assert result == []
            assert not (tmp_path / "qa").exists()
        else:
            assert [(item.content, item.source_type) for item in result] == [
                (expected_content, "qa")
            ]
