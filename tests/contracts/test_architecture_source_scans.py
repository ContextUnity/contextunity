"""Monorepo source scanners (supplemental to ACDD lint rules in .acdd/lint/rules.yaml)."""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.contract

MONOREPO_ROOT = Path(__file__).resolve().parents[2]
SERVICES_DIR = MONOREPO_ROOT / "services"
EXTENSIONS_DIR = MONOREPO_ROOT / "extensions"
PACKAGES_DIR = MONOREPO_ROOT / "packages"
SERVICE_NAMES = ("brain", "router", "shield", "view", "worker", "zero", "spatial", "workshop")
EXTENSION_NAMES = ("commerce", "rag", "django-grid")
PACKAGE_NAMES = ("core", "cli")
EXCLUDE_PATTERNS = frozenset({"__pycache__", ".pyc", "node_modules", ".git", "migrations", "_pb2.py", "_pb2_grpc.py"})


def collect_python_files(src_dir: Path) -> list[Path]:
    """Recursively collect non-generated Python files under ``src_dir``."""
    if not src_dir.exists():
        return []
    return [path for path in src_dir.rglob("*.py") if not any(excluded in str(path) for excluded in EXCLUDE_PATTERNS)]


def python_files_for_service(service_name: str) -> list[Path]:
    """Return source Python files for one service."""
    return collect_python_files(SERVICES_DIR / service_name / "src")


def all_source_python_files() -> list[Path]:
    """Return Python sources across managed services, extensions, and packages."""
    files: list[Path] = []
    for service in SERVICE_NAMES:
        files.extend(python_files_for_service(service))
    for extension in EXTENSION_NAMES:
        files.extend(collect_python_files(EXTENSIONS_DIR / extension / "src"))
    for package in PACKAGE_NAMES:
        files.extend(collect_python_files(PACKAGES_DIR / package / "src"))
    return files


def relative_to_repo(filepath: Path) -> str:
    """Return a repository-relative POSIX path."""
    try:
        return filepath.relative_to(MONOREPO_ROOT).as_posix()
    except ValueError:
        return str(filepath)


SECRET_PATTERNS = [
    r'(?:password|passwd|secret|api_key|apikey)\s*=\s*["\'][^"\']{8,}["\']',
]


def _attribute_parts(node: ast.AST) -> tuple[str, ...]:
    """Return a dotted attribute/name path when one is statically visible."""
    if isinstance(node, ast.Name):
        return (node.id,)
    if isinstance(node, ast.Attribute):
        return (*_attribute_parts(node.value), node.attr)
    return ()


class TestNoSecurityConfigDuplication:
    """Ensure services don't re-define SharedSecurityConfig from scratch."""

    def test_security_configs_inherit_shared_security_config(self) -> None:
        """No service should clone SharedSecurityConfig fields."""
        violations: list[str] = []
        for filepath in all_source_python_files():
            rel_str = relative_to_repo(filepath)
            if rel_str.startswith("packages/core/"):
                continue
            if rel_str.startswith("services/brain/") and filepath.name == "security.py":
                continue
            tree = ast.parse(filepath.read_text(encoding="utf-8", errors="replace"), filename=str(filepath))
            for node in ast.walk(tree):
                if not isinstance(node, ast.ClassDef) or node.name != "SecurityConfig":
                    continue
                bases = {_attribute_parts(base)[-1] for base in node.bases if _attribute_parts(base)}
                fields = {child.id for child in ast.walk(node) if isinstance(child, ast.Name)}
                if "signing_backend" in fields and "SharedSecurityConfig" not in bases:
                    violations.append(rel_str)

        if violations:
            msg = "Cloned SharedSecurityConfig found (should extend SharedSecurityConfig):\n"
            for item in violations:
                msg += f"  {item}\n"
            msg += (
                "\nMigrate to: from contextunity.core.config import SharedSecurityConfig\n"
                "and extend it with service-specific fields."
            )
            pytest.fail(msg)


class TestNoHardcodedSecrets:
    """Ensure no hardcoded secrets in source code."""

    def test_no_hardcoded_secrets(self) -> None:
        """Source code must not contain hardcoded secrets."""
        violations: list[tuple[str, int, str]] = []
        for filepath in all_source_python_files():
            if "test" in filepath.name:
                continue
            if "example" in str(filepath):
                continue
            content = filepath.read_text(encoding="utf-8", errors="replace")
            for line_num, line in enumerate(content.split("\n"), 1):
                stripped = line.strip()
                if stripped.startswith("#"):
                    continue
                if "nosec" in line:
                    continue
                if stripped.startswith(('"""', "'''")):
                    continue
                for pattern in SECRET_PATTERNS:
                    if re.search(pattern, line, re.IGNORECASE):
                        if any(
                            safe in line.lower()
                            for safe in [
                                'default=""',
                                "default=''",
                                "description=",
                                '""',
                                "Field(",
                                "env=",
                                "supports both",
                            ]
                        ):
                            continue
                        violations.append((relative_to_repo(filepath), line_num, stripped[:120]))

        if violations:
            msg = "Possible hardcoded secrets found:\n"
            for filepath, line_num, line in violations[:10]:
                msg += f"  {filepath}:{line_num}: {line}\n"
            msg += "\nMove secrets to config/env. See packages/core/AGENTS.md."
            pytest.fail(msg)


class TestGrpcProtosFromCore:
    """Ensure gRPC proto stubs are imported from contextunity.core, not local copies."""

    def test_no_local_proto_imports(self) -> None:
        """Services must import proto stubs from contextunity.core, not local copies."""
        violations: list[tuple[str, int, str]] = []
        for filepath in all_source_python_files():
            rel = relative_to_repo(filepath)
            if rel.startswith("packages/core/"):
                continue
            content = filepath.read_text(encoding="utf-8", errors="replace")
            for line_num, line in enumerate(content.split("\n"), 1):
                stripped = line.strip()
                if stripped.startswith("#"):
                    continue
                if re.search(r"from\s+\.\s*import\s+\w+_pb2", stripped):
                    violations.append((rel, line_num, stripped))
                elif re.search(
                    r"import\s+(?:brain|commerce|worker|router|contextunit)_pb2",
                    stripped,
                ):
                    if "contextunity.core" not in stripped:
                        violations.append((rel, line_num, stripped))

        if violations:
            msg = "Local proto imports found (should use contextunity.core):\n"
            for filepath, line_num, line in violations:
                msg += f"  {filepath}:{line_num}: {line}\n"
            msg += "\nUse: from contextunity.core import brain_pb2, brain_pb2_grpc."
            pytest.fail(msg)


def _contains_current_tenant(node: ast.AST) -> bool:
    """Return whether a call argument explicitly targets current_tenant."""
    return any(
        (isinstance(child, ast.Name) and child.id == "current_tenant")
        or (isinstance(child, ast.Constant) and isinstance(child.value, str) and "current_tenant" in child.value)
        for child in ast.walk(node)
    )


def _forge_tenant_config_violations(tree: ast.AST) -> list[tuple[int, str]]:
    """Collect aliased or keyword ``set_config(..., current_tenant)`` calls in Forge."""
    violations: list[tuple[int, str]] = []
    set_config_aliases: set[str] = {"set_config"}

    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if alias.name == "set_config":
                    set_config_aliases.add(alias.asname or alias.name)

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        function_parts = _attribute_parts(node.func)
        function_name = function_parts[-1] if function_parts else ""
        if function_name in set_config_aliases and any(
            _contains_current_tenant(argument) for argument in (*node.args, *node.keywords)
        ):
            violations.append((node.lineno, f"{function_name} current_tenant call"))
    return violations


class TestForgeServiceBoundaries:
    """Keep aliased/keyword PostgreSQL tenant-setting calls out of Forge (supplemental to ACDD lint)."""

    @pytest.mark.parametrize(
        "source",
        [
            'from example import set_config as configure\nconfigure("app.current_tenant", "tenant")',
            'from example import set_config\nset_config(setting="app.current_tenant", value="tenant")',
        ],
    )
    def test_ast_predicates_detect_forbidden_alias_variants(self, source: str) -> None:
        """The scanner catches imported aliases and keyword arguments structurally."""
        assert _forge_tenant_config_violations(ast.parse(source))

    def test_forge_source_uses_only_shared_boundaries(self) -> None:
        """Every Forge source module must avoid PostgreSQL tenant-setting calls."""
        violations: list[str] = []
        for path in python_files_for_service("forge"):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for line, detail in _forge_tenant_config_violations(tree):
                violations.append(f"{relative_to_repo(path)}:{line}: {detail}")
        assert violations == [], "Forbidden Forge tenant-setting constructs:\n" + "\n".join(violations)
