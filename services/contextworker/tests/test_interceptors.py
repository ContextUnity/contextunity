"""Tests for Worker permission interceptor."""

from __future__ import annotations

from contextworker.interceptors import (
    RPC_PERMISSION_MAP,
    WorkerPermissionInterceptor,
)

# ── RPC_PERMISSION_MAP completeness ──


class TestRpcPermissionMap:
    def test_workflow_rpcs_mapped(self):
        assert "StartWorkflow" in RPC_PERMISSION_MAP
        assert "GetTaskStatus" in RPC_PERMISSION_MAP
        assert "ExecuteCode" in RPC_PERMISSION_MAP

    def test_execute_ops_require_execute_permission(self):
        execute_rpcs = ["StartWorkflow", "ExecuteCode"]
        for rpc in execute_rpcs:
            perm = RPC_PERMISSION_MAP[rpc]
            assert "worker:execute" in perm, f"{rpc} should require worker:execute, got {perm}"

    def test_read_ops_require_read_permission(self):
        assert "worker:read" in RPC_PERMISSION_MAP["GetTaskStatus"]

    def test_all_permissions_are_namespaced(self):
        for rpc, perm in RPC_PERMISSION_MAP.items():
            assert ":" in perm, f"{rpc} permission '{perm}' must be namespaced (e.g. worker:read)"


# ── WorkerPermissionInterceptor constructor ──


class TestWorkerPermissionInterceptor:
    def test_instantiates(self):
        interceptor = WorkerPermissionInterceptor()
        assert interceptor._service_name == "Worker"
        assert interceptor._rpc_map == RPC_PERMISSION_MAP
