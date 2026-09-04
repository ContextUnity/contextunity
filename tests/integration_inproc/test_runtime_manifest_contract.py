"""Phase 3 runtime YAML validates as the production ContextUnityProject constructor."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from contextunity.core.manifest.models import ContextUnityProject
from contextunity.core.narrowing import as_json_dict

pytestmark = pytest.mark.integration

_PROJECT_ID = "phase3-evidence"

_RUNTIME_MANIFEST = Path(__file__).parents[1] / "fixtures" / "phase3" / "runtime_manifest.yaml"


def test_runtime_manifest_contract() -> None:
    """Keep Docker evidence configuration valid before any service starts."""
    loaded: object = yaml.safe_load(_RUNTIME_MANIFEST.read_text(encoding="utf-8"))
    manifest = ContextUnityProject.model_validate(as_json_dict(loaded))

    assert manifest.project.id == _PROJECT_ID
    assert manifest.project.allowed_tenants == [_PROJECT_ID]
    assert manifest.services.router is not None and manifest.services.router.enabled
    assert manifest.services.brain is not None and manifest.services.brain.enabled
    assert manifest.services.worker is not None and manifest.services.worker.enabled
    assert manifest.services.shield is not None and manifest.services.shield.enabled
    assert manifest.router is not None
    assert manifest.router.default_graph == "evidence"
