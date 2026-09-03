"""Public-seam tests for bootstrap_django and bootstrap_standalone."""

from __future__ import annotations

import importlib
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest
import yaml
from contextunity.core.config import reset_core_config
from contextunity.core.sdk.bootstrap import helpers as helpers_mod
from contextunity.core.sdk.types import PromptMap, ToolHandler
from contextunity.core.types import JsonDict

pytestmark = pytest.mark.unit


class _CapturedRegistration:
    def __init__(self) -> None:
        self.manifest_paths: list[str] = []
        self.prompt_maps: list[PromptMap | None] = []

    def __call__(
        self,
        *,
        prompt_map: PromptMap | None = None,
        tool_handler: ToolHandler | None = None,
        background: bool = True,
        start_executor: bool = True,
        manifest_path: str = "",
    ) -> threading.Thread | None:
        _ = (tool_handler, background, start_executor)
        self.manifest_paths.append(manifest_path)
        self.prompt_maps.append(prompt_map)
        return None


@pytest.fixture
def capture_register(monkeypatch: pytest.MonkeyPatch) -> _CapturedRegistration:
    captured = _CapturedRegistration()
    monkeypatch.setattr(helpers_mod, "register_and_start", captured)
    return captured


@pytest.fixture
def isolated_standalone(monkeypatch: pytest.MonkeyPatch) -> Iterator[_CapturedRegistration]:
    importlib.reload(helpers_mod)
    captured = _CapturedRegistration()
    monkeypatch.setattr(helpers_mod, "register_and_start", captured)
    yield captured
    importlib.reload(helpers_mod)


def _write_manifest(path: Path, manifest: dict[str, object]) -> None:
    path.write_text(yaml.dump(manifest))


def _short_key_manifest() -> dict[str, object]:
    return {
        "project": {"id": "test"},
        "router": {
            "graph": {
                "id": "test",
                "nodes": [
                    {
                        "name": "planner",
                        "type": "llm",
                        "model": "openai/gpt-5-mini",
                        "prompt_ref": "src/prompts.py::PLAN",
                    },
                    {
                        "name": "visualizer",
                        "type": "llm",
                        "model": "openai/gpt-5-mini",
                        "prompt_ref": "src/prompts.py::VIS",
                        "prompt_variants_ref": "src/prompts.py::VIS_SUBS",
                    },
                ],
            },
        },
    }


@pytest.mark.parametrize(
    ("mode", "expected"),
    (
        ("hint", "/some/explicit/path.yaml"),
        ("env", "/env/manifest.yaml"),
        ("walk", None),
        ("default", "contextunity.project.yaml"),
    ),
)
def test_bootstrap_standalone_manifest_path_priority(
    mode: str,
    expected: str | None,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    isolated_standalone: _CapturedRegistration,
) -> None:
    reset_core_config()
    monkeypatch.delenv("CU_MANIFEST_PATH", raising=False)
    if mode == "hint":
        monkeypatch.setenv("CU_MANIFEST_PATH", "/env/must-not-win.yaml")
        reset_core_config()
        helpers_mod.bootstrap_standalone(manifest_path="/some/explicit/path.yaml")
        assert isolated_standalone.manifest_paths == [expected]
        return
    if mode == "env":
        monkeypatch.setenv("CU_MANIFEST_PATH", "/env/manifest.yaml")
        reset_core_config()
        helpers_mod.bootstrap_standalone()
        assert isolated_standalone.manifest_paths == [expected]
        return
    if mode == "walk":
        manifest = tmp_path / "contextunity.project.yaml"
        manifest.write_text("project:\n  id: test\n")
        subdir = tmp_path / "src" / "app"
        subdir.mkdir(parents=True)
        monkeypatch.chdir(subdir)
        helpers_mod.bootstrap_standalone()
        assert isolated_standalone.manifest_paths == [str(manifest)]
        return
    monkeypatch.chdir(tmp_path)
    helpers_mod.bootstrap_standalone()
    assert isolated_standalone.manifest_paths == [expected]


def test_bootstrap_django_none_prompts(tmp_path: Path, capture_register: _CapturedRegistration) -> None:
    manifest = tmp_path / "contextunity.project.yaml"
    _write_manifest(manifest, {"project": {"id": "test"}})
    helpers_mod.bootstrap_django(manifest_path=str(manifest), prompts=None)
    assert capture_register.prompt_maps == [None]


def test_bootstrap_django_full_ref_passthrough(tmp_path: Path, capture_register: _CapturedRegistration) -> None:
    manifest = tmp_path / "contextunity.project.yaml"
    _write_manifest(manifest, {"project": {"id": "test"}})
    prompts: dict[str, str] = {
        "src/chat/prompts.py::PLANNER_PROMPT": "You are a planner.",
        "src/chat/prompts.py::DB_SCHEMA": "CREATE TABLE ...",
    }
    helpers_mod.bootstrap_django(manifest_path=str(manifest), prompts=prompts)
    assert capture_register.prompt_maps == [prompts]


def test_bootstrap_django_short_key_resolution(tmp_path: Path, capture_register: _CapturedRegistration) -> None:
    manifest = tmp_path / "contextunity.project.yaml"
    _write_manifest(manifest, _short_key_manifest())
    prompts: dict[str, str | JsonDict] = {
        "planner": "You are a planner.",
        "visualizer": "Make charts.",
        "visualizer_sub_prompts": {"chart": "Chart sub-prompt"},
    }
    helpers_mod.bootstrap_django(manifest_path=str(manifest), prompts=prompts)
    assert len(capture_register.prompt_maps) == 1
    result = capture_register.prompt_maps[0]
    assert result is not None
    assert result["src/prompts.py::PLAN"] == "You are a planner."
    assert result["src/prompts.py::VIS"] == "Make charts."
    assert result["src/prompts.py::VIS_SUBS"] == {"chart": "Chart sub-prompt"}


@pytest.mark.parametrize(
    "kind",
    ("missing", "malformed"),
    ids=("missing", "malformed"),
)
def test_bootstrap_django_unreadable_manifest_passthrough(
    kind: str,
    tmp_path: Path,
    capture_register: _CapturedRegistration,
) -> None:
    prompts: dict[str, str] = {"planner": "text"}
    if kind == "missing":
        manifest_path = str(tmp_path / "nonexistent.yaml")
    else:
        manifest = tmp_path / "contextunity.project.yaml"
        manifest.write_text("[]\n", encoding="utf-8")
        manifest_path = str(manifest)
    helpers_mod.bootstrap_django(manifest_path=manifest_path, prompts=prompts)
    assert capture_register.prompt_maps == [prompts]


def test_bootstrap_standalone_register_and_start_once(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    isolated_standalone: _CapturedRegistration,
) -> None:
    monkeypatch.setenv("CU_MANIFEST_PATH", str(tmp_path / "m.yaml"))
    reset_core_config()
    helpers_mod.bootstrap_standalone()
    helpers_mod.bootstrap_standalone()
    assert len(isolated_standalone.manifest_paths) == 1
