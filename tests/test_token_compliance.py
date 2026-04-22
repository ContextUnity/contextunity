"""Token compliance tests — automated gRPC call scanner.

Scans the codebase for gRPC client calls and verifies that EVERY call
includes a ContextToken. This is a static-analysis CI guard that prevents
introducing unauthenticated gRPC calls.

Checks:
  1. Every BrainClient() instantiation includes `token=` parameter
  2. Every WorkerClient() instantiation includes `token=` parameter
  3. No raw grpc.insecure_channel() outside of contextunity.core/grpc_utils.py
  4. Every service with a gRPC server has a PermissionInterceptor
  5. Every PermissionInterceptor maps all RPCs defined in its proto

Run:
    uv run pytest tests/test_token_compliance.py -v
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.contract

# Root of the monorepo
MONOREPO_ROOT = Path(__file__).parent.parent
SERVICES_DIR = MONOREPO_ROOT / "services"

# Services that contain application code (not just protos/stubs)
APPLICATION_SERVICES = {
    "brain": SERVICES_DIR / "brain",
    "commerce": MONOREPO_ROOT / "extensions" / "commerce",
    "core": MONOREPO_ROOT / "packages" / "core",
    "router": SERVICES_DIR / "router",
    "shield": SERVICES_DIR / "shield",
    "view": SERVICES_DIR / "view",
    "worker": SERVICES_DIR / "worker",
    "zero": SERVICES_DIR / "zero",
    "workshop": SERVICES_DIR / "workshop",
}

# Files to exclude from scanning
EXCLUDE_PATTERNS = {
    "__pycache__",
    ".pyc",
    "node_modules",
    ".git",
    "migrations",
    "_pb2.py",
    "_pb2_grpc.py",
}

# Files where tokenless BrainClient is acceptable
BRAIN_CLIENT_TOKEN_ALLOWLIST = {
    # SDK definition itself
    "contextunity/core/sdk/brain/__init__.py",
    "contextunity/core/sdk/brain/base.py",
    "contextunity/core/sdk/clients/brain/__init__.py",
    "contextunity/core/sdk/smart_client.py",
    # Test files — test isolation, mocks
    "core/tests.py",
    # brain_token.py modules — they CREATE the token + client pair
    "brain_token.py",
    # Docstring-only / deprecated files
    "catalogue/signals.py",
}

# Files where raw insecure_channel is acceptable
INSECURE_CHANNEL_ALLOWLIST = {
    "contextunity/core/grpc_utils.py",  # The utility that wraps channel creation
    "contextunity/shield/tls.py",  # TLS utility module
    "contextunity/core/sdk/brain/base.py",  # BrainClient uses grpc_utils internally
}


def _get_src_files(service_name: str) -> list[Path]:
    """Get all Python source files for a service (not tests)."""
    if service_name in APPLICATION_SERVICES:
        src_dir = APPLICATION_SERVICES[service_name] / "src"
    else:
        src_dir = SERVICES_DIR / service_name / "src"

    if not src_dir.exists():
        return []
    files = []
    for path in src_dir.rglob("*.py"):
        if any(excl in str(path) for excl in EXCLUDE_PATTERNS):
            continue
        files.append(path)
    return files


def _get_all_src_files() -> list[Path]:
    """Get all Python source files across all services."""
    all_files = []
    for service in APPLICATION_SERVICES:
        all_files.extend(_get_src_files(service))
    return all_files


def _is_in_allowlist(filepath: Path, allowlist: set[str]) -> bool:
    """Check if a file path matches any entry in the allowlist."""
    rel = str(filepath.relative_to(MONOREPO_ROOT))
    for entry in allowlist:
        if entry in rel:
            return True
    return False


# =========================================
# Test 1: BrainClient always has token=
# =========================================


class TestBrainClientTokenCompliance:
    """Every BrainClient() call outside the SDK must include token= parameter."""

    @pytest.fixture
    def violations(self) -> list[tuple[str, int, str]]:
        """Find BrainClient() calls without token=."""
        results = []
        pattern = re.compile(r"BrainClient\(")

        for filepath in _get_all_src_files():
            if _is_in_allowlist(filepath, BRAIN_CLIENT_TOKEN_ALLOWLIST):
                continue

            content = filepath.read_text(encoding="utf-8", errors="replace")
            lines = content.split("\n")

            for line_num, line in enumerate(lines, 1):
                stripped = line.strip()
                if stripped.startswith("#"):
                    continue
                if not pattern.search(stripped):
                    continue

                # Collect multi-line call (up to 5 lines forward)
                call_text = "\n".join(lines[line_num - 1 : line_num + 5])

                # Check if token= is in the call
                if "token=" not in call_text and "token =" not in call_text:
                    rel = filepath.relative_to(MONOREPO_ROOT)
                    results.append((str(rel), line_num, stripped[:120]))

        return results

    def test_all_brain_clients_have_token(self, violations):
        """Every BrainClient() must include a token= parameter."""
        if violations:
            msg = "BrainClient() calls WITHOUT token= found:\n"
            for filepath, line_num, line in violations:
                msg += f"  {filepath}:{line_num}: {line}\n"
            msg += (
                "\nAll BrainClient calls must include a ContextToken.\n"
                "Use: from <service>.core.brain_token import get_brain_service_token\n"
                "     BrainClient(host=..., token=get_brain_service_token())"
            )
            pytest.fail(msg)


# =========================================
# Test 2: WorkerClient always has token=
# =========================================


class TestWorkerClientTokenCompliance:
    """Every WorkerClient() call must include token= parameter."""

    @pytest.fixture
    def violations(self) -> list[tuple[str, int, str]]:
        """Find WorkerClient() calls without token=."""
        results = []
        pattern = re.compile(r"WorkerClient\(")
        # Allow the SDK definition itself
        allowlist = {
            "contextunity/core/sdk/worker_client.py",
            "contextunity/core/sdk/smart_client.py",
        }

        for filepath in _get_all_src_files():
            if _is_in_allowlist(filepath, allowlist):
                continue

            content = filepath.read_text(encoding="utf-8", errors="replace")
            lines = content.split("\n")

            for line_num, line in enumerate(lines, 1):
                stripped = line.strip()
                if stripped.startswith("#"):
                    continue
                if not pattern.search(stripped):
                    continue

                call_text = "\n".join(lines[line_num - 1 : line_num + 5])
                if "token=" not in call_text and "token =" not in call_text:
                    rel = filepath.relative_to(MONOREPO_ROOT)
                    results.append((str(rel), line_num, stripped[:120]))

        return results

    def test_all_worker_clients_have_token(self, violations):
        """Every WorkerClient() must include a token= parameter."""
        if violations:
            msg = "WorkerClient() calls WITHOUT token= found:\n"
            for filepath, line_num, line in violations:
                msg += f"  {filepath}:{line_num}: {line}\n"
            msg += (
                "\nAll WorkerClient calls must include a ContextToken.\n"
                "Use token= parameter when instantiating WorkerClient."
            )
            pytest.fail(msg)


# =========================================
# Test 3: No raw grpc.insecure_channel
# =========================================


class TestNoRawInsecureChannel:
    """Services must use create_channel_sync/async, not raw grpc.insecure_channel."""

    def test_no_raw_insecure_channel(self):
        """No raw grpc.insecure_channel() outside of grpc_utils."""
        violations = []
        pattern = re.compile(r"grpc\.insecure_channel\(")

        for filepath in _get_all_src_files():
            if _is_in_allowlist(filepath, INSECURE_CHANNEL_ALLOWLIST):
                continue

            content = filepath.read_text(encoding="utf-8", errors="replace")
            for line_num, line in enumerate(content.split("\n"), 1):
                stripped = line.strip()
                if stripped.startswith("#"):
                    continue
                if pattern.search(stripped):
                    rel = filepath.relative_to(MONOREPO_ROOT)
                    violations.append((str(rel), line_num, stripped[:120]))

        if violations:
            msg = "Raw grpc.insecure_channel() calls found:\n"
            for filepath, line_num, line in violations:
                msg += f"  {filepath}:{line_num}: {line}\n"
            msg += (
                "\nUse contextunity.core.grpc_utils.create_channel_sync() or "
                "create_channel_async() instead.\n"
                "These handle TLS and channel options centrally."
            )
            pytest.fail(msg)


# =========================================
# Test 4: All services have interceptors
# =========================================


class TestAllServicesHaveInterceptors:
    """Every gRPC service must have a PermissionInterceptor."""

    # Services that MUST have a PermissionInterceptor
    SERVICES_WITH_GRPC_SERVERS = {
        "brain": "BrainPermissionInterceptor",
        "router": "RouterPermissionInterceptor",
        "worker": "WorkerPermissionInterceptor",
        "zero": "ZeroPermissionInterceptor",
    }

    @pytest.mark.parametrize(
        "service,interceptor_name",
        SERVICES_WITH_GRPC_SERVERS.items(),
        ids=SERVICES_WITH_GRPC_SERVERS.keys(),
    )
    def test_service_has_interceptor(self, service: str, interceptor_name: str):
        """Service must define its PermissionInterceptor."""
        src_dir = APPLICATION_SERVICES.get(service, SERVICES_DIR / service) / "src"
        found = False

        for filepath in src_dir.rglob("*.py"):
            if any(excl in str(filepath) for excl in EXCLUDE_PATTERNS):
                continue
            content = filepath.read_text(encoding="utf-8", errors="replace")
            if f"class {interceptor_name}" in content:
                found = True
                break

        assert found, (
            f"{service} must define {interceptor_name}. "
            f"Create it as a thin wrapper around ServicePermissionInterceptor."
        )


# =========================================
# Test 5: Interceptors use EnforcementMode
# =========================================


class TestInterceptorsAlwaysEnforce:
    """All interceptors enforce security — no OFF/WARN/legacy flags."""

    def test_no_security_enabled_in_interceptors(self):
        """No interceptor file should reference security_enabled."""
        violations = []

        service_interceptor_services = [
            "brain",
            "router",
            "worker",
            "zero",
        ]

        for service in service_interceptor_services:
            for filepath in _get_src_files(service):
                if "interceptor" not in filepath.name.lower():
                    continue
                if "test" in str(filepath):
                    continue

                content = filepath.read_text(encoding="utf-8", errors="replace")
                for line_num, line in enumerate(content.split("\n"), 1):
                    stripped = line.strip()
                    if stripped.startswith("#"):
                        continue
                    if "security_enabled" in stripped:
                        rel = filepath.relative_to(MONOREPO_ROOT)
                        violations.append((str(rel), line_num, stripped[:120]))

        if violations:
            msg = "Deprecated security_enabled found in interceptor files:\n"
            for filepath, line_num, line in violations:
                msg += f"  {filepath}:{line_num}: {line}\n"
            msg += (
                "\nSecurity is always enforced. Remove security_enabled references.\n"
                "See security_asymmetric_isolation.plan.md."
            )
            pytest.fail(msg)

    def test_no_enforcement_mode_in_interceptors(self):
        """No interceptor should reference EnforcementMode (deprecated)."""
        violations = []

        service_interceptor_services = [
            "brain",
            "router",
            "worker",
            "zero",
        ]

        for service in service_interceptor_services:
            for filepath in _get_src_files(service):
                if "interceptor" not in filepath.name.lower():
                    continue
                if "test" in str(filepath):
                    continue

                content = filepath.read_text(encoding="utf-8", errors="replace")
                for line_num, line in enumerate(content.split("\n"), 1):
                    stripped = line.strip()
                    if stripped.startswith("#"):
                        continue
                    if "EnforcementMode" in stripped:
                        rel = filepath.relative_to(MONOREPO_ROOT)
                        violations.append((str(rel), line_num, stripped[:120]))

        if violations:
            msg = "Deprecated EnforcementMode found in interceptor files:\n"
            for filepath, line_num, line in violations:
                msg += f"  {filepath}:{line_num}: {line}\n"
            msg += "\nEnforcementMode is removed. Security is always enforced."
            pytest.fail(msg)

    def test_no_security_enabled_in_server_files(self):
        """Server bootstrap files should not reference SECURITY_ENABLED for interceptors."""
        violations = []
        server_filenames = {"server.py", "service.py"}

        for service in ["brain", "router", "worker", "zero"]:
            for filepath in _get_src_files(service):
                if filepath.name not in server_filenames:
                    continue

                content = filepath.read_text(encoding="utf-8", errors="replace")
                for line_num, line in enumerate(content.split("\n"), 1):
                    stripped = line.strip()
                    if stripped.startswith("#"):
                        continue
                    if "SECURITY_ENABLED" in stripped and "interceptor" in content.lower():
                        if not stripped.startswith(("'", '"', "#")):
                            rel = filepath.relative_to(MONOREPO_ROOT)
                            violations.append((str(rel), line_num, stripped[:120]))

        if violations:
            msg = "SECURITY_ENABLED env var used for interceptor init:\n"
            for filepath, line_num, line in violations:
                msg += f"  {filepath}:{line_num}: {line}\n"
            msg += "\nSecurity is always enforced. Remove SECURITY_ENABLED."
            pytest.fail(msg)


# =========================================
# Test 6: Each service has a brain_token.py
# =========================================


class TestServiceBrainTokenModules:
    """Services that call BrainClient must have a brain_token.py module."""

    # Services that are known to call BrainClient
    SERVICES_USING_BRAIN = [
        "router",
        "commerce",
        "worker",
        "view",
        "zero",
    ]

    @pytest.mark.parametrize("service", SERVICES_USING_BRAIN)
    def test_service_has_brain_token_module(self, service: str):
        """Service must have a brain_token.py for centralized token creation."""
        src_dir = APPLICATION_SERVICES.get(service, SERVICES_DIR / service) / "src"
        found = False

        for filepath in src_dir.rglob("brain_token.py"):
            if any(excl in str(filepath) for excl in EXCLUDE_PATTERNS):
                continue
            content = filepath.read_text(encoding="utf-8", errors="replace")
            if "get_brain_service_token" in content or "get_system_token" in content:
                found = True
                break

        assert found, (
            f"{service} calls BrainClient but has no brain_token.py module.\n"
            f"Create one with get_brain_service_token() following the existing pattern."
        )


# =========================================
# Test 7: RPC permission map completeness
# =========================================


class TestRPCPermissionMapCompleteness:
    """Each service's RPC_PERMISSION_MAP must cover all its RPCs."""

    @staticmethod
    def _get_proto_rpcs(servicer_class) -> set[str]:
        """Extract real RPC method names from a gRPC servicer class.

        Filters to only PascalCase methods (gRPC convention) and excludes
        Python built-in methods.
        """
        return {
            name
            for name in dir(servicer_class)
            if (not name.startswith("_") and name[0].isupper() and callable(getattr(servicer_class, name)))
        }

    def test_brain_rpc_map_covers_implemented_rpcs(self):
        """Brain RPC map must cover all RPCs the service actually implements."""
        pytest.importorskip("contextunity.brain")
        from contextunity.brain.service.interceptors import RPC_PERMISSION_MAP
        from contextunity.core import brain_pb2_grpc

        mapped_rpcs = set(RPC_PERMISSION_MAP.keys())
        implemented_rpcs = self._get_proto_rpcs(brain_pb2_grpc.BrainServiceServicer())
        missing = implemented_rpcs - mapped_rpcs
        phantom = mapped_rpcs - implemented_rpcs
        assert not missing, f"Brain RPCs missing from RPC_PERMISSION_MAP: {missing}"
        assert not phantom, f"Brain RPC_PERMISSION_MAP has phantom RPCs: {phantom}"
        # Every mapped RPC must have a non-empty permission
        for rpc, perm in RPC_PERMISSION_MAP.items():
            assert perm, f"Brain RPC {rpc} has empty permission string"
            assert ":" in perm, f"Brain RPC {rpc} permission '{perm}' missing namespace separator"

    def test_router_rpc_map_covers_all_known_rpcs(self):
        """Router RPC map must cover all known Router RPCs."""
        from contextunity.router.service.interceptors import RPC_PERMISSION_MAP

        expected = {
            "ExecuteAgent",
            "StreamAgent",
            "ExecuteDispatcher",
            "StreamDispatcher",
            "RegisterManifest",
            "ToolExecutorStream",
            "ExecuteNode",
        }
        mapped = set(RPC_PERMISSION_MAP.keys())
        missing = expected - mapped
        assert not missing, f"Router RPCs missing from RPC_PERMISSION_MAP: {missing}"

    def test_worker_rpc_map_covers_all_known_rpcs(self):
        """Worker RPC map must cover all known Worker RPCs."""
        from contextunity.worker.interceptors import RPC_PERMISSION_MAP

        expected = {"StartWorkflow", "GetTaskStatus", "ExecuteCode", "RegisterSchedules"}
        mapped = set(RPC_PERMISSION_MAP.keys())
        missing = expected - mapped
        assert not missing, f"Worker RPCs missing from RPC_PERMISSION_MAP: {missing}"

    def test_zero_rpc_map_covers_all_known_rpcs(self):
        """Zero RPC map must cover all known Zero RPCs."""
        from contextunity.zero.service.interceptors import RPC_PERMISSION_MAP

        expected = {
            "Anonymize",
            "Deanonymize",
            "ScanPII",
            "ProcessPrompt",
            "DestroySession",
            "GetStats",
        }
        mapped = set(RPC_PERMISSION_MAP.keys())
        missing = expected - mapped
        assert not missing, f"Zero RPCs missing from RPC_PERMISSION_MAP: {missing}"

    def test_all_rpc_maps_have_valid_permissions(self):
        """All RPC permission values must be non-empty and namespaced."""
        pytest.importorskip("contextunity.brain")
        from contextunity.brain.service.interceptors import RPC_PERMISSION_MAP as brain_map
        from contextunity.router.service.interceptors import RPC_PERMISSION_MAP as router_map
        from contextunity.worker.interceptors import RPC_PERMISSION_MAP as worker_map
        from contextunity.zero.service.interceptors import RPC_PERMISSION_MAP as zero_map

        for label, rpc_map in [
            ("Brain", brain_map),
            ("Router", router_map),
            ("Worker", worker_map),
            ("Zero", zero_map),
        ]:
            for rpc, perm in rpc_map.items():
                if label == "Router" and rpc in {"RegisterManifest", "ToolExecutorStream"}:
                    assert perm == "", f"{label}/{rpc} must have empty permission"
                else:
                    assert perm, f"{label}/{rpc} has empty permission"
                    assert ":" in perm, f"{label}/{rpc} permission '{perm}' missing ':'"
