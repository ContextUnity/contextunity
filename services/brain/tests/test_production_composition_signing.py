"""Production Brain signing-backend bootstrap coverage."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from contextunity.core.config.models import SharedSecurityConfig
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.signing import HmacBackend, get_signing_backend, reset_signing_backend

import contextunity.brain.service.composition as composition_module
from contextunity.brain.core.config import (
    BrainConfig,
    ConsolidationConfig,
    reset_core_config,
    set_core_config,
)
from contextunity.brain.core.config.providers import PostgresConfig


@pytest.fixture
def production_composition_state() -> Iterator[None]:
    """Keep resolved Brain configuration and process signing isolated."""
    reset_core_config()
    reset_signing_backend()
    yield
    reset_signing_backend()
    reset_core_config()


def _write_manifest(path: Path, *, shield_enabled: bool) -> None:
    path.write_text(
        f"""apiVersion: contextunity/v1alpha8
kind: ContextUnityProject
project:
  id: brain-project
  name: Brain Project
services:
  router: {{enabled: false}}
  brain: {{enabled: true}}
  worker: {{enabled: true}}
  shield: {{enabled: {str(shield_enabled).lower()}}}
""",
        encoding="utf-8",
    )


def _install_config(
    *,
    manifest_path: str,
    platform_secret: str = "",
    project_secret: str = "",
    shield_url: str = "",
    consolidation_enabled: bool = False,
) -> None:
    set_core_config(
        BrainConfig(
            manifest_path=manifest_path,
            tenants=["tenant-a"],
            postgres=PostgresConfig(dsn="postgresql://brain:brain_dev@localhost:5433/brain"),
            shield_url=shield_url,
            consolidation=ConsolidationConfig(enabled=consolidation_enabled),
            security=SharedSecurityConfig(
                platform_secret=platform_secret,
                project_secret=project_secret,
            ),
        )
    )


@pytest.mark.asyncio
async def test_production_composition_registers_manifest_resolved_hmac_backend(
    tmp_path: Path, production_composition_state: None
) -> None:
    """The production entry point installs no-Shield auth before composing Brain."""
    manifest = tmp_path / "contextunity.project.yaml"
    _write_manifest(manifest, shield_enabled=False)
    _install_config(
        manifest_path=str(manifest),
        platform_secret="test-platform-secret",
        shield_url="shield:50054",
    )

    composition = composition_module.create_production_brain_server_composition()
    try:
        assert composition.config.manifest_path == str(manifest)

        backend = get_signing_backend()
        assert isinstance(backend, HmacBackend)
        assert backend.project_id == "brain-project"
        assert production_composition_state is None
    finally:
        await composition.server.stop(0)


@pytest.mark.asyncio
async def test_production_composition_permits_gate_off_without_manifest_identity(
    production_composition_state: None,
) -> None:
    """Production Brain keeps its non-consolidation no-manifest runtime path."""
    _install_config(manifest_path="", platform_secret="test-platform-secret")

    composition = composition_module.create_production_brain_server_composition()
    try:
        assert composition.config.consolidation.enabled is False
        assert get_signing_backend().project_id == "contextbrain"
        assert production_composition_state is None
    finally:
        await composition.server.stop(0)


def test_production_composition_rejects_enabled_consolidation_without_manifest(
    production_composition_state: None,
) -> None:
    """Consolidation cannot mint outbound credentials without shared project identity."""
    _install_config(
        manifest_path="",
        platform_secret="test-platform-secret",
        consolidation_enabled=True,
    )

    with pytest.raises(ConfigurationError, match="CU_MANIFEST_PATH"):
        _ = composition_module.create_production_brain_server_composition()
    assert production_composition_state is None


def test_production_composition_rejects_missing_no_shield_secret(
    tmp_path: Path, production_composition_state: None
) -> None:
    """No-Shield production startup fails before constructing Brain without its HMAC secret."""
    manifest = tmp_path / "contextunity.project.yaml"
    _write_manifest(manifest, shield_enabled=False)
    _install_config(manifest_path=str(manifest))

    with pytest.raises(ConfigurationError, match="CU_PLATFORM_SECRET"):
        _ = composition_module.create_production_brain_server_composition()
    assert production_composition_state is None


def test_production_composition_rejects_missing_shield_bootstrap_secret(
    tmp_path: Path, production_composition_state: None
) -> None:
    """Shield production startup rejects a manifest without its required bootstrap secret."""
    manifest = tmp_path / "contextunity.project.yaml"
    _write_manifest(manifest, shield_enabled=True)
    _install_config(
        manifest_path=str(manifest),
        platform_secret="test-platform-secret",
        shield_url="shield:50054",
    )

    with pytest.raises(ConfigurationError, match="CU_PROJECT_SECRET"):
        _ = composition_module.create_production_brain_server_composition()
    assert production_composition_state is None
