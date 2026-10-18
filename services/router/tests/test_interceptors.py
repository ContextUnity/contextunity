"""Tests for Router permission interceptor and RPC permission mapping.

Key tests:
- TestRPCPermissionMap: individual method assertions + proto-driven coverage
- TestProtoPermissionCoverage: reads methods directly from the generated pb2_grpc
  descriptor so the test automatically fails when a new RPC is added to the
  proto but not added to RPC_PERMISSION_MAP.
- TestRouterPermissionInterceptor: interceptor construction / mode smoke tests.
"""

from __future__ import annotations

import contextunity.core.router_pb2 as router_pb2
import pytest
from contextunity.core.permissions import Permissions

from contextunity.router.service.interceptors import RPC_PERMISSION_MAP


class TestRPCPermissionMap:
    """Verify all Router RPCs are mapped to correct permissions."""

    @pytest.mark.parametrize(
        ("rpc", "expected"),
        [
            ("ExecuteAgent", Permissions.ROUTER_EXECUTE),
            ("StreamAgent", Permissions.ROUTER_EXECUTE),
            ("ExecuteDispatcher", Permissions.ROUTER_EXECUTE),
            ("StreamDispatcher", Permissions.ROUTER_EXECUTE),
            ("ExecuteTool", Permissions.ROUTER_EXECUTE_TOOL),
            ("ToolExecutorStream", ""),
            ("GetFaultSpoolStatus", Permissions.ADMIN_READ),
            ("ListFaultSpoolRecords", Permissions.ADMIN_READ),
            ("ReplayFaultSpool", Permissions.ADMIN_WRITE),
            ("DiscardFaultSpoolRecord", Permissions.ADMIN_WRITE),
            ("PurgeFaultSpoolTerminalRecords", Permissions.ADMIN_WRITE),
            ("RunEngramConsolidation", "router:engram:consolidate"),
            ("GetEngramConsolidationStatus", "router:engram:read"),
            ("ExplainEngramConsolidation", "router:engram:read"),
        ],
    )
    def test_rpc_mapped_to_permission(self, rpc: str, expected: str) -> None:
        assert RPC_PERMISSION_MAP[rpc] == expected

    def test_all_rpcs_covered(self) -> None:
        """Every Router RPC must be in the map."""
        expected_rpcs = {
            "ExecuteAgent",
            "StreamAgent",
            "ExecuteDispatcher",
            "StreamDispatcher",
            "ExecuteTool",
            "ExecuteNode",
            "IntrospectRegistrations",
            "RegisterManifest",
            "ToolExecutorStream",
            "GetFaultSpoolStatus",
            "ListFaultSpoolRecords",
            "ReplayFaultSpool",
            "DiscardFaultSpoolRecord",
            "PurgeFaultSpoolTerminalRecords",
            "RunEngramConsolidation",
            "GetEngramConsolidationStatus",
            "ExplainEngramConsolidation",
        }
        assert set(RPC_PERMISSION_MAP.keys()) == expected_rpcs

    def test_execution_rpcs_require_invoke_or_execute(self) -> None:
        """Execution RPCs should require invoke or execute permissions."""
        exec_rpcs = ["ExecuteAgent", "StreamAgent", "ExecuteDispatcher", "StreamDispatcher"]
        for rpc in exec_rpcs:
            perm = RPC_PERMISSION_MAP[rpc]
            assert ":invoke" in perm or ":execute" in perm, (
                f"{rpc} should require invoke/execute, got {perm}"
            )

    def test_registration_rpcs_are_identity_only(self) -> None:
        """Registration RPCs should be identity-only (handler-managed auth)."""
        reg_rpcs = ["RegisterManifest", "ToolExecutorStream"]
        for rpc in reg_rpcs:
            perm = RPC_PERMISSION_MAP[rpc]
            assert perm == "", f"{rpc} should be identity-only (''), got {perm!r}"


def _get_proto_rpc_names() -> set[str]:
    """Extract all RPC method names directly from the RouterService descriptor."""
    service = router_pb2.DESCRIPTOR.services_by_name.get("RouterService")
    if service is None:
        raise RuntimeError(
            "RouterService not found in router_pb2.DESCRIPTOR — "
            "did you forget to run compile_protos.sh?"
        )
    return {method.name for method in service.methods}


class TestProtoPermissionCoverage:
    """Proto-driven permission-map coverage."""

    def test_map_and_proto_are_in_sync(self) -> None:
        assert set(RPC_PERMISSION_MAP.keys()) == _get_proto_rpc_names()


pytestmark = pytest.mark.ordinary
