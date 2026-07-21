"""Behavioral checks for documentation storage tenant selection."""

from __future__ import annotations

from types import SimpleNamespace

from contextunity.forge.lab.mcp.tools import docs, ingestion


def test_invalid_documentation_tenant_uses_safe_fallback(monkeypatch) -> None:
    monkeypatch.setattr(ingestion, "get_config", lambda: SimpleNamespace(brain_tenant="customer"))
    assert ingestion.documentation_tenant() == "_test"


def test_documentation_tenant_preserves_canonical_target(monkeypatch) -> None:
    monkeypatch.setattr(ingestion, "get_config", lambda: SimpleNamespace(brain_tenant="_doc"))
    assert ingestion.documentation_tenant() == "_doc"


def test_query_tools_use_the_same_safe_fallback(monkeypatch) -> None:
    monkeypatch.setattr(docs, "get_config", lambda: SimpleNamespace(brain_tenant="customer"))
    assert docs._tenant() == "_test"
