"""Tests for ZeroPermissionInterceptor and permission scopes."""

from __future__ import annotations

from contextunity.core.permissions import (
    NAMESPACE_PROFILES,
    Permissions,
    expand_permissions,
)
from contextunity.core.security import check_permission
from contextunity.core.security.interceptors import _extract_rpc_name
from contextunity.zero.service.interceptors import (
    RPC_PERMISSION_MAP,
    ZeroPermissionInterceptor,
)

# ── Permission Constants ────────────────────────────────────────


class TestZeroPermissionConstants:
    """Verify new Zero permission constants exist."""

    def test_zero_anonymize_exists(self):
        assert Permissions.ZERO_ANONYMIZE == "zero:anonymize"

    def test_zero_deanonymize_exists(self):
        assert Permissions.ZERO_DEANONYMIZE == "zero:deanonymize"

    def test_zero_check_pii_exists(self):
        assert Permissions.ZERO_CHECK_PII == "zero:check_pii"

    def test_zero_audit_exists(self):
        assert Permissions.ZERO_AUDIT == "zero:audit"


# ── Permission Inheritance ──────────────────────────────────────


class TestZeroPermissionInheritance:
    """zero:anonymize implies zero:deanonymize and zero:check_pii."""

    def test_anonymize_implies_deanonymize(self):
        perms = (Permissions.ZERO_ANONYMIZE,)
        expanded = expand_permissions(perms)
        assert Permissions.ZERO_DEANONYMIZE in expanded

    def test_anonymize_implies_check_pii(self):
        perms = (Permissions.ZERO_ANONYMIZE,)
        expanded = expand_permissions(perms)
        assert Permissions.ZERO_CHECK_PII in expanded

    def test_anonymize_does_not_imply_audit(self):
        perms = (Permissions.ZERO_ANONYMIZE,)
        expanded = expand_permissions(perms)
        assert Permissions.ZERO_AUDIT not in expanded

    def test_deanonymize_standalone(self):
        """deanonymize alone should not expand to anonymize."""
        perms = (Permissions.ZERO_DEANONYMIZE,)
        expanded = expand_permissions(perms)
        assert Permissions.ZERO_ANONYMIZE not in expanded


# ── Namespace Profiles ──────────────────────────────────────────


class TestZeroInProfiles:
    """Verify Zero permissions are in the right profiles."""

    def test_pro_has_zero_anonymize(self):
        assert Permissions.ZERO_ANONYMIZE in NAMESPACE_PROFILES["pro"]

    def test_system_has_zero_anonymize(self):
        assert Permissions.ZERO_ANONYMIZE in NAMESPACE_PROFILES["system"]

    def test_system_has_zero_audit(self):
        assert Permissions.ZERO_AUDIT in NAMESPACE_PROFILES["system"]

    def test_free_no_zero(self):
        assert Permissions.ZERO_ANONYMIZE not in NAMESPACE_PROFILES["free"]

    def test_default_no_zero(self):
        assert Permissions.ZERO_ANONYMIZE not in NAMESPACE_PROFILES["default"]


# ── RPC Permission Map ──────────────────────────────────────────


class TestRPCPermissionMap:
    """Verify all Zero RPCs are mapped to correct permissions."""

    def test_anonymize_mapped(self):
        assert RPC_PERMISSION_MAP["Anonymize"] == Permissions.ZERO_ANONYMIZE

    def test_deanonymize_mapped(self):
        assert RPC_PERMISSION_MAP["Deanonymize"] == Permissions.ZERO_DEANONYMIZE

    def test_scan_pii_mapped(self):
        assert RPC_PERMISSION_MAP["ScanPII"] == Permissions.ZERO_CHECK_PII

    def test_process_prompt_mapped(self):
        assert RPC_PERMISSION_MAP["ProcessPrompt"] == Permissions.ZERO_ANONYMIZE

    def test_destroy_session_mapped(self):
        assert RPC_PERMISSION_MAP["DestroySession"] == Permissions.ZERO_ANONYMIZE

    def test_get_stats_mapped(self):
        assert RPC_PERMISSION_MAP["GetStats"] == Permissions.ZERO_AUDIT

    def test_all_rpcs_covered(self):
        """Every Zero RPC must be in the map."""
        expected_rpcs = {
            "Anonymize",
            "Deanonymize",
            "ScanPII",
            "ProcessPrompt",
            "DestroySession",
            "GetStats",
        }
        assert set(RPC_PERMISSION_MAP.keys()) == expected_rpcs


# ── Permission Check Function ───────────────────────────────────


class TestCheckZeroPermission:
    """Test the permission check helper."""

    def test_direct_permission_allowed(self):
        from contextunity.core import ContextToken

        token = ContextToken(
            token_id="t1",
            permissions=(Permissions.ZERO_ANONYMIZE,),
        )
        result = check_permission(token, Permissions.ZERO_ANONYMIZE)
        assert result is None

    def test_inherited_permission_allowed(self):
        """zero:anonymize should grant zero:deanonymize via inheritance."""
        from contextunity.core import ContextToken

        token = ContextToken(
            token_id="t2",
            permissions=(Permissions.ZERO_ANONYMIZE,),
        )
        result = check_permission(token, Permissions.ZERO_DEANONYMIZE)
        assert result is None

    def test_missing_permission_denied(self):
        from contextunity.core import ContextToken

        token = ContextToken(
            token_id="t3",
            permissions=(Permissions.BRAIN_READ,),
        )
        result = check_permission(token, Permissions.ZERO_ANONYMIZE)
        assert result is not None
        assert "missing permission" in result


# ── Interceptor ─────────────────────────────────────────────────


class TestZeroPermissionInterceptor:
    """Test interceptor construction."""

    def test_instantiates(self):
        interceptor = ZeroPermissionInterceptor()
        assert interceptor._service_name == "Zero"


# ── Proto-driven coverage ───────────────────────────────────────


def _get_proto_rpc_names() -> set[str]:
    """Extract all RPC method names from ZeroService descriptor."""
    import contextunity.core.zero_pb2 as zero_pb2

    service = zero_pb2.DESCRIPTOR.services_by_name.get("ZeroService")
    if service is None:
        raise RuntimeError("ZeroService not found in zero_pb2.DESCRIPTOR")
    return {method.name for method in service.methods}


class TestProtoPermissionCoverage:
    """Proto-driven: every RPC in zero.proto must be in RPC_PERMISSION_MAP."""

    def test_every_proto_method_in_map(self):
        proto_methods = _get_proto_rpc_names()
        missing = proto_methods - set(RPC_PERMISSION_MAP.keys())
        assert not missing, f"These ZeroService RPCs are missing from RPC_PERMISSION_MAP: {sorted(missing)}"

    def test_no_phantom_entries_in_map(self):
        proto_methods = _get_proto_rpc_names()
        phantom = set(RPC_PERMISSION_MAP.keys()) - proto_methods
        assert not phantom, f"These RPC_PERMISSION_MAP entries have no matching proto RPC: {sorted(phantom)}"

    def test_map_and_proto_in_sync(self):
        proto_methods = _get_proto_rpc_names()
        assert set(RPC_PERMISSION_MAP.keys()) == proto_methods


# ── Helpers ─────────────────────────────────────────────────────


class TestHelpers:
    def test_extract_rpc_name(self):
        assert _extract_rpc_name("/zero.ZeroService/Anonymize") == "Anonymize"

    def test_extract_rpc_name_simple(self):
        assert _extract_rpc_name("Anonymize") == "Anonymize"
