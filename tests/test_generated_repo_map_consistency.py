"""Consistency checks for the deterministic repository-map generator."""

from __future__ import annotations

import importlib.util
import os
import stat
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest


REPOSITORY_ROOT = Path(__file__).parents[1]
GENERATOR = REPOSITORY_ROOT / ".agents" / "skills" / "repo-map" / "scripts" / "generate_repo_map.py"


def _generator_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("contextunity_generated_repo_map", GENERATOR)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _component(component_id: str, title: str) -> dict[str, object]:
    return {
        "id": component_id,
        "title": title,
        "path": f"services/{component_id}",
        "package": f"contextunity.{component_id}",
        "role": f"{title} role.",
        "module_count": 2,
        "symbol_count": 3,
        "modules": {"contextunity.alpha": 2, "contextunity.beta": 1},
    }


def test_generation_timestamp_is_reproducible(monkeypatch: pytest.MonkeyPatch) -> None:
    generator = _generator_module()
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "0")

    assert generator.generation_timestamp(REPOSITORY_ROOT) == "1970-01-01T00:00:00Z"


def test_rendering_canonicalizes_component_order_and_counts(tmp_path: Path) -> None:
    generator = _generator_module()
    for component in generator.COMPONENTS[:2]:
        (tmp_path / component.path).mkdir(parents=True)

    first = _component("zeta", "Zeta")
    second = _component("alpha", "Alpha")

    rendered = generator.render_repo_map(tmp_path, "1970-01-01T00:00:00Z", [first, second])
    permuted = generator.render_repo_map(tmp_path, "1970-01-01T00:00:00Z", [second, first])

    assert rendered == permuted
    assert rendered.index("### Alpha") < rendered.index("### Zeta")
    assert "- Modules indexed: 2" in rendered
    assert "- Public symbols indexed: 3" in rendered
    assert "`contextunity.alpha` (2 symbols)" in rendered


@pytest.mark.parametrize("existing_mode", [None, 0o2640])
def test_publication_preserves_mode_and_replaces_atomically(
    tmp_path: Path, existing_mode: int | None
) -> None:
    generator = _generator_module()
    target = tmp_path / "output.txt"
    if existing_mode is not None:
        target.write_text("old\n", encoding="utf-8")
        target.chmod(existing_mode)

    stage = generator._stage_file(target, tmp_path, "output", "new\n")
    generator._publish_file(stage, target, tmp_path)

    assert target.read_text(encoding="utf-8") == "new\n"
    assert stat.S_IMODE(target.stat().st_mode) == (existing_mode or 0o644)


def test_publication_rejects_target_symlink_and_parent_escape(tmp_path: Path) -> None:
    generator = _generator_module()
    destination = tmp_path / "destination.txt"
    destination.write_text("unchanged\n", encoding="utf-8")
    target = tmp_path / "output.txt"
    stage = generator._stage_file(target, tmp_path, "output", "replacement\n")
    target.symlink_to(destination)

    with pytest.raises(RuntimeError, match="symlink output"):
        generator._publish_file(stage, target, tmp_path)

    allowed_root = tmp_path / "allowed"
    outside = tmp_path / "outside"
    allowed_root.mkdir()
    outside.mkdir()
    (allowed_root / "escaped").symlink_to(outside, target_is_directory=True)
    with pytest.raises(RuntimeError, match="symlink component|escapes declared root"):
        generator._stage_file(
            allowed_root / "escaped" / "output.txt", allowed_root, "output", "replacement\n"
        )

    assert destination.read_text(encoding="utf-8") == "unchanged\n"
    assert not stage.exists()
    assert not (outside / "output.txt").exists()


def test_write_repo_map_does_not_create_api_pages(tmp_path: Path) -> None:
    generator = _generator_module()
    component = _component("alpha", "Alpha")
    target = generator.write_repo_map(tmp_path, "1970-01-01T00:00:00Z", [component])

    assert target == tmp_path / "docs" / "repo_map.txt"
    assert target.exists()
    assert not (tmp_path / "docs" / "reference" / "api").exists()


def test_repository_generator_check_is_non_mutating() -> None:
    environment = os.environ.copy()
    environment.pop("SOURCE_DATE_EPOCH", None)
    command = [sys.executable, str(GENERATOR), "--check"]

    first = (REPOSITORY_ROOT / "docs" / "repo_map.txt").read_bytes()
    subprocess.run(command, cwd=REPOSITORY_ROOT, env=environment, check=True)
    second = (REPOSITORY_ROOT / "docs" / "repo_map.txt").read_bytes()

    assert second == first


def test_currentness_check_rejects_stale_map_without_writing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    generator = _generator_module()
    target = tmp_path / "docs" / "repo_map.txt"
    target.parent.mkdir(parents=True)
    target.write_text("stale\n", encoding="utf-8")
    component = generator.COMPONENTS[0]

    def fake_timestamp(_root: Path) -> str:
        return "1970-01-01T00:00:00Z"

    def fake_component(_component_value: object, _root: Path) -> dict[str, object]:
        return _component("alpha", "Alpha")

    monkeypatch.setattr(generator, "COMPONENTS", (component,))
    monkeypatch.setattr(generator, "generation_timestamp", fake_timestamp)
    monkeypatch.setattr(generator, "component_map", fake_component)
    monkeypatch.setattr(
        sys,
        "argv",
        [str(GENERATOR), "--contextunity-root", str(tmp_path), "--check"],
    )

    assert generator.main() == 1
    assert target.read_text(encoding="utf-8") == "stale\n"
