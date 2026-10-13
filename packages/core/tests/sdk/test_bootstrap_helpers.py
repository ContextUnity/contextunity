"""Public-seam tests for bootstrap_django and bootstrap_standalone."""

from __future__ import annotations

import asyncio
import importlib
import sys
import threading
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any, cast

import pytest
import yaml
from contextunity.core.config import reset_core_config
from contextunity.core.sdk.bootstrap import helpers as helpers_mod
from contextunity.core.sdk.client import ProjectRuntime, get_project_runtime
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
        project_runtime: object | None = None,
    ) -> threading.Thread | None:
        _ = (tool_handler, background, start_executor, project_runtime)
        self.manifest_paths.append(manifest_path)
        self.prompt_maps.append(prompt_map)
        return None


@pytest.fixture
def capture_register(monkeypatch: pytest.MonkeyPatch) -> _CapturedRegistration:
    captured = _CapturedRegistration()
    monkeypatch.setattr(helpers_mod, "register_and_start", captured)

    class Runtime:
        def initialize(self) -> None:
            return None

    def fake_runtime_for_manifest(_path: str) -> ProjectRuntime:
        return cast(ProjectRuntime, Runtime())

    monkeypatch.setattr(helpers_mod, "_django_runtime_for_manifest", fake_runtime_for_manifest)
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


def test_bootstrap_django_resolves_loaded_settings_base_dir(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capture_register: _CapturedRegistration,
) -> None:
    """Resolve the legacy Django manifest from already-loaded settings without importing Django."""
    base_dir = tmp_path / "django-project"
    base_dir.mkdir()
    manifest = base_dir / "contextunity.project.yaml"
    _write_manifest(manifest, {"project": {"id": "test"}})

    django_conf = ModuleType("django.conf")
    setattr(django_conf, "settings", SimpleNamespace(configured=True, BASE_DIR=base_dir))
    monkeypatch.setitem(sys.modules, "django.conf", django_conf)
    monkeypatch.delenv("CU_MANIFEST_PATH", raising=False)
    reset_core_config()
    monkeypatch.chdir(tmp_path)

    helpers_mod.bootstrap_django()

    assert capture_register.manifest_paths == [str(manifest)]


def test_project_runtime_releases_lease_when_router_close_fails(tmp_path: Path) -> None:
    """Release executor ownership after task shutdown even when channel close fails."""
    runtime: Any = get_project_runtime(
        manifest_path=str(tmp_path / "contextunity.project.yaml"),
        project_id="close-failure-project",
        router_url="",
    )
    loop = runtime._loop
    assert isinstance(loop, asyncio.AbstractEventLoop)

    executor_started = threading.Event()
    executor_finished = threading.Event()

    class Lease:
        def __init__(self, task: asyncio.Task[None]) -> None:
            self.task = task
            self.release_count = 0
            self.released_after_executor_shutdown = False

        def release(self) -> None:
            self.release_count += 1
            self.released_after_executor_shutdown = self.task.done()

    class RouterClientWithCloseFailure:
        async def close(self) -> None:
            raise OSError("injected Router close failure")

    async def install_executor() -> asyncio.Task[None]:
        stop_requested = asyncio.Event()

        class StreamControl:
            def cancel(self) -> None:
                stop_requested.set()

        async def run_executor() -> None:
            executor_started.set()
            try:
                await stop_requested.wait()
            finally:
                executor_finished.set()

        task = asyncio.create_task(run_executor())
        runtime._bootstrap_task = task
        runtime._stream_control = StreamControl()
        return task

    task = asyncio.run_coroutine_threadsafe(install_executor(), loop).result(timeout=1.0)
    assert executor_started.wait(timeout=1.0)

    lease = Lease(task)
    runtime._executor_lease = lease
    runtime._lease_released = False
    runtime._client = cast(Any, RouterClientWithCloseFailure())

    try:
        assert runtime.close(timeout=1.0)
    finally:
        if runtime._thread.is_alive():
            _ = runtime.close(timeout=1.0)

    assert executor_finished.is_set()
    assert lease.release_count == 1
    assert lease.released_after_executor_shutdown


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
