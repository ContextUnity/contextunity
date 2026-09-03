"""Public security behavior for Brain web ingestion."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path

import httpx
import pytest

from contextunity.brain.ingestion.plugins.web import WebPlugin
from contextunity.brain.ingestion.settings import IngestionConfig, WebSection


def _write_web_sources(tmp_path: Path, sources: list[dict[str, object]]) -> Path:
    source_file = tmp_path / "sources.json"
    source_file.write_text(json.dumps({"sources": sources}), encoding="utf-8")
    return source_file


@pytest.mark.parametrize(
    "sources",
    [
        [{"url": "http://169.254.169.254/latest/meta-data/"}],
        [{"url": "file:///etc/passwd"}],
        [{}],
    ],
    ids=["metadata_endpoint", "unsupported_scheme", "missing_url"],
)
def test_web_plugin_rejects_unsafe_or_malformed_sources_without_mutation(
    tmp_path: Path, sources: list[dict[str, object]], monkeypatch: pytest.MonkeyPatch
) -> None:
    source_file = _write_web_sources(tmp_path, sources)
    original = source_file.read_bytes()
    egress_attempted = False

    def deny_egress(*args: object, **kwargs: object) -> object:
        nonlocal egress_attempted
        egress_attempted = True
        raise AssertionError("unsafe source attempted outbound HTTP")

    monkeypatch.setattr(httpx, "Client", deny_egress)

    records = WebPlugin().load(
        str(tmp_path), config=IngestionConfig(web=WebSection(llm_summary_enabled=False))
    )

    assert records == []
    assert not egress_attempted
    assert source_file.read_bytes() == original


def test_web_plugin_loads_safe_source_through_public_boundary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_web_sources(tmp_path, [{"url": "https://public.example.test/docs/", "tags": ["docs"]}])

    def fetch_safe_url_sync(
        url: object,
        *,
        timeout_s: float,
        headers: Mapping[str, str] | None = None,
    ) -> bytes:
        return b"<html><title>Documentation</title><body>Public source content</body></html>"

    monkeypatch.setattr(
        "contextunity.brain.ingestion.plugins.web.fetch_safe_url_sync", fetch_safe_url_sync
    )

    records = WebPlugin().load(
        str(tmp_path),
        config=IngestionConfig(
            web=WebSection(
                llm_summary_enabled=False, timeout_s=3.0, user_agent="ContextUnityTest/1.0"
            )
        ),
    )

    assert len(records) == 1
    assert "Public source content" in records[0].content
    assert records[0].metadata == {
        "url": "https://public.example.test/docs",
        "title": "Documentation",
        "summary": "",
        "keywords": ["docs"],
        "crawl_seed_url": "https://public.example.test/docs/",
    }
