"""Forge config strictness regressions."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from contextunity.forge.config import ForgeConfig, load_config


def test_forge_config_rejects_unknown_security_field() -> None:
    with pytest.raises(ValidationError, match="tls_require_client_authx"):
        ForgeConfig.model_validate({"tls_require_client_authx": False})


def test_local_evidence_config_resolves_c0_gate_and_cache_root(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FORGE_LOCAL_EVIDENCE_ENABLED", "false")
    monkeypatch.setenv("FORGE_LOCAL_EVIDENCE_CACHE_ROOT", "/tmp/contextunity-evidence-cache")

    config = load_config()

    assert config.local_evidence_enabled is False
    assert config.local_evidence_cache_root == "/tmp/contextunity-evidence-cache"
    assert config.workspace_tools_enabled is False
    assert config.workspace_cache_root == "/tmp/contextunity-evidence-cache"


def test_canonical_workspace_config_precedes_legacy_aliases(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FORGE_WORKSPACE_TOOLS_ENABLED", "true")
    monkeypatch.setenv("FORGE_LOCAL_EVIDENCE_ENABLED", "false")
    monkeypatch.setenv("FORGE_WORKSPACE_CACHE_ROOT", "/tmp/contextunity-workspaces")
    monkeypatch.setenv("FORGE_LOCAL_EVIDENCE_CACHE_ROOT", "/tmp/legacy-cache")

    config = load_config()

    assert config.workspace_tools_enabled is True
    assert config.workspace_cache_root == "/tmp/contextunity-workspaces"
