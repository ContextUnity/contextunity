"""Tests for Router permission interceptor and RPC permission mapping."""

from __future__ import annotations

from contextcore.permissions import Permissions
from contextcore.security import EnforcementMode

from contextrouter.service.interceptors import (
    RPC_PERMISSION_MAP,
    RouterPermissionInterceptor,
)

# ── RPC Permission Map ──────────────────────────────────────────


class TestRPCPermissionMap:
    """Verify all Router RPCs are mapped to correct permissions."""

    def test_execute_agent_mapped(self):
        assert RPC_PERMISSION_MAP["ExecuteAgent"] == Permissions.ROUTER_INVOKE

    def test_stream_agent_mapped(self):
        assert RPC_PERMISSION_MAP["StreamAgent"] == Permissions.ROUTER_INVOKE

    def test_execute_dispatcher_mapped(self):
        assert RPC_PERMISSION_MAP["ExecuteDispatcher"] == Permissions.DISPATCHER_EXECUTE

    def test_stream_dispatcher_mapped(self):
        assert RPC_PERMISSION_MAP["StreamDispatcher"] == Permissions.DISPATCHER_EXECUTE

    def test_register_tools_mapped(self):
        assert RPC_PERMISSION_MAP["RegisterTools"] == Permissions.TOOLS_REGISTER

    def test_deregister_tools_mapped(self):
        assert RPC_PERMISSION_MAP["DeregisterTools"] == Permissions.TOOLS_REGISTER

    def test_tool_executor_stream_mapped(self):
        assert RPC_PERMISSION_MAP["ToolExecutorStream"] == Permissions.TOOLS_REGISTER

    def test_all_rpcs_covered(self):
        """Every Router RPC must be in the map."""
        expected_rpcs = {
            "ExecuteAgent",
            "StreamAgent",
            "ExecuteDispatcher",
            "StreamDispatcher",
            "RegisterTools",
            "DeregisterTools",
            "ToolExecutorStream",
        }
        assert set(RPC_PERMISSION_MAP.keys()) == expected_rpcs

    def test_execution_rpcs_require_invoke_or_execute(self):
        """Execution RPCs should require invoke or execute permissions."""
        exec_rpcs = ["ExecuteAgent", "StreamAgent", "ExecuteDispatcher", "StreamDispatcher"]
        for rpc in exec_rpcs:
            perm = RPC_PERMISSION_MAP[rpc]
            assert ":invoke" in perm or ":execute" in perm, (
                f"{rpc} should require invoke/execute, got {perm}"
            )

    def test_registration_rpcs_require_register(self):
        """Registration RPCs should require register permission."""
        reg_rpcs = ["RegisterTools", "DeregisterTools", "ToolExecutorStream"]
        for rpc in reg_rpcs:
            perm = RPC_PERMISSION_MAP[rpc]
            assert ":register" in perm, f"{rpc} should require register, got {perm}"


# ── Interceptor ─────────────────────────────────────────────────


class TestRouterPermissionInterceptor:
    """Test interceptor construction."""

    def test_warn_by_default(self):
        interceptor = RouterPermissionInterceptor()
        assert interceptor._mode == EnforcementMode.WARN

    def test_enforce_mode(self):
        interceptor = RouterPermissionInterceptor(enforcement=EnforcementMode.ENFORCE)
        assert interceptor._mode == EnforcementMode.ENFORCE

    def test_warn_mode(self):
        interceptor = RouterPermissionInterceptor(enforcement=EnforcementMode.WARN)
        assert interceptor._mode == EnforcementMode.WARN

    def test_service_name(self):
        interceptor = RouterPermissionInterceptor()
        assert interceptor._service_name == "Router"

    def test_rpc_map_set(self):
        interceptor = RouterPermissionInterceptor()
        assert interceptor._rpc_map == RPC_PERMISSION_MAP
