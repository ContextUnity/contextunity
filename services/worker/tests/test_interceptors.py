"""Worker RPC permission map closed against WorkerService proto."""

from __future__ import annotations

import contextunity.core.worker_pb2 as worker_pb2
from contextunity.core.permissions import Permissions
from contextunity.worker.interceptors import RPC_PERMISSION_MAP

_EXECUTE = frozenset({"StartWorkflow", "ExecuteCode", "RegisterSchedules"})
_READ = frozenset({"GetWorkflowCapability", "GetTaskStatus"})
_ARCHIVE = frozenset(
    {
        "ArchiveExecutionTraceArtifact",
        "RestoreExecutionTraceArtifact",
        "PurgeExecutionTraceArtifactArchive",
    }
)


def _proto_rpc_names() -> set[str]:
    service = worker_pb2.DESCRIPTOR.services_by_name.get("WorkerService")
    if service is None:
        raise RuntimeError("WorkerService not found in worker_pb2.DESCRIPTOR")
    return {method.name for method in service.methods}


def test_map_and_proto_in_sync() -> None:
    proto_methods = _proto_rpc_names()
    assert set(RPC_PERMISSION_MAP) == proto_methods
    assert proto_methods == _EXECUTE | _READ | _ARCHIVE
    for rpc, perm in RPC_PERMISSION_MAP.items():
        assert ":" in perm
        if rpc in _EXECUTE:
            assert perm == Permissions.WORKER_EXECUTE
        elif rpc in _READ:
            assert perm == Permissions.WORKER_READ
        else:
            assert perm == Permissions.WORKER_TRACE_ARTIFACT_ARCHIVE
