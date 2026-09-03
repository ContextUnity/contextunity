"""Public-seam tests for auto-resolving prompt refs from manifests."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
import yaml
from contextunity.core.sdk.bootstrap.manifest import auto_resolve_prompt_refs
from contextunity.core.types import JsonDict, is_json_dict

pytestmark = pytest.mark.unit


def _as_json_dict(value: object) -> JsonDict:
    if not is_json_dict(value):
        raise TypeError("expected JSON object")
    return value


def _llm_manifest(prompt_ref: str | None = None, variants_ref: str | None = None) -> JsonDict:
    node: dict[str, str] = {"name": "planner", "type": "llm"}
    if prompt_ref is not None:
        node["prompt_ref"] = prompt_ref
    if variants_ref is not None:
        node["prompt_variants_ref"] = variants_ref
        node["name"] = "viz"
    return _as_json_dict({"router": {"graph": {"nodes": [node]}}})


def _create_python_module(tmp_path: Path, pkg: str, body: str, *, under_src: bool) -> str:
    package_dir = tmp_path / "src" / pkg if under_src else tmp_path / pkg
    package_dir.mkdir(parents=True)
    (package_dir / "__init__.py").write_text("", encoding="utf-8")
    (package_dir / "prompts.py").write_text(body, encoding="utf-8")
    prefix = f"src/{pkg}" if under_src else pkg
    return f"{prefix}/prompts.py"


@pytest.fixture
def cleanup_sys_modules() -> Iterator[None]:
    before = set(sys.modules.keys())
    yield
    for key in list(sys.modules.keys()):
        if key not in before:
            del sys.modules[key]


class TestAutoResolvePromptRefs:
    @pytest.mark.parametrize(
        "layout",
        ("src_relative", "root_relative", "unrelated_path"),
    )
    def test_python_module_layouts(
        self,
        tmp_path: Path,
        cleanup_sys_modules: None,
        layout: str,
    ) -> None:
        _ = cleanup_sys_modules
        manifest_path = str(tmp_path / "contextunity.project.yaml")
        if layout == "unrelated_path":
            outside = tmp_path.parent / f"{tmp_path.name}-outside" / "mod.py"
            outside.parent.mkdir()
            outside.write_text('MY_PROMPT = "unreachable."\n', encoding="utf-8")
            result = auto_resolve_prompt_refs(
                _llm_manifest(prompt_ref=f"{outside}::MY_PROMPT"),
                manifest_path,
            )
            assert result == {}
            return
        under_src = layout == "src_relative"
        rel = _create_python_module(
            tmp_path,
            "pkg_a",
            'MY_PROMPT = "You are a helpful assistant."\n',
            under_src=under_src,
        )
        result = auto_resolve_prompt_refs(
            _llm_manifest(prompt_ref=f"{rel}::MY_PROMPT"),
            manifest_path,
        )
        assert result[f"{rel}::MY_PROMPT"] == "You are a helpful assistant."

    @pytest.mark.parametrize(
        "layout",
        ("agents_subdir", "prompts_root", "not_found", "src_subpackage"),
    )
    def test_yaml_prompt_layouts(
        self,
        tmp_path: Path,
        cleanup_sys_modules: None,
        layout: str,
    ) -> None:
        _ = cleanup_sys_modules
        name = "tech_reporter"
        expected: str | None = "You are a tech reporter."
        if layout == "agents_subdir":
            directory = tmp_path / "prompts" / "agents"
            directory.mkdir(parents=True)
            (directory / f"{name}.yaml").write_text(
                yaml.dump({"system_prompt": expected}),
                encoding="utf-8",
            )
        elif layout == "prompts_root":
            name = "ops"
            expected = "from root"
            directory = tmp_path / "prompts"
            directory.mkdir()
            (directory / f"{name}.yaml").write_text(
                yaml.dump({"base_prompt": expected}),
                encoding="utf-8",
            )
        elif layout == "src_subpackage":
            name = "nested"
            expected = "from src"
            directory = tmp_path / "src" / "myapp" / "prompts" / "agents"
            directory.mkdir(parents=True)
            (directory / f"{name}.yaml").write_text(
                yaml.dump({"system_prompt": expected}),
                encoding="utf-8",
            )
        else:
            name = "absent"
            expected = None
        result = auto_resolve_prompt_refs(
            _llm_manifest(prompt_ref=name),
            str(tmp_path / "contextunity.project.yaml"),
        )
        if expected is None:
            assert result == {}
            return
        assert result[name] == expected

    @pytest.mark.parametrize(
        "manifest_dict",
        (
            {"router": {"graph": {"nodes": [{"name": "planner", "type": "llm"}]}}},
            {"project": {"id": "demo"}},
        ),
        ids=("no_refs", "no_router"),
    )
    def test_empty_when_manifest_has_no_prompt_refs(self, manifest_dict: JsonDict) -> None:
        result = auto_resolve_prompt_refs(manifest_dict, "unused.yaml")
        assert result == {}

    def test_variants_ref(self, tmp_path: Path, cleanup_sys_modules: None) -> None:
        _ = cleanup_sys_modules
        rel = _create_python_module(
            tmp_path,
            "pkg_c",
            'SUBS = {"report": "Make a report.", "chart": "Make a chart."}\n',
            under_src=True,
        )
        result = auto_resolve_prompt_refs(
            _llm_manifest(variants_ref=f"{rel}::SUBS"),
            str(tmp_path / "contextunity.project.yaml"),
        )
        assert result[f"{rel}::SUBS"] == {
            "report": "Make a report.",
            "chart": "Make a chart.",
        }
