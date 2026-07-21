"""Opt-in Docker-network proof for Phase 3 service boundaries."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.integration_inproc.live_runtime_support import _PROJECT_ID

pytestmark = pytest.mark.integration


def test_runtime_manifest_contract() -> None:
    """Keep Docker evidence configuration valid before any service starts."""
    import yaml
    from contextunity.core.manifest.models import ContextUnityProject

    manifest_path = Path(__file__).parents[1] / "fixtures" / "phase3" / "runtime_manifest.yaml"
    raw = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))

    manifest = ContextUnityProject.model_validate(raw)

    assert manifest.project.id == _PROJECT_ID
