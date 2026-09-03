"""Python source parsing and import identity evidence for removal proof."""

from __future__ import annotations

import ast
from pathlib import Path

from .removal_proof_corpus import CorpusInventory, read_admitted


def importing_module(path: Path) -> str | None:
    """Return the importable module identity for a source-rooted Python file."""
    parts = path.with_suffix("").parts
    try:
        source_index = len(parts) - 1 - parts[::-1].index("src")
    except ValueError:
        return None
    module_parts = parts[source_index + 1 :]
    if not module_parts:
        return None
    if module_parts[-1] == "__init__":
        module_parts = module_parts[:-1]
    return ".".join(module_parts) or None


def resolved_import_from(path: Path, node: ast.ImportFrom) -> str | None:
    """Resolve an ``ImportFrom`` target before comparing canonical identity."""
    if node.level == 0:
        return node.module
    importing = importing_module(path)
    if importing is None:
        return None
    package = importing.split(".")
    if path.name != "__init__.py":
        package = package[:-1]
    parent_count = node.level - 1
    if parent_count > len(package):
        return None
    base = package[: len(package) - parent_count]
    if node.module:
        base.extend(node.module.split("."))
    return ".".join(base) or None


def python_imports(path: Path, inventory: CorpusInventory) -> tuple[set[str], bool]:
    """Parse imports from an admitted source file and mark malformed input."""
    data = read_admitted(inventory, path)
    if data is None:
        return set(), False
    imports, parsed = python_imports_from_bytes(path, data)
    if not parsed:
        inventory.parse_failed += 1
    return imports, parsed


def python_imports_from_bytes(path: Path, data: bytes) -> tuple[set[str], bool]:
    """Parse Python imports from trusted bytes without filesystem access."""
    try:
        tree = ast.parse(data.decode("utf-8"), filename=path.as_posix())
    except (UnicodeError, SyntaxError):
        return set(), False
    imports: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            module = resolved_import_from(path, node)
            if module is not None:
                imports.add(module)
                imports.update(
                    f"{module}.{alias.name}" for alias in node.names if alias.name != "*"
                )
    return imports, True


def module_name(value: str) -> str:
    """Normalize the accepted Python module-path spelling."""
    return value[:-3] if value.endswith(".py") else value


def module_candidates(
    root: Path,
    corpus: list[Path],
    inventory: CorpusInventory,
    module: str,
    *,
    package: bool,
) -> set[str]:
    """Find one exact module or package identity in admitted corpus files."""
    module_path = Path(*module.split("."))
    suffix = module_path / "__init__.py" if package else module_path.with_suffix(".py")
    candidates: set[str] = set()
    for corpus_root in corpus:
        for prefix in (corpus_root, corpus_root / "src"):
            candidate = prefix / suffix
            if candidate in inventory.admitted_sizes:
                candidates.add(candidate.relative_to(root).as_posix())
    return candidates


def symbol_candidates(root: Path, inventory: CorpusInventory, qualified: str) -> set[str]:
    """Find nested function or class declarations by exact qualified identity."""
    module, separator, symbol = qualified.rpartition(".")
    if not separator or not module or not symbol:
        return set()
    candidates: set[str] = set()
    module_suffix = Path(*module.split(".")).with_suffix(".py").parts
    for path in inventory.files:
        if (
            path.suffix.lower() not in {".py", ".pyi"}
            or tuple(path.with_suffix(".py").parts)[-len(module_suffix) :] != module_suffix
        ):
            continue
        relative = path.relative_to(root).as_posix()
        data = read_admitted(inventory, path)
        if data is None:
            continue
        try:
            tree = ast.parse(data.decode("utf-8"), filename=relative)
        except (UnicodeError, SyntaxError):
            inventory.parse_failed += 1
            continue
        _collect_symbol_candidates(tree.body, symbol, relative, candidates)
    return candidates


def symbol_candidates_from_bytes(path: Path, data: bytes, qualified: str) -> tuple[set[str], bool]:
    """Find baseline symbols from bytes, reporting malformed Python separately."""
    module, separator, symbol = qualified.rpartition(".")
    if (
        not separator
        or importing_module(path) != module
        or path.suffix.lower() not in {".py", ".pyi"}
    ):
        return set(), True
    try:
        tree = ast.parse(data.decode("utf-8"), filename=path.as_posix())
    except (UnicodeError, SyntaxError):
        return set(), False
    candidates: set[str] = set()
    _collect_symbol_candidates(tree.body, symbol, path.as_posix(), candidates)
    return candidates, True


def _collect_symbol_candidates(
    nodes: list[ast.stmt], symbol: str, relative: str, candidates: set[str], prefix: str = ""
) -> None:
    for node in nodes:
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            name = f"{prefix}.{node.name}" if prefix else node.name
            if name == symbol:
                candidates.add(f"{relative}:{node.lineno}:{name}")
            _collect_symbol_candidates(node.body, symbol, relative, candidates, name)
