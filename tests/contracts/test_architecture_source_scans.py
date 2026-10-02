"""Monorepo source scanners: env, secrets, protos, JSON, payload, HMAC, exports."""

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


CONFIG_ALLOWLIST = {
    "config.py",
    "factory.py",
    "env.py",
    "loader.py",
    "settings.py",
    "guard.py",
    "base.py",
    "env_store.py",
    "app_settings.py",
}

BOOTSTRAP_FILE_ALLOWLIST = {
    "packages/cli/src/contextunity/cli/main.py",
    "packages/cli/src/contextunity/cli/local/runtime_env.py",
    "services/shield/src/contextunity/shield/cli.py",
    "services/workshop/src/contextunity/workshop/compiler/codegen.py",
}

SECRET_PATTERNS = [
    r'(?:password|passwd|secret|api_key|apikey)\s*=\s*["\'][^"\']{8,}["\']',
]


class TestNoDirectOsGetenv:
    """Ensure services read environment settings through config objects."""

    @pytest.fixture
    def violations(self) -> list[tuple[str, int, str]]:
        """Find all os.getenv violations across services, extensions, packages."""
        results: list[tuple[str, int, str]] = []
        for filepath in all_source_python_files():
            if filepath.name in CONFIG_ALLOWLIST:
                continue
            if "test" in filepath.name or "tests" in filepath.parts:
                continue
            rel_path = relative_to_repo(filepath)
            if rel_path in BOOTSTRAP_FILE_ALLOWLIST:
                continue
            tree = ast.parse(filepath.read_text(encoding="utf-8", errors="replace"), filename=str(filepath))
            for node in ast.walk(tree):
                if isinstance(node, (ast.Call, ast.Subscript)) and _is_direct_environment_read(node):
                    results.append((rel_path, node.lineno, ast.unparse(node)))
        return results

    def test_no_forbidden_getenv_ast_calls(self, violations: list[tuple[str, int, str]]) -> None:
        """No managed settings should be read via direct os.getenv."""
        if violations:
            msg = "Direct os.getenv for managed settings found:\n"
            for filepath, line_num, line in violations:
                msg += f"  {filepath}:{line_num}: {line}\n"
            msg += (
                "\nUse SharedConfig or service/extension-specific config instead. "
                "See contextunity.core-rules.md #4 and AGENTS.md."
            )
            pytest.fail(msg)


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
            msg += "\nMove secrets to config/env. See contextunity.core-rules.md #4."
            pytest.fail(msg)


class TestTokenHandlingCentralized:
    """Ensure token handling goes through contextunity.core.token_utils."""

    HMAC_NON_TOKEN_ALLOWLIST = {
        "services/router/src/contextunity/router/cortex/graphs/compiler/provenance.py",
        "services/router/src/contextunity/router/cortex/compiler/provenance.py",
    }

    def test_no_inline_hmac_in_services(self) -> None:
        """Services should not have inline HMAC token code."""
        violations: list[str] = []
        for filepath in all_source_python_files():
            if filepath.name == "signing.py" and "core" in filepath.parts:
                continue
            rel = relative_to_repo(filepath)
            if rel in self.HMAC_NON_TOKEN_ALLOWLIST:
                continue
            content = filepath.read_text(encoding="utf-8", errors="replace")
            if "hmac.new(" in content or "hmac.HMAC(" in content:
                if "from contextunity.core" not in content:
                    violations.append(rel)

        if violations:
            msg = "Inline HMAC token code found (should use contextunity.core.token_utils):\n"
            for item in violations:
                msg += f"  {item}\n"
            msg += "\nUse: from contextunity.core import serialize_token, parse_token_string"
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
            msg += "\nUse: from contextunity.core import brain_pb2, brain_pb2_grpc\nSee contextunity.core-rules.md #1."
            pytest.fail(msg)


class TestJsonParsingBoundary:
    """Ensure packages/core routes JSON through contextunity.core.parsing."""

    PARSING_MODULE = PACKAGES_DIR / "core" / "src" / "contextunity" / "core" / "parsing.py"
    JSON_CALL_PATTERN = re.compile(r"\bjson\.(?:loads|dumps)\s*\(")

    def test_no_direct_json_loads_dumps_in_core_src(self) -> None:
        """Only parsing.py may call json.loads/json.dumps in packages/core/src."""
        core_src = PACKAGES_DIR / "core" / "src"
        violations: list[tuple[str, int, str]] = []
        for filepath in collect_python_files(core_src):
            if filepath.resolve() == self.PARSING_MODULE.resolve():
                continue
            content = filepath.read_text(encoding="utf-8", errors="replace")
            for line_num, line in enumerate(content.split("\n"), 1):
                stripped = line.strip()
                if stripped.startswith("#"):
                    continue
                if self.JSON_CALL_PATTERN.search(line):
                    violations.append((relative_to_repo(filepath), line_num, stripped))

        if violations:
            msg = "Direct json.loads/json.dumps found outside parsing.py:\n"
            for filepath, line_num, line in violations:
                msg += f"  {filepath}:{line_num}: {line}\n"
            msg += "\nUse contextunity.core.parsing helpers instead."
            pytest.fail(msg)


class TestContextUnitPayloadAccess:
    """ContextUnit/gRPC payload maps must use sdk.payload getters, not raw .get()."""

    CORE_ROOT = PACKAGES_DIR / "core" / "src" / "contextunity" / "core"
    SCAN_DIRS = (
        CORE_ROOT / "sdk" / "clients",
        CORE_ROOT / "authz",
        CORE_ROOT / "sdk" / "bootstrap",
        CORE_ROOT / "sdk" / "streaming",
    )
    ALLOWLIST_FILES = frozenset(
        {
            CORE_ROOT / "sdk" / "responses.py",
        }
    )
    PAYLOAD_GET_PATTERN = re.compile(r"\.payload\.get\s*\(")
    PAYLOAD_VAR_GET_PATTERN = re.compile(r"\b(?:result|payload_dict|input_payload|event_data)\.get\s*\(")

    def test_no_direct_payload_get_in_transport_layers(self) -> None:
        """SDK and authz transport must not read ContextUnit payload maps with .get()."""
        violations: list[tuple[str, int, str]] = []
        for scan_dir in self.SCAN_DIRS:
            if not scan_dir.is_dir():
                continue
            for filepath in collect_python_files(scan_dir):
                if filepath.resolve() in self.ALLOWLIST_FILES:
                    continue
                content = filepath.read_text(encoding="utf-8", errors="replace")
                for line_num, line in enumerate(content.split("\n"), 1):
                    stripped = line.strip()
                    if stripped.startswith("#"):
                        continue
                    if self.PAYLOAD_GET_PATTERN.search(line) or self.PAYLOAD_VAR_GET_PATTERN.search(line):
                        violations.append((relative_to_repo(filepath), line_num, stripped))

        if violations:
            msg = "Direct payload .get() in SDK/authz transport (use sdk.payload getters):\n"
            for filepath, line_num, line in violations:
                msg += f"  {filepath}:{line_num}: {line}\n"
            pytest.fail(msg)


_FORBIDDEN_TOKEN_NAMES = frozenset({"mint_service_token", "get_brain_service_token"})


def _attribute_parts(node: ast.AST) -> tuple[str, ...]:
    """Return a dotted attribute/name path when one is statically visible."""
    if isinstance(node, ast.Name):
        return (node.id,)
    if isinstance(node, ast.Attribute):
        return (*_attribute_parts(node.value), node.attr)
    return ()


def _is_direct_environment_read(node: ast.AST) -> bool:
    """Recognize direct os environment reads without matching comments or strings."""
    if isinstance(node, ast.Call):
        return _attribute_parts(node.func) in {("os", "getenv"), ("os", "environ", "get")}
    return isinstance(node, ast.Subscript) and _attribute_parts(node.value) == ("os", "environ")


def _contains_current_tenant(node: ast.AST) -> bool:
    """Return whether a call argument explicitly targets current_tenant."""
    return any(
        (isinstance(child, ast.Name) and child.id == "current_tenant")
        or (isinstance(child, ast.Constant) and isinstance(child.value, str) and "current_tenant" in child.value)
        for child in ast.walk(node)
    )


def _forge_boundary_violations(tree: ast.AST) -> list[tuple[int, str]]:
    """Collect forbidden Forge boundary constructs from one parsed module."""
    violations: list[tuple[int, str]] = []
    token_aliases: set[str] = set()
    token_module_aliases: set[str] = set()
    set_config_aliases: set[str] = {"set_config"}

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported_parts = tuple(alias.name.split("."))
                binding = alias.asname or imported_parts[0]
                if imported_parts[0] == "django":
                    violations.append((node.lineno, "Django import"))
                if imported_parts[-1] == "brain_db" or binding == "brain_db":
                    violations.append((node.lineno, "brain_db import"))
                if imported_parts[-1] == "tokens":
                    token_module_aliases.add(binding)
        elif isinstance(node, ast.ImportFrom):
            module_parts = tuple((node.module or "").split("."))
            if module_parts and module_parts[0] == "django":
                violations.append((node.lineno, "Django import"))
            for alias in node.names:
                binding = alias.asname or alias.name
                if alias.name in _FORBIDDEN_TOKEN_NAMES:
                    token_aliases.add(binding)
                    violations.append((node.lineno, f"{alias.name} import or re-export"))
                if alias.name == "brain_db" or binding == "brain_db":
                    violations.append((node.lineno, "brain_db import"))
                if alias.name == "tokens":
                    token_module_aliases.add(binding)
                if alias.name == "set_config":
                    set_config_aliases.add(binding)

    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id == "brain_db":
            violations.append((node.lineno, "brain_db reference"))
        if not isinstance(node, ast.Call):
            continue
        function_parts = _attribute_parts(node.func)
        function_name = function_parts[-1] if function_parts else ""
        if function_name in _FORBIDDEN_TOKEN_NAMES and (
            function_name in token_aliases
            or (function_parts and function_parts[0] in token_module_aliases)
            or len(function_parts) == 1
        ):
            violations.append((node.lineno, f"{function_name} call"))
        if function_name in set_config_aliases and any(
            _contains_current_tenant(argument) for argument in (*node.args, *node.keywords)
        ):
            violations.append((node.lineno, f"{function_name} current_tenant call"))
    return violations


class TestForgeServiceBoundaries:
    """Keep Forge on the shared service and token boundaries."""

    @pytest.fixture
    def forbidden_constructs(self) -> dict[str, ast.Module]:
        """Representative syntax variants prove the AST predicates are live."""
        return {
            "django": ast.parse("import django.http"),
            "token_alias": ast.parse("from contextunity.core.tokens import mint_service_token as mint\nmint()"),
            "token_module": ast.parse(
                "import contextunity.core.tokens as token_api\ntoken_api.get_brain_service_token()"
            ),
            "brain_db": ast.parse("from contextunity.brain import brain_db\nbrain_db.connect()"),
            "tenant_config_direct": ast.parse(
                'from example import set_config\nset_config("app.current_tenant", "tenant")'
            ),
            "tenant_config_alias": ast.parse(
                'from example import set_config as configure\nconfigure("app.current_tenant", "tenant")'
            ),
        }

    def test_ast_predicates_detect_forbidden_alias_variants(self, forbidden_constructs: dict[str, ast.Module]) -> None:
        """The scanner recognizes imports, aliases, references, and calls structurally."""
        assert all(_forge_boundary_violations(tree) for tree in forbidden_constructs.values())

    def test_forge_source_uses_only_shared_boundaries(self) -> None:
        """Every Forge source module must avoid local DB, Django, and token authority."""
        violations: list[str] = []
        for path in python_files_for_service("forge"):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for line, detail in _forge_boundary_violations(tree):
                violations.append(f"{relative_to_repo(path)}:{line}: {detail}")
        assert violations == [], "Forbidden Forge service boundary constructs:\n" + "\n".join(violations)
