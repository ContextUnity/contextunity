"""Architecture conformance tests for all ContextUnity services.

These tests enforce architectural invariants across the ENTIRE monorepo:

1. NO direct os.environ/os.getenv for settings that should come from config
2. NO duplicated SecurityConfig — must extend SharedSecurityConfig or be clearly scoped
3. ALL services must have proper __all__ exports
4. ALL gRPC services must use contextunity.core proto stubs
5. NO hardcoded secrets, passwords, or API keys in source code
6. Token handling must use contextunity.core.token_utils, not inline crypto
7. JSON/YAML parsing in packages/core must go through contextunity.core.parsing
8. SDK transport layers must use sdk.payload getters, not raw payload .get()

Run:
    uv run pytest tests/test_architecture_conformance.py -v
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.contract

# Root of the monorepo
MONOREPO_ROOT = Path(__file__).parent.parent
SERVICES_DIR = MONOREPO_ROOT / "services"
EXTENSIONS_DIR = MONOREPO_ROOT / "extensions"
PACKAGES_DIR = MONOREPO_ROOT / "packages"

# Services to scan (directory names under services/)
SERVICE_NAMES = [
    "brain",
    "router",
    "shield",
    "view",
    "worker",
    "zero",
    "spatial",
    "workshop",
]

# Extensions to scan (directory names under extensions/)
EXTENSION_NAMES = [
    "commerce",
    "rag",
    "django-grid",
]

# Packages to scan (directory names under packages/)
PACKAGE_NAMES = [
    "core",
    "cli",
]

# Env vars that MUST come from config, never direct os.getenv
FORBIDDEN_GETENV_PATTERNS = [
    r"os\.getenv\(",
    r"os\.environ\.get",
    r"os\.environ\[",
]

# Files where config loading IS allowed (the config modules themselves)
CONFIG_ALLOWLIST = {
    "config.py",
    "factory.py",  # contextunity.core.config.factory (env → SharedConfig)
    "env.py",  # contextunity.core.config.env (get_env, read_credential)
    "loader.py",  # contextunity.core.config.loader (file discovery, CU_*_CONFIG_FILE env)
    "settings.py",  # Django settings
    "guard.py",  # BOOTSTRAP EXCEPTION for CU_SHIELD_ENABLED
    "base.py",  # Pydantic base config classes
    "env_store.py",  # contextunity.shield secret resolution
    "app_settings.py",  # RAG pydantic-settings loader
}

# Bootstrap-only exceptions: specific file paths (relative to monorepo root)
# where limited os.environ access is allowed for process bootstrap (dotenv
# loading) OR for code-generation templates where the
# emitted (not executed) code contains ``os.getenv`` calls.
BOOTSTRAP_FILE_ALLOWLIST = {
    # Shield CLI: inline .env bootstrap loader.
    "services/shield/src/contextunity/shield/cli.py",
    # Workshop: Jinja templates that *emit* generated code containing os.getenv.
    "services/workshop/src/contextunity/workshop/compiler/codegen.py",
}

# Patterns that indicate hardcoded secrets
SECRET_PATTERNS = [
    r'(?:password|passwd|secret|api_key|apikey)\s*=\s*["\'][^"\']{8,}["\']',
]

# Files to exclude from scanning
EXCLUDE_PATTERNS = {
    "__pycache__",
    ".pyc",
    "node_modules",
    ".git",
    "migrations",
    "_pb2.py",  # Generated gRPC code
    "_pb2_grpc.py",  # Generated gRPC code
}


def _collect_python_files(src_dir: Path) -> list[Path]:
    """Recursively collect non-generated Python files under src_dir."""
    if not src_dir.exists():
        return []
    files: list[Path] = []
    for path in src_dir.rglob("*.py"):
        if any(excl in str(path) for excl in EXCLUDE_PATTERNS):
            continue
        files.append(path)
    return files


def _get_python_files(service_name: str) -> list[Path]:
    """Get all Python files for a service (src only, not tests)."""
    return _collect_python_files(SERVICES_DIR / service_name / "src")


def _get_all_python_files() -> list[Path]:
    """Get all Python source files across services, extensions, and packages."""
    all_files: list[Path] = []
    for service in SERVICE_NAMES:
        all_files.extend(_get_python_files(service))
    for ext in EXTENSION_NAMES:
        all_files.extend(_collect_python_files(EXTENSIONS_DIR / ext / "src"))
    for pkg in PACKAGE_NAMES:
        all_files.extend(_collect_python_files(PACKAGES_DIR / pkg / "src"))
    return all_files


# =========================================
# Test 1: No direct os.getenv for managed settings
# =========================================


class TestNoDirectOsGetenv:
    """Ensure services use config objects instead of direct os.getenv."""

    @pytest.fixture
    def violations(self) -> list[tuple[str, int, str]]:
        """Find all os.getenv violations across services, extensions, packages."""
        results = []
        for filepath in _get_all_python_files():
            # Skip config files (they're allowed to read env)
            if filepath.name in CONFIG_ALLOWLIST:
                continue

            # Skip test files
            if "test" in filepath.name or "tests" in filepath.parts:
                continue

            # Skip bootstrap-only allowlisted entrypoints
            try:
                rel_path = str(filepath.relative_to(MONOREPO_ROOT))
            except ValueError:
                rel_path = str(filepath)
            if rel_path in BOOTSTRAP_FILE_ALLOWLIST:
                continue

            content = filepath.read_text(encoding="utf-8", errors="replace")
            for line_num, line in enumerate(content.split("\n"), 1):
                # Skip comments and explicit bypasses
                stripped = line.strip()
                if stripped.startswith("#") or "nosec" in line:
                    continue
                for pattern in FORBIDDEN_GETENV_PATTERNS:
                    if re.search(pattern, line):
                        results.append((rel_path, line_num, stripped))
        return results

    def test_no_forbidden_getenv(self, violations):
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


# =========================================
# Test 2: No duplicated SharedSecurityConfig
# =========================================


class TestNoSecurityConfigDuplication:
    """Ensure services don't re-define SharedSecurityConfig from scratch.

    Legitimate SecurityConfig names exist in:
    - contextunity.core/config/models.py → SharedSecurityConfig (the canonical base)
    - contextunity.core/security.py → SecurityConfig (guard/interceptor dataclass, different purpose)
    - contextunity.brain/core/config/security.py → SecurityConfig (domain-specific policies)

    These are NOT duplicates — they serve different roles.
    This test flags any *new* standalone SecurityConfig that:
    1. Is a Pydantic BaseModel
    2. Contains 'signing_backend' or 'secret_key' fields
    3. Does NOT reference SharedSecurityConfig
    """

    def test_no_cloned_shared_security_config(self):
        """No service should clone SharedSecurityConfig fields."""
        violations = []
        for filepath in _get_all_python_files():
            try:
                rel_str = str(filepath.relative_to(MONOREPO_ROOT))
            except ValueError:
                rel_str = str(filepath)
            # Skip contextunity.core (it defines the bases)
            if rel_str.startswith("packages/core/"):
                continue
            # Skip contextunity.brain's domain-specific security config
            if rel_str.startswith("services/brain/") and filepath.name == "security.py":
                continue

            content = filepath.read_text(encoding="utf-8", errors="replace")

            # Only flag if it defines SecurityConfig with signing fields — that's a real clone
            if "class SecurityConfig" in content:
                if "signing_backend" in content and "SharedSecurityConfig" not in content:
                    rel = filepath.relative_to(MONOREPO_ROOT)
                    violations.append(str(rel))

        if violations:
            msg = "Cloned SharedSecurityConfig found (should extend SharedSecurityConfig):\n"
            for v in violations:
                msg += f"  {v}\n"
            msg += (
                "\nMigrate to: from contextunity.core.config import SharedSecurityConfig\n"
                "and extend it with service-specific fields."
            )
            pytest.fail(msg)


# =========================================
# Test 3: Public API modules have __all__
# =========================================


def _get_public_api_modules() -> list[Path]:
    """Get modules that are part of a service's PUBLIC API surface.

    Only checks modules imported from the **top-level package __init__.py**
    (e.g. contextunity.core/__init__.py, contextunity.brain/__init__.py).

    Internal sub-package __init__.py files (e.g. graphs/__init__.py,
    ingestion/__init__.py) are NOT considered public API boundaries.
    Their modules are internal wiring and don't need __all__.
    """
    imported_modules: set[Path] = set()
    for service in SERVICE_NAMES:
        src_dir = SERVICES_DIR / service / "src"
        if not src_dir.exists():
            continue

        # Find the top-level package dir(s) under src/
        for pkg_dir in src_dir.iterdir():
            if not pkg_dir.is_dir():
                continue
            init_file = pkg_dir / "__init__.py"
            if not init_file.exists():
                continue

            content = init_file.read_text(encoding="utf-8", errors="replace")
            for line in content.split("\n"):
                stripped = line.strip()
                # Match: from .module import ... or from .subpackage.module import ...
                m = re.match(r"from\s+\.(\w[\w.]*)\s+import\s+", stripped)
                if m:
                    parts = m.group(1).split(".")
                    candidate = pkg_dir / "/".join(parts)
                    py_file = candidate.with_suffix(".py")
                    if py_file.exists():
                        imported_modules.add(py_file)

    return sorted(imported_modules)


class TestExplicitExports:
    """Ensure public API modules define __all__.

    Only checks modules that are imported from __init__.py files,
    i.e., modules that form the service's public API surface.
    Internal modules (graph nodes, state files, subagent internals)
    are NOT required to have __all__.
    """

    @pytest.fixture
    def modules_without_all(self) -> list[str]:
        """Find public API modules that lack __all__."""
        violations = []
        for filepath in _get_public_api_modules():
            # Skip generated files
            if any(excl in str(filepath) for excl in EXCLUDE_PATTERNS):
                continue

            content = filepath.read_text(encoding="utf-8", errors="replace")

            # Only flag if the module defines public names
            has_public = False
            for line in content.split("\n"):
                stripped = line.strip()
                if stripped.startswith("class ") and not stripped.startswith("class _"):
                    has_public = True
                    break
                if stripped.startswith("def ") and not stripped.startswith("def _"):
                    has_public = True
                    break

            if has_public and "__all__" not in content:
                rel = filepath.relative_to(MONOREPO_ROOT)
                violations.append(str(rel))

        return violations

    def test_all_public_modules_have_exports(self, modules_without_all):
        """Public API modules must define __all__ for explicit API surface."""
        if modules_without_all:
            msg = "Public API modules without __all__:\n"
            for v in modules_without_all:
                msg += f"  {v}\n"
            msg += "\nAdd __all__ = [...] to each module. See contextunity.core-rules.md #2."
            pytest.fail(msg)


# =========================================
# Test 4: No hardcoded secrets
# =========================================


class TestNoHardcodedSecrets:
    """Ensure no hardcoded secrets in source code."""

    def test_no_hardcoded_secrets(self):
        """Source code must not contain hardcoded secrets."""
        violations = []
        for filepath in _get_all_python_files():
            # Skip test files
            if "test" in filepath.name:
                continue
            # Skip examples
            if "example" in str(filepath):
                continue

            content = filepath.read_text(encoding="utf-8", errors="replace")
            for line_num, line in enumerate(content.split("\n"), 1):
                stripped = line.strip()
                if stripped.startswith("#"):
                    continue
                if "nosec" in line:
                    continue
                # Skip docstrings — triple-quoted or lines inside them
                if stripped.startswith(('"""', "'''")):
                    continue
                for pattern in SECRET_PATTERNS:
                    if re.search(pattern, line, re.IGNORECASE):
                        # Exclude obvious non-secrets
                        if any(
                            safe in line.lower()
                            for safe in [
                                'default=""',
                                "default=''",
                                "description=",
                                '""',
                                "Field(",
                                "env=",
                                "supports both",  # docstring mentions
                            ]
                        ):
                            continue
                        rel = filepath.relative_to(MONOREPO_ROOT)
                        violations.append((str(rel), line_num, stripped[:120]))

        if violations:
            msg = "Possible hardcoded secrets found:\n"
            for filepath, line_num, line in violations[:10]:  # Limit output
                msg += f"  {filepath}:{line_num}: {line}\n"
            msg += "\nMove secrets to config/env. See contextunity.core-rules.md #4."
            pytest.fail(msg)


# =========================================
# Test 5: Token handling uses contextunity.core
# =========================================


class TestTokenHandlingCentralized:
    """Ensure token handling goes through contextunity.core.token_utils."""

    # Non-token-handling HMAC usages (e.g. graph structural integrity) are
    # allowed — add their relative paths here.
    HMAC_NON_TOKEN_ALLOWLIST = {
        # Graph provenance HMAC: seals compiled graph structure, unrelated to
        # ContextToken signing.
        "services/router/src/contextunity/router/cortex/graphs/compiler/provenance.py",
        "services/router/src/contextunity/router/cortex/compiler/provenance.py",
    }

    def test_no_inline_hmac_in_services(self):
        """Services should not have inline HMAC token code."""
        violations = []
        for filepath in _get_all_python_files():
            # Skip the canonical signing module under packages/core
            if filepath.name == "signing.py" and "core" in filepath.parts:
                continue

            try:
                rel = str(filepath.relative_to(MONOREPO_ROOT))
            except ValueError:
                rel = str(filepath)
            if rel in self.HMAC_NON_TOKEN_ALLOWLIST:
                continue

            content = filepath.read_text(encoding="utf-8", errors="replace")

            # Look for inline HMAC usage (not imported from contextunity.core)
            if "hmac.new(" in content or "hmac.HMAC(" in content:
                # Check if it's imported from contextunity.core
                if "from contextunity.core" not in content:
                    violations.append(rel)

        if violations:
            msg = "Inline HMAC token code found (should use contextunity.core.token_utils):\n"
            for v in violations:
                msg += f"  {v}\n"
            msg += "\nUse: from contextunity.core import serialize_token, parse_token_string"
            pytest.fail(msg)


# =========================================
# Test 6: gRPC proto imports from contextunity.core
# =========================================


class TestGrpcProtosFromCore:
    """Ensure gRPC proto stubs are imported from contextunity.core, not local copies."""

    def test_no_local_proto_imports(self):
        """Services must import proto stubs from contextunity.core, not local copies."""
        violations = []
        for filepath in _get_all_python_files():
            # Skip contextunity.core itself (it defines the protos)
            try:
                rel = filepath.relative_to(MONOREPO_ROOT)
            except ValueError:
                rel = filepath
            if str(rel).startswith("packages/core/"):
                continue

            content = filepath.read_text(encoding="utf-8", errors="replace")

            for line_num, line in enumerate(content.split("\n"), 1):
                stripped = line.strip()
                if stripped.startswith("#"):
                    continue

                # Check for local proto imports (not from contextunity.core)
                if re.search(r"from\s+\.\s*import\s+\w+_pb2", stripped):
                    rel = filepath.relative_to(MONOREPO_ROOT)
                    violations.append((str(rel), line_num, stripped))
                elif re.search(
                    r"import\s+(?:brain|commerce|worker|router|contextunit)_pb2",
                    stripped,
                ):
                    if "contextunity.core" not in stripped:
                        rel = filepath.relative_to(MONOREPO_ROOT)
                        violations.append((str(rel), line_num, stripped))

        if violations:
            msg = "Local proto imports found (should use contextunity.core):\n"
            for filepath, line_num, line in violations:
                msg += f"  {filepath}:{line_num}: {line}\n"
            msg += "\nUse: from contextunity.core import brain_pb2, brain_pb2_grpc\nSee contextunity.core-rules.md #1."
            pytest.fail(msg)


# =========================================
# Test 9: JSON parsing boundary (packages/core)
# =========================================


class TestJsonParsingBoundary:
    """Ensure packages/core routes JSON through contextunity.core.parsing."""

    PARSING_MODULE = PACKAGES_DIR / "core" / "src" / "contextunity" / "core" / "parsing.py"
    JSON_CALL_PATTERN = re.compile(r"\bjson\.(?:loads|dumps)\s*\(")

    def test_no_direct_json_loads_dumps_in_core_src(self):
        """Only parsing.py may call json.loads/json.dumps in packages/core/src."""
        core_src = PACKAGES_DIR / "core" / "src"
        violations: list[tuple[str, int, str]] = []
        for filepath in _collect_python_files(core_src):
            if filepath.resolve() == self.PARSING_MODULE.resolve():
                continue
            content = filepath.read_text(encoding="utf-8", errors="replace")
            for line_num, line in enumerate(content.split("\n"), 1):
                stripped = line.strip()
                if stripped.startswith("#"):
                    continue
                if self.JSON_CALL_PATTERN.search(line):
                    rel = filepath.relative_to(MONOREPO_ROOT)
                    violations.append((str(rel), line_num, stripped))

        if violations:
            msg = "Direct json.loads/json.dumps found outside parsing.py:\n"
            for filepath, line_num, line in violations:
                msg += f"  {filepath}:{line_num}: {line}\n"
            msg += "\nUse contextunity.core.parsing helpers instead."
            pytest.fail(msg)


# =========================================
# Test 10: ContextUnit payload accessors (SDK + authz transport)
# =========================================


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
    # ContextUnit payload variables commonly named result/payload_dict after from_protobuf.
    PAYLOAD_VAR_GET_PATTERN = re.compile(r"\b(?:result|payload_dict|input_payload|event_data)\.get\s*\(")

    def test_no_direct_payload_get_in_transport_layers(self):
        violations: list[tuple[str, int, str]] = []
        for scan_dir in self.SCAN_DIRS:
            if not scan_dir.is_dir():
                continue
            for filepath in _collect_python_files(scan_dir):
                if filepath.resolve() in self.ALLOWLIST_FILES:
                    continue
                content = filepath.read_text(encoding="utf-8", errors="replace")
                for line_num, line in enumerate(content.split("\n"), 1):
                    stripped = line.strip()
                    if stripped.startswith("#"):
                        continue
                    if self.PAYLOAD_GET_PATTERN.search(line) or self.PAYLOAD_VAR_GET_PATTERN.search(line):
                        rel = filepath.relative_to(MONOREPO_ROOT)
                        violations.append((str(rel), line_num, stripped))

        if violations:
            msg = "Direct payload .get() in SDK/authz transport (use sdk.payload getters):\n"
            for filepath, line_num, line in violations:
                msg += f"  {filepath}:{line_num}: {line}\n"
            pytest.fail(msg)


# =========================================
# Test 7: Signing module integrity
# =========================================


class TestSigningModuleIntegrity:
    """Verify the signing module exports and protocol conformance."""

    def test_hmac_backend_implements_protocol(self):
        """HmacBackend must satisfy AuthBackend protocol."""
        from contextunity.core.signing import AuthBackend, HmacBackend

        backend = HmacBackend("test-project", "test-secret")
        assert isinstance(backend, AuthBackend)

    def test_hmac_backend_sign_verify_roundtrip(self):
        """HmacBackend sign/verify roundtrip works."""
        from contextunity.core.signing import HmacBackend

        backend = HmacBackend("test-project", "test-secret")
        payload = b'{"token_id":"abc","permissions":["read"]}'
        signed = backend.sign(payload)
        assert "test-project" in signed.kid
        assert signed.algorithm == "hmac"

        serialized = signed.serialize()
        verified = backend.verify(serialized)
        assert verified == payload

    def test_hmac_backend_composite_kid(self):
        """HmacBackend produces composite kid (project_id:key_version)."""
        from contextunity.core.signing import HmacBackend

        backend = HmacBackend("my-project", "my-secret", kid="hmac-002")
        assert backend.active_kid == "my-project:hmac-002"
        assert backend.project_id == "my-project"

    def test_hmac_backend_verify_empty_string(self):
        """HmacBackend returns None for empty input."""
        from contextunity.core.signing import HmacBackend

        backend = HmacBackend("test", "secret")
        assert backend.verify("") is None
        assert backend.verify("   ") is None

    def test_hmac_per_project_isolation(self):
        """Token signed by project A is rejected by project B."""
        from contextunity.core.signing import HmacBackend

        backend_a = HmacBackend("project-a", "secret-a")
        backend_b = HmacBackend("project-b", "secret-b")

        payload = b'{"token_id":"test"}'
        signed = backend_a.sign(payload)
        serialized = signed.serialize()

        # B cannot verify A's token
        assert backend_b.verify(serialized) is None
        # A can verify its own token
        assert backend_a.verify(serialized) == payload

    def test_get_signing_backend_requires_secret(self):
        """Factory raises when CU_PROJECT_SECRET is empty."""
        from contextunity.core.exceptions import ConfigurationError
        from contextunity.core.signing import get_signing_backend, reset_signing_backend

        reset_signing_backend()
        with pytest.raises(ConfigurationError, match="CU_PROJECT_SECRET"):
            get_signing_backend(project_id="test", project_secret="")

    def test_get_signing_backend_requires_project_id(self):
        """Factory raises when no project_id and no cached backend."""
        from contextunity.core.exceptions import ConfigurationError
        from contextunity.core.signing import get_signing_backend, reset_signing_backend

        reset_signing_backend()
        with pytest.raises(ConfigurationError, match="signing backend"):
            get_signing_backend(project_id="", project_secret="secret")

    def test_get_signing_backend_hmac_mode(self):
        """Factory returns HmacBackend when only project_secret is provided."""
        from contextunity.core.signing import HmacBackend, get_signing_backend, reset_signing_backend

        reset_signing_backend()
        backend = get_signing_backend(project_id="test", project_secret="my-secret", shield_url="")
        assert isinstance(backend, HmacBackend)
        reset_signing_backend()

    def test_get_signing_backend_caches(self):
        """Factory caches backend for subsequent calls."""
        from contextunity.core.signing import (
            HmacBackend,
            get_signing_backend,
            reset_signing_backend,
            set_signing_backend,
        )

        reset_signing_backend()
        backend = HmacBackend("cached-project", "cached-secret")
        set_signing_backend(backend)

        # Calling without args returns the cached backend
        result = get_signing_backend()
        assert result is backend
        reset_signing_backend()

    def test_unsigned_backend_removed(self):
        """UnsignedBackend must NOT exist in signing module."""
        import contextunity.core.signing as signing_mod

        assert not hasattr(signing_mod, "UnsignedBackend"), (
            "UnsignedBackend is deprecated and must be removed. Security is always enforced."
        )

    def test_enforcement_mode_removed(self):
        """EnforcementMode must NOT exist in security module."""
        import contextunity.core.security.interceptors as interceptors_mod

        assert not hasattr(interceptors_mod, "EnforcementMode"), (
            "EnforcementMode is deprecated. Security is always enforced."
        )

    def test_signed_payload_serialize_format(self):
        """SignedPayload.serialize() produces kid.payload.signature format."""
        from contextunity.core.signing import SignedPayload

        sp = SignedPayload(payload="abc", signature="def", kid="key-1", algorithm="test")
        assert sp.serialize() == "key-1.abc.def"


# =========================================
# Test 8: SharedSecurityConfig conformance
# =========================================


class TestSharedSecurityConfig:
    """Verify SharedSecurityConfig works correctly."""

    def test_default_values(self):
        """Default config should load without error."""
        from contextunity.core.config import SharedSecurityConfig

        cfg = SharedSecurityConfig()
        assert isinstance(cfg, SharedSecurityConfig)

    def test_shared_config_has_security(self):
        """SharedConfig.security is a SharedSecurityConfig."""
        from contextunity.core.config import SharedConfig, SharedSecurityConfig

        cfg = SharedConfig()
        assert isinstance(cfg.security, SharedSecurityConfig)

    def test_legacy_fields_removed(self):
        """SharedSecurityConfig must NOT have legacy fields."""
        from contextunity.core.config import SharedSecurityConfig

        cfg = SharedSecurityConfig()
        assert not hasattr(cfg, "enabled"), "enabled field is deprecated"
        assert not hasattr(cfg, "signing_backend"), "signing_backend field is deprecated"
        assert not hasattr(cfg, "shared_secret"), "shared_secret field is deprecated"
        assert not hasattr(cfg, "signing_key_id"), "signing_key_id field is deprecated"
        assert not hasattr(cfg, "private_key_path"), "private_key_path field is deprecated"
        assert not hasattr(cfg, "public_key_path"), "public_key_path field is deprecated"
        assert not hasattr(cfg, "kms_key_resource"), "kms_key_resource field is deprecated"
        assert not hasattr(cfg, "token_ttl_seconds"), "token_ttl_seconds field is deprecated"
        assert not hasattr(cfg, "token_issuer"), "token_issuer field is deprecated"

    def test_signing_backend_type_removed(self):
        """SigningBackendType enum must NOT exist in config."""
        import contextunity.core.config as config_mod

        assert not hasattr(config_mod, "SigningBackendType"), (
            "SigningBackendType is deprecated. Security is driven by "
            "CU_PROJECT_SECRET / CU_SHIELD_GRPC_URL environment variables."
        )
