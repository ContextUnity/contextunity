"""Manifest preparation contract for authenticated embedded SDK clients."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from contextunity.core.config import reset_core_config
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.sdk.bootstrap.preparation import prepare_project, resolve_manifest_path

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def reset_configuration() -> Iterator[None]:
    """Isolate the process-local Core config cache around path-resolution tests."""
    _ = reset_core_config()
    yield
    _ = reset_core_config()


def _write_manifest(path: Path, *, project_id: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    _ = path.write_text(
        f"""apiVersion: contextunity/v1alpha8
kind: ContextUnityProject
project:
  id: {project_id}
  name: Client preparation test
  allowed_tenants: [{project_id}]
services:
  router:
    enabled: true
router:
  default_graph: test_graph
  graph:
    test_graph:
      builtin: dispatcher
      router_callbacks: [allowed_node]
  config:
    models:
      llm:
        default: openai/gpt-5.6-luna
""",
        encoding="utf-8",
    )


def test_manifest_environment_path_precedes_django_base_dir(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    environment_manifest = tmp_path / "environment.yaml"
    host_manifest = tmp_path / "host" / "contextunity.project.yaml"
    _write_manifest(environment_manifest, project_id="environment-project")
    _write_manifest(host_manifest, project_id="host-project")
    monkeypatch.setenv("CU_MANIFEST_PATH", str(environment_manifest))

    resolved = resolve_manifest_path(base_dir=host_manifest.parent)

    assert resolved == environment_manifest.resolve()


def test_manifest_falls_back_to_django_base_dir_when_environment_is_unset(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    host_manifest = tmp_path / "host" / "contextunity.project.yaml"
    _write_manifest(host_manifest, project_id="host-project")
    monkeypatch.delenv("CU_MANIFEST_PATH", raising=False)

    project = prepare_project(base_dir=host_manifest.parent)

    assert project.manifest_path == str(host_manifest.resolve())
    assert project.project_id == "host-project"


def test_manifest_resolution_fails_without_environment_or_host_root(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CU_MANIFEST_PATH", raising=False)

    with pytest.raises(ConfigurationError, match="BASE_DIR or CU_MANIFEST_PATH"):
        _ = resolve_manifest_path(base_dir=None)


def test_preparation_fails_closed_for_manifest_without_project_identity(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    manifest = tmp_path / "contextunity.project.yaml"
    _ = manifest.write_text("apiVersion: contextunity/v1alpha8\nkind: ContextUnityProject\n", encoding="utf-8")
    monkeypatch.setenv("CU_MANIFEST_PATH", str(manifest))

    with pytest.raises(ConfigurationError):
        _ = prepare_project(base_dir=None)
