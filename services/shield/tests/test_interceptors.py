from __future__ import annotations

import contextunity.core.shield_pb2 as shield_pb2
from contextunity.core.permissions import Permissions
from contextunity.shield.service.interceptors import RPC_PERMISSION_MAP, ShieldPermissionInterceptor


def _get_proto_rpc_names() -> set[str]:
    service = shield_pb2.DESCRIPTOR.services_by_name.get("ShieldService")
    if service is None:
        raise RuntimeError("ShieldService not found in shield_pb2.DESCRIPTOR")
    return {method.name for method in service.methods}


class TestShieldRpcPermissionMap:
    def test_proto_exposes_only_live_rpc_contracts(self):
        assert _get_proto_rpc_names() == {
            "Scan",
            "GetStats",
            "GetSecret",
            "PutSecret",
            "ListSecrets",
            "RotateSecret",
            "Encrypt",
            "Decrypt",
            "SyncProjectPolicy",
            "IssueSessionToken",
            "GetProjectPublicKey",
            "RotateProjectKey",
        }

    def test_pki_rpcs_mapped(self):
        assert RPC_PERMISSION_MAP["IssueSessionToken"] == Permissions.SHIELD_SESSION_TOKEN_ISSUE
        assert RPC_PERMISSION_MAP["GetProjectPublicKey"] == Permissions.SHIELD_PROJECT_KEY_READ
        assert RPC_PERMISSION_MAP["RotateProjectKey"] == Permissions.SHIELD_PROJECT_KEY_ROTATE

    def test_map_matches_proto(self):
        assert set(RPC_PERMISSION_MAP.keys()) == _get_proto_rpc_names()


class TestShieldPermissionInterceptor:
    def test_instantiates(self):
        interceptor = ShieldPermissionInterceptor()
        assert interceptor._service_name == "Shield"
        assert interceptor._rpc_map == RPC_PERMISSION_MAP
        assert interceptor._allow_local_platform_hmac is False
