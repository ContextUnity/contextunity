"""Behavioral checks for documentation storage tenant selection."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from contextunity.core.exceptions import ConfigurationError

from contextunity.forge.lab.core.exceptions import ForgeLabInvalidArgumentError
from contextunity.forge.lab.mcp.tools import docs, ingestion


def test_invalid_documentation_tenant_fails_closed(monkeypatch) -> None:
    monkeypatch.setattr(ingestion, "get_config", lambda: SimpleNamespace(brain_tenant="customer"))
    with pytest.raises(ConfigurationError, match="must be _doc"):
        ingestion.documentation_tenant()


def test_documentation_tenant_preserves_canonical_target(monkeypatch) -> None:
    monkeypatch.setattr(ingestion, "get_config", lambda: SimpleNamespace(brain_tenant="_doc"))
    assert ingestion.documentation_tenant() == "_doc"


def test_query_tools_fail_closed_for_non_doc_tenant(monkeypatch) -> None:
    monkeypatch.setattr(docs, "get_config", lambda: SimpleNamespace(brain_tenant="customer"))
    with pytest.raises(ForgeLabInvalidArgumentError, match="must be _doc"):
        docs._tenant()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("tool_name", "kwargs"),
    [
        ("search_docs", {"query": "contract"}),
        ("get_doc", {"source_path": "docs/example.md"}),
        ("list_docs", {}),
        ("doc_stats", {}),
    ],
)
async def test_public_query_tools_reject_bad_tenant_before_brain_io(
    monkeypatch: pytest.MonkeyPatch,
    tool_name: str,
    kwargs: dict[str, object],
) -> None:
    monkeypatch.setattr(docs, "get_config", lambda: SimpleNamespace(brain_tenant="customer"))
    monkeypatch.setattr(docs, "_open_brain", lambda: pytest.fail("Brain must not open"))

    with pytest.raises(ForgeLabInvalidArgumentError, match="must be _doc"):
        await getattr(docs, tool_name)(**kwargs)
