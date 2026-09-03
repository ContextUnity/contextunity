"""Current-corpus declaration and replacement evidence for removal proof."""

from __future__ import annotations

import configparser
import re
import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import TypeGuard

import yaml

from .contracts import RemovalForbidden
from .removal_proof_corpus import CorpusInventory, read_admitted
from .removal_proof_python import module_candidates, module_name, python_imports, symbol_candidates


def as_object(value: object) -> object:
    """Erase third-party parser escape types at the parsing boundary."""
    return value


def is_object_mapping(value: object) -> TypeGuard[Mapping[object, object]]:
    """Narrow only mappings whose keys and values remain untrusted objects."""
    return isinstance(value, Mapping)


def entrypoint_candidates(root: Path, inventory: CorpusInventory, name: str) -> set[str]:
    """Find exact console-script declarations in admitted Python project metadata."""
    candidates: set[str] = set()
    for path in inventory.files:
        relative = path.relative_to(root).as_posix()
        data = read_admitted(inventory, path)
        if data is None:
            continue
        if path.name == "pyproject.toml":
            try:
                document = as_object(tomllib.loads(data.decode("utf-8")))
            except (UnicodeError, tomllib.TOMLDecodeError):
                inventory.parse_failed += 1
                continue
            project = document.get("project") if is_object_mapping(document) else None
            scripts = project.get("scripts") if is_object_mapping(project) else None
            if is_object_mapping(scripts) and name in scripts:
                candidates.add(f"{relative}:project.scripts.{name}")
        elif path.name == "setup.cfg":
            parser = configparser.ConfigParser()
            try:
                parser.read_string(data.decode("utf-8"))
                raw = parser.get("options.entry_points", "console_scripts", fallback="")
            except (UnicodeError, configparser.Error):
                inventory.parse_failed += 1
                continue
            if any(
                line.partition("=")[0].strip() == name for line in raw.splitlines() if "=" in line
            ):
                candidates.add(f"{relative}:console_scripts.{name}")
    return candidates


def canonical_config_key_present(document: object, key: str) -> bool:
    """Match parsed dotted keys so quoting and escapes cannot hide declarations."""
    target = tuple(key.split("."))
    active: set[int] = set()

    def visit(value: object, prefix: tuple[str, ...] = ()) -> bool:
        if not is_object_mapping(value):
            return False
        identity = id(value)
        if identity in active:
            return False
        active.add(identity)
        try:
            for item, nested in value.items():
                if not isinstance(item, str):
                    continue
                candidate = prefix + tuple(item.split("."))
                if candidate == target or (
                    target[: len(candidate)] == candidate and visit(nested, candidate)
                ):
                    return True
            return False
        finally:
            active.remove(identity)

    return visit(document)


def config_candidate_from_bytes(path: Path, data: bytes, key: str) -> bool | None:
    """Parse one supported config document or report malformed bytes."""
    try:
        text = data.decode("utf-8")
        document = as_object(
            tomllib.loads(text) if path.suffix.lower() == ".toml" else yaml.safe_load(text)
        )
    except (UnicodeError, tomllib.TOMLDecodeError, yaml.YAMLError):
        return None
    return canonical_config_key_present(document, key)


def config_candidates(root: Path, inventory: CorpusInventory, key: str) -> set[str]:
    """Find parsed canonical config-key declarations in admitted documents."""
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]*", key):
        return set()
    candidates: set[str] = set()
    for path in inventory.files:
        if path.suffix.lower() not in {".yaml", ".yml", ".toml"}:
            continue
        data = read_admitted(inventory, path)
        if data is None:
            continue
        candidate = config_candidate_from_bytes(path, data, key)
        if candidate is None:
            inventory.parse_failed += 1
        elif candidate:
            candidates.add(path.relative_to(root).as_posix())
    return candidates


def declaration_candidates(
    root: Path, corpus: list[Path], inventory: CorpusInventory, forbidden: RemovalForbidden
) -> set[str]:
    """Find remaining declarations for one forbidden identity."""
    if forbidden.kind == "module_path":
        return module_candidates(
            root, corpus, inventory, module_name(forbidden.value), package=False
        )
    if forbidden.kind == "symbol":
        return symbol_candidates(root, inventory, forbidden.value)
    if forbidden.kind == "entrypoint":
        return entrypoint_candidates(root, inventory, forbidden.value)
    if forbidden.kind == "config":
        return config_candidates(root, inventory, forbidden.value)
    if forbidden.kind != "import":
        return set()
    candidates: set[str] = set()
    for path in inventory.files:
        if path.suffix.lower() not in {".py", ".pyi"}:
            continue
        imports, parsed = python_imports(path, inventory)
        if parsed and (
            forbidden.value in imports
            or any(item.startswith(f"{forbidden.value}.") for item in imports)
        ):
            candidates.add(path.relative_to(root).as_posix())
    return candidates


def replacement_candidates(
    root: Path, corpus: list[Path], inventory: CorpusInventory, selector: str
) -> set[str]:
    """Resolve one replacement selector to exact admitted repository evidence."""
    kind, separator, token = selector.partition(":")
    if not separator or not token:
        return set()
    if kind in {"module", "import"}:
        return module_candidates(root, corpus, inventory, token, package=True) | module_candidates(
            root, corpus, inventory, token, package=False
        )
    if kind == "symbol":
        return symbol_candidates(root, inventory, token)
    if kind == "entrypoint":
        return entrypoint_candidates(root, inventory, token)
    if kind == "config":
        return config_candidates(root, inventory, token)
    return set()


def candidate_evidence(candidates: set[str]) -> str:
    """Render a bounded stable candidate summary for public response evidence."""
    ordered = sorted(candidates)
    return ",".join(ordered[:8]) + (",..." if len(ordered) > 8 else "")
