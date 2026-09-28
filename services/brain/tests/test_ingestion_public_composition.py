"""Filesystem composition for private ingestion preprocessing."""

from __future__ import annotations

from pathlib import Path

import pytest
from contextunity.core.narrowing import as_str
from contextunity.core.parsing import json_loads
from contextunity.core.types import JsonDict, is_json_dict

from contextunity.brain.core import BrainConfig
from contextunity.brain.ingestion import IngestionConfig, preprocess_to_clean_text
from contextunity.brain.ingestion.plugins.book import plugin as book_plugin


def _persisted_rows(path: Path) -> list[JsonDict]:
    return [
        row
        for line in path.read_text(encoding="utf-8").splitlines()
        if is_json_dict(row := json_loads(line))
    ]


def _pdf_with_chapter_text(text: str) -> bytes:
    stream = f"BT /F1 12 Tf 72 72 Td ({text}) Tj ET".encode()
    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>\nendobj\n",
        b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
        b"5 0 obj\n<< /Length "
        + str(len(stream)).encode()
        + b" >>\nstream\n"
        + stream
        + b"\nendstream\nendobj\n",
    ]
    header = b"%PDF-1.4\n"
    offsets: list[int] = []
    body = header
    for obj in objects:
        offsets.append(len(body))
        body += obj
    xref = b"xref\n0 6\n0000000000 65535 f \n" + b"".join(
        f"{offset:010d} 00000 n \n".encode() for offset in offsets
    )
    return (
        body
        + xref
        + f"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{len(body)}\n%%EOF\n".encode()
    )


def test_book_preprocess_uses_book_plugin_and_persists_real_pdf_chapter(tmp_path: Path) -> None:
    """Configured book preprocessing composes the production PDF parser and writer."""
    pytest.importorskip("fitz", reason="book parser extra is required for real PDF composition")
    source_dir = tmp_path / "source" / "book"
    source_dir.mkdir(parents=True)
    pdf_path = source_dir / "reader_notes.pdf"
    pdf_path.write_bytes(_pdf_with_chapter_text("A real parsed chapter"))
    config = IngestionConfig.model_validate({"paths": {"assets_folder": tmp_path}})

    output_path = preprocess_to_clean_text(
        core_cfg=BrainConfig(), config=config, only_types=["book"], workers=1
    )["book"]
    rows = _persisted_rows(output_path)

    assert [(as_str(row.get("content")), row.get("source_type")) for row in rows] == [
        ("A real parsed chapter", "book")
    ]
    assert rows[0]["metadata"] == {
        "book_title": "Reader Notes",
        "chapter": "Introduction",
        "page_number": 1,
    }


def test_book_preprocess_removes_converter_page_marker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The book fallback parser removes converter separators before persistence."""

    def markdown_from_converter(_path: str | Path, **_kwargs: object) -> str:
        return "A real parsed chapter\n\n--- end of page.page_number=1 ---"

    source_dir = tmp_path / "source" / "book"
    source_dir.mkdir(parents=True)
    (source_dir / "reader_notes.pdf").write_bytes(b"PDF parsing is stubbed")
    monkeypatch.setattr(book_plugin, "fitz_is_available", lambda: False)
    monkeypatch.setattr(book_plugin, "pymupdf4llm_to_markdown", markdown_from_converter)
    config = IngestionConfig.model_validate({"paths": {"assets_folder": tmp_path}})

    output_path = preprocess_to_clean_text(
        core_cfg=BrainConfig(), config=config, only_types=["book"], workers=1
    )["book"]
    rows = _persisted_rows(output_path)

    assert [(as_str(row.get("content")), row.get("source_type")) for row in rows] == [
        ("A real parsed chapter", "book")
    ]
    assert rows[0]["metadata"] == {
        "book_title": "Reader Notes",
        "chapter": "Introduction",
        "page_number": 1,
    }


def test_qa_preprocess_with_speaker_detection_disabled_preserves_parsed_transcript(
    tmp_path: Path,
) -> None:
    """Configured QA preprocessing uses the real parser without an LLM transform."""
    source_dir = tmp_path / "source" / "qa"
    source_dir.mkdir(parents=True)
    transcript = "Host: What changed?\nGuest: The public seam now has coverage."
    _ = (source_dir / "session_transcript.txt").write_text(transcript, encoding="utf-8")
    config = IngestionConfig.model_validate(
        {"paths": {"assets_folder": tmp_path}, "qa": {"llm_speaker_detect_enabled": False}}
    )

    output_path = preprocess_to_clean_text(
        core_cfg=BrainConfig(), config=config, only_types=["qa"], workers=1
    )["qa"]
    rows = _persisted_rows(output_path)

    assert [(as_str(row.get("content")), row.get("source_type")) for row in rows] == [
        (transcript, "qa")
    ]
    assert rows[0]["metadata"] == {"session_title": "session", "source_title": "session"}
