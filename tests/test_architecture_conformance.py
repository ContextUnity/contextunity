"""Architecture conformance tests for all ContextUnity services.

These tests enforce architectural invariants across the ENTIRE monorepo:

1. NO direct os.environ/os.getenv for settings that should come from config
2. NO duplicated SecurityConfig — must extend SharedSecurityConfig
3. ALL services must have proper __all__ exports
4. ALL gRPC services must use contextcore proto stubs
5. NO hardcoded secrets, passwords, or API keys in source code
6. Token handling must use contextcore.token_utils, not inline crypto

Run:
    uv run pytest tests/test_architecture_conformance.py -v
"""

from __future__ import annotations

import ast
import os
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
    r'os\.getenv\s*\(\s*["\']REDIS_URL["\']',
    r'os\.environ\s*\[\s*["\']REDIS_URL["\']',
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
    "settings.py",     # Django settings
}

# Patterns that indicate hardcoded secrets
SECRET_PATTERNS = [
    r'(?:password|passwd|secret|api_key|apikey|token)\s*=\s*["\'][^"\']{8,}["\']',
    r'Bearer\s+[A-Za-z0-9\-._~+/]+=*(?:\s|$)',
]

# Files to exclude from scanning
EXCLUDE_PATTERNS = {
    "__pycache__",
    ".pyc",
    "node_modules",
    ".git",
    "migrations",
    "_pb2.py",      # Generated gRPC code
    "_pb2_grpc.py", # Generated gRPC code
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
            msg += (
                "\nUse SharedConfig or service-specific config instead. "
                "See contextcore-rules.md #4."
            )
            pytest.fail(msg)


# =========================================
# Test 2: No duplicated SecurityConfig
# =========================================


class TestNoSecurityConfigDuplication:
    """Ensure services don't define their own SecurityConfig from scratch."""

    def test_no_standalone_security_config(self):
        """Services should extend SharedSecurityConfig, not define from scratch."""
        violations = []
        for filepath in _get_all_python_files():
            # Skip contextcore itself (it defines the base)
            if "contextcore" in filepath.parts and filepath.name == "config.py":
                continue

            content = filepath.read_text(encoding="utf-8", errors="replace")

            # Look for class SecurityConfig that doesn't inherit SharedSecurityConfig
            if "class SecurityConfig" in content:
                # Check if it extends SharedSecurityConfig
                if "SharedSecurityConfig" not in content:
                    rel = filepath.relative_to(MONOREPO_ROOT)
                    violations.append(str(rel))

        if violations:
            msg = "Standalone SecurityConfig found (should extend SharedSecurityConfig):\n"
            for v in violations:
                msg += f"  {v}\n"
            msg += (
                "\nMigrate to: from contextcore.config import SharedSecurityConfig\n"
                "and extend it with service-specific fields."
            )
            pytest.fail(msg)


# =========================================
# Test 3: All public modules have __all__
# =========================================


class TestExplicitExports:
    """Ensure all public modules define __all__."""

    @pytest.fixture
    def modules_without_all(self) -> list[str]:
        """Find modules that should have __all__ but don't."""
        violations = []
        for filepath in _get_all_python_files():
            # Skip __init__.py, tests, generated files
            if filepath.name.startswith("_"):
                continue
            if "test" in filepath.name:
                continue

            content = filepath.read_text(encoding="utf-8", errors="replace")

            # If file defines public classes/functions, it should have __all__
            has_public = False
            for line in content.split("\n"):
                stripped = line.strip()
                if stripped.startswith("class ") and not stripped.startswith(
                    "class _"
                ):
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
        """Public modules must define __all__ for explicit API surface."""
        if modules_without_all:
            msg = "Public modules without __all__:\n"
            for v in modules_without_all:
                msg += f"  {v}\n"
            msg += "\nAdd __all__ = [...] to each module. See contextcore-rules.md #2."
            pytest.fail(msg)


# =========================================
# Test 4: No hardcoded secrets
# =========================================


class TestNoHardcodedSecrets:
    """Ensure no hardcoded secrets in source code."""

    # nosec comments and test files are exempt
    EXEMPT_PREFIXES = {"#", "nosec", "test_", "fixture"}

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
                for pattern in SECRET_PATTERNS:
                    if re.search(pattern, line, re.IGNORECASE):
                        # Exclude obvious non-secrets
                        if any(
                            safe in line.lower()
                            for safe in [
                                'default=""',
                                "default=''",
                                'description=',
                                '""',
                                "Field(",
                                "env=",
                            ]
                        ):
                            continue
                        rel = filepath.relative_to(MONOREPO_ROOT)
                        violations.append(
                            (str(rel), line_num, stripped[:120])
                        )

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
            msg += (
                "\nUse: from contextcore import brain_pb2, brain_pb2_grpc\n"
                "See contextcore-rules.md #1."
            )
            pytest.fail(msg)


# =========================================
# Test 7: contextcore signing module integrity
# =========================================


class TestSigningModuleIntegrity:
    """Verify the signing module exports and protocol conformance."""

    def test_hmac_backend_implements_protocol(self):
        """HmacBackend must satisfy SigningBackend protocol."""
        from contextcore.signing import HmacBackend, SigningBackend

        backend = HmacBackend(secret_key="test")
        assert isinstance(backend, SigningBackend)

    def test_hmac_sign_verify_roundtrip(self):
        """HmacBackend sign/verify roundtrip works."""
        from contextcore.signing import HmacBackend

        backend = HmacBackend(secret_key="test-key-123")
        payload = b'{"token_id":"abc","permissions":["read"]}'
        signed = backend.sign(payload)
        assert signed.kid == "hmac-001"
        assert signed.algorithm == "hmac-sha256"

        serialized = signed.serialize()
        verified = backend.verify(serialized)
        assert verified == payload

    def test_hmac_wrong_key_rejects(self):
        """HmacBackend rejects tokens signed with different key."""
        from contextcore.signing import HmacBackend

        signer = HmacBackend(secret_key="key-A")
        verifier = HmacBackend(secret_key="key-B")

        payload = b'{"test": true}'
        signed = signer.sign(payload)
        serialized = signed.serialize()

        verified = verifier.verify(serialized)
        assert verified is None

    def test_create_signing_backend_hmac(self):
        """Factory creates HmacBackend correctly."""
        from contextcore.signing import HmacBackend, create_signing_backend

        backend = create_signing_backend(backend_type="hmac", secret_key="x")
        assert isinstance(backend, HmacBackend)

    def test_create_signing_backend_unknown_raises(self):
        """Factory rejects unknown backend types."""
        from contextcore.signing import create_signing_backend

        with pytest.raises(ValueError, match="Unknown signing backend"):
            create_signing_backend(backend_type="rsa")

    def test_ed25519_not_yet_implemented(self):
        """Ed25519Backend raises NotImplementedError."""
        from contextcore.signing import Ed25519Backend

        backend = Ed25519Backend(kid="test")
        with pytest.raises(NotImplementedError):
            backend.sign(b"data")
        with pytest.raises(NotImplementedError):
            backend.verify("data")


# =========================================
# Test 8: SharedSecurityConfig conformance
# =========================================


class TestSharedSecurityConfig:
    """Verify SharedSecurityConfig works correctly."""

    def test_default_values(self):
        """Default config should be safe (disabled, HMAC)."""
        from contextcore.config import SharedSecurityConfig

        cfg = SharedSecurityConfig()
        assert cfg.enabled is False
        assert cfg.signing_backend == "hmac"
        assert cfg.signing_key_id == "hmac-001"
        assert cfg.secret_key == ""

    def test_shared_config_security_property(self):
        """SharedConfig.secret_key delegates to security.secret_key."""
        from contextcore.config import SharedConfig, SharedSecurityConfig

        cfg = SharedConfig(
            security=SharedSecurityConfig(secret_key="my-secret")
        )
        assert cfg.secret_key == "my-secret"

    def test_load_from_env(self, monkeypatch):
        """load_shared_config_from_env loads security settings."""
        from contextcore.config import load_shared_config_from_env

        monkeypatch.setenv("SECURITY_ENABLED", "true")
        monkeypatch.setenv("SIGNING_BACKEND", "hmac")
        monkeypatch.setenv("CONTEXTUNITY_SECRET_KEY", "test-key")
        monkeypatch.setenv("SIGNING_KEY_ID", "hmac-002")

        cfg = load_shared_config_from_env()
        assert cfg.security.enabled is True
        assert cfg.security.signing_backend == "hmac"
        assert cfg.security.secret_key == "test-key"
        assert cfg.security.signing_key_id == "hmac-002"
