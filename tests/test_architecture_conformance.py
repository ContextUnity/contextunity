"""Architecture conformance tests for all ContextUnity services.

These tests enforce architectural invariants across the ENTIRE monorepo:

1. NO direct os.environ/os.getenv for settings that should come from config
2. NO duplicated SecurityConfig — must extend SharedSecurityConfig or be clearly scoped
3. ALL services must have proper __all__ exports
4. ALL gRPC services must use contextcore proto stubs
5. NO hardcoded secrets, passwords, or API keys in source code
6. Token handling must use contextcore.token_utils, not inline crypto

Run:
    uv run pytest tests/test_architecture_conformance.py -v
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

# Root of the monorepo
MONOREPO_ROOT = Path(__file__).parent.parent
SERVICES_DIR = MONOREPO_ROOT / "services"

# Services to scan
SERVICE_NAMES = [
    "contextbrain",
    "contextcommerce",
    "contextcore",
    "contextrouter",
    "contextshield",
    "contextworker",
]

# Env vars that MUST come from config, never direct os.getenv
FORBIDDEN_GETENV_PATTERNS = [
    r'os\.getenv\s*\(\s*["\']CONTEXTUNITY_SECRET_KEY["\']',
    r'os\.environ\s*\[\s*["\']CONTEXTUNITY_SECRET_KEY["\']',
    r'os\.getenv\s*\(\s*["\']LOG_LEVEL["\']',
    r'os\.environ\s*\[\s*["\']LOG_LEVEL["\']',
    r'os\.getenv\s*\(\s*["\']SIGNING_BACKEND["\']',
    r'os\.environ\s*\[\s*["\']SIGNING_BACKEND["\']',
    r'os\.getenv\s*\(\s*["\']SIGNING_KEY_ID["\']',
    r'os\.environ\s*\[\s*["\']SIGNING_KEY_ID["\']',
]

# Files where config loading IS allowed (the config modules themselves)
CONFIG_ALLOWLIST = {
    "config.py",
    "token_utils.py",  # legacy fallback in _get_default_backend
    "settings.py",  # Django settings
    "discovery.py",  # service discovery fallback for REDIS_URL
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


def _get_python_files(service_name: str) -> list[Path]:
    """Get all Python files for a service (src only, not tests)."""
    src_dir = SERVICES_DIR / service_name / "src"
    if not src_dir.exists():
        return []
    files = []
    for path in src_dir.rglob("*.py"):
        if any(excl in str(path) for excl in EXCLUDE_PATTERNS):
            continue
        files.append(path)
    return files


def _get_all_python_files() -> list[Path]:
    """Get all Python source files across all services."""
    all_files = []
    for service in SERVICE_NAMES:
        all_files.extend(_get_python_files(service))
    return all_files


# =========================================
# Test 1: No direct os.getenv for managed settings
# =========================================


class TestNoDirectOsGetenv:
    """Ensure services use config objects instead of direct os.getenv."""

    @pytest.fixture
    def violations(self) -> list[tuple[str, int, str]]:
        """Find all os.getenv violations across services."""
        results = []
        for filepath in _get_all_python_files():
            # Skip config files (they're allowed to read env)
            if filepath.name in CONFIG_ALLOWLIST:
                continue

            content = filepath.read_text(encoding="utf-8", errors="replace")
            for line_num, line in enumerate(content.split("\n"), 1):
                # Skip comments
                stripped = line.strip()
                if stripped.startswith("#"):
                    continue
                for pattern in FORBIDDEN_GETENV_PATTERNS:
                    if re.search(pattern, line):
                        rel = filepath.relative_to(MONOREPO_ROOT)
                        results.append((str(rel), line_num, stripped))
        return results

    def test_no_forbidden_getenv(self, violations):
        """No managed settings should be read via direct os.getenv."""
        if violations:
            msg = "Direct os.getenv for managed settings found:\n"
            for filepath, line_num, line in violations:
                msg += f"  {filepath}:{line_num}: {line}\n"
            msg += "\nUse SharedConfig or service-specific config instead. See contextcore-rules.md #4."
            pytest.fail(msg)


# =========================================
# Test 2: No duplicated SharedSecurityConfig
# =========================================


class TestNoSecurityConfigDuplication:
    """Ensure services don't re-define SharedSecurityConfig from scratch.

    Legitimate SecurityConfig names exist in:
    - contextcore/config.py → SharedSecurityConfig (the canonical base)
    - contextcore/security.py → SecurityConfig (guard/interceptor dataclass, different purpose)
    - contextbrain/core/config/security.py → SecurityConfig (domain-specific policies)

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
            # Skip contextcore (it defines the bases)
            if "contextcore" in filepath.parts:
                continue
            # Skip contextbrain's domain-specific security config
            if "contextbrain" in filepath.parts and filepath.name == "security.py":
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
                "\nMigrate to: from contextcore.config import SharedSecurityConfig\n"
                "and extend it with service-specific fields."
            )
            pytest.fail(msg)


# =========================================
# Test 3: Public API modules have __all__
# =========================================


def _get_public_api_modules() -> list[Path]:
    """Get modules that are part of a service's PUBLIC API surface.

    Only checks modules imported from the **top-level package __init__.py**
    (e.g. contextcore/__init__.py, contextbrain/__init__.py).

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
            msg += "\nAdd __all__ = [...] to each module. See contextcore-rules.md #2."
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
            msg += "\nMove secrets to config/env. See contextcore-rules.md #4."
            pytest.fail(msg)


# =========================================
# Test 5: Token handling uses contextcore
# =========================================


class TestTokenHandlingCentralized:
    """Ensure token handling goes through contextcore.token_utils."""

    def test_no_inline_hmac_in_services(self):
        """Services should not have inline HMAC token code."""
        violations = []
        for filepath in _get_all_python_files():
            # Skip contextcore itself
            if "contextcore" in filepath.parts:
                continue

            content = filepath.read_text(encoding="utf-8", errors="replace")

            # Look for inline HMAC usage (not imported from contextcore)
            if "hmac.new(" in content or "hmac.HMAC(" in content:
                # Check if it's imported from contextcore
                if "from contextcore" not in content:
                    rel = filepath.relative_to(MONOREPO_ROOT)
                    violations.append(str(rel))

        if violations:
            msg = "Inline HMAC token code found (should use contextcore.token_utils):\n"
            for v in violations:
                msg += f"  {v}\n"
            msg += "\nUse: from contextcore import serialize_token, parse_token_string"
            pytest.fail(msg)


# =========================================
# Test 6: gRPC proto imports from contextcore
# =========================================


class TestGrpcProtosFromCore:
    """Ensure gRPC proto stubs are imported from contextcore, not local copies."""

    def test_no_local_proto_imports(self):
        """Services must import proto stubs from contextcore, not local copies."""
        violations = []
        for filepath in _get_all_python_files():
            # Skip contextcore itself (it defines the protos)
            if "contextcore" in filepath.parts:
                continue

            content = filepath.read_text(encoding="utf-8", errors="replace")

            for line_num, line in enumerate(content.split("\n"), 1):
                stripped = line.strip()
                if stripped.startswith("#"):
                    continue

                # Check for local proto imports (not from contextcore)
                if re.search(r"from\s+\.\s*import\s+\w+_pb2", stripped):
                    rel = filepath.relative_to(MONOREPO_ROOT)
                    violations.append((str(rel), line_num, stripped))
                elif re.search(
                    r"import\s+(?:brain|commerce|worker|router|context_unit)_pb2",
                    stripped,
                ):
                    if "contextcore" not in stripped:
                        rel = filepath.relative_to(MONOREPO_ROOT)
                        violations.append((str(rel), line_num, stripped))

        if violations:
            msg = "Local proto imports found (should use contextcore):\n"
            for filepath, line_num, line in violations:
                msg += f"  {filepath}:{line_num}: {line}\n"
            msg += "\nUse: from contextcore import brain_pb2, brain_pb2_grpc\nSee contextcore-rules.md #1."
            pytest.fail(msg)


# =========================================
# Test 7: Signing module integrity
# =========================================


class TestSigningModuleIntegrity:
    """Verify the signing module exports and protocol conformance."""

    def test_unsigned_backend_implements_protocol(self):
        """UnsignedBackend must satisfy SigningBackend protocol."""
        from contextcore.signing import SigningBackend, UnsignedBackend

        backend = UnsignedBackend()
        assert isinstance(backend, SigningBackend)

    def test_unsigned_backend_sign_verify_roundtrip(self):
        """UnsignedBackend sign/verify roundtrip works."""
        from contextcore.signing import UnsignedBackend

        backend = UnsignedBackend()
        payload = b'{"token_id":"abc","permissions":["read"]}'
        signed = backend.sign(payload)
        assert signed.kid == "unsigned"
        assert signed.algorithm == "none"

        serialized = signed.serialize()
        verified = backend.verify(serialized)
        assert verified == payload

    def test_unsigned_backend_verify_empty_string(self):
        """UnsignedBackend returns None for empty input."""
        from contextcore.signing import UnsignedBackend

        backend = UnsignedBackend()
        assert backend.verify("") is None
        assert backend.verify("   ") is None

    def test_get_signing_backend_disabled(self):
        """Factory returns UnsignedBackend when security is disabled."""
        from contextcore.signing import UnsignedBackend, get_signing_backend

        backend = get_signing_backend(config=None)
        assert isinstance(backend, UnsignedBackend)

    def test_get_signing_backend_enabled_requires_keys(self):
        """Factory raises when enabled but no key paths provided.

        contextshield is installed in the monorepo so Ed25519Backend is used,
        which requires either private_key_path or public_key_path.
        """
        try:
            import contextshield  # noqa: F401
        except ImportError:
            pytest.skip("contextshield not installed, cannot test Ed25519Backend validation")

        from contextcore.config import SharedSecurityConfig
        from contextcore.signing import get_signing_backend

        cfg = SharedSecurityConfig(enabled=True)
        with pytest.raises(ValueError, match="private_key_path.*public_key_path|requires"):
            get_signing_backend(config=cfg)

    def test_signed_payload_serialize_format(self):
        """SignedPayload.serialize() produces kid.payload.signature format."""
        from contextcore.signing import SignedPayload

        sp = SignedPayload(payload="abc", signature="def", kid="key-1", algorithm="test")
        assert sp.serialize() == "key-1.abc.def"


# =========================================
# Test 8: SharedSecurityConfig conformance
# =========================================


class TestSharedSecurityConfig:
    """Verify SharedSecurityConfig works correctly."""

    def test_default_values(self):
        """Default config should be safe (disabled, ED25519)."""
        from contextcore.config import SharedSecurityConfig

        cfg = SharedSecurityConfig()
        assert cfg.enabled is False
        assert cfg.signing_backend.value == "ed25519"
        assert cfg.signing_key_id == "ed25519-001"
        assert cfg.private_key_path == ""
        assert cfg.public_key_path == ""

    def test_shared_config_has_security(self):
        """SharedConfig.security is a SharedSecurityConfig."""
        from contextcore.config import SharedConfig, SharedSecurityConfig

        cfg = SharedConfig()
        assert isinstance(cfg.security, SharedSecurityConfig)
        assert cfg.security.enabled is False

    def test_security_config_with_custom_values(self):
        """SharedSecurityConfig accepts custom values."""
        from contextcore.config import SharedSecurityConfig, SigningBackendType

        cfg = SharedSecurityConfig(
            enabled=True,
            signing_backend=SigningBackendType.KMS,
            signing_key_id="kms-prod-001",
            kms_key_resource="projects/p/locations/l/keyRings/kr/cryptoKeys/k",
        )
        assert cfg.enabled is True
        assert cfg.signing_backend == SigningBackendType.KMS
        assert cfg.signing_key_id == "kms-prod-001"
        assert "projects/p" in cfg.kms_key_resource

    def test_load_from_env(self, monkeypatch):
        """load_shared_config_from_env loads security settings."""
        from contextcore.config import load_shared_config_from_env

        monkeypatch.setenv("SECURITY_ENABLED", "true")
        monkeypatch.setenv("SIGNING_BACKEND", "ed25519")
        monkeypatch.setenv("SIGNING_KEY_ID", "ed25519-002")
        monkeypatch.setenv("SIGNING_PRIVATE_KEY_PATH", "/tmp/test.key")

        cfg = load_shared_config_from_env()
        assert cfg.security.enabled is True
        assert cfg.security.signing_key_id == "ed25519-002"
        assert cfg.security.private_key_path == "/tmp/test.key"
