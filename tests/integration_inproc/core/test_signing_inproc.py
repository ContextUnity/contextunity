"""Core signing transport behavior against a real synchronous gRPC peer."""

from __future__ import annotations

from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

import grpc
import pytest
from contextunity.core import contextunit_pb2
from contextunity.core.config.models import SharedSecurityConfig
from contextunity.core.permissions import Permissions, service_session_permissions
from contextunity.core.sdk.contextunit import ContextUnit
from contextunity.core.sdk.payload import get_bool, get_json_dict, get_str, get_str_list
from contextunity.core.sdk.types import GrpcMetadata
from contextunity.core.signing import HmacBackend, SessionTokenBackend
from contextunity.core.signing.service_auth import configure_service_signing_backend
from contextunity.core.tokens import ContextToken
from contextunity.core.types import ContextUnitPayload

pytestmark = [pytest.mark.integration, pytest.mark.inproc]

_AUTH = "authorization"
_PREFIX = "Bearer "
_SESSION_BEARER = "shield-session-token"
_ISSUED_BEARER = "shield-request-token"
_ISSUED_KID = "sample_project:session-001"
_ISSUED_EXPIRES = 9999999999.0


def _auth_header(metadata: GrpcMetadata) -> str:
    assert len(metadata) == 1
    entry = metadata[0]
    key = entry[0]
    value = entry[1]
    assert key == _AUTH
    assert isinstance(value, str)
    return value


def _metadata_authorization(context: grpc.ServicerContext) -> str:
    for key, value in context.invocation_metadata():
        if key != _AUTH:
            continue
        if isinstance(value, bytes):
            return value.decode()
        return value
    return ""


class _IssueCapture:
    """Records public IssueSessionToken identity without subclassing the Shield stub."""

    authorization: str
    payload: ContextUnitPayload

    def __init__(self) -> None:
        self.authorization = ""
        self.payload = {}


@contextmanager
def _serve_issue_session(capture: _IssueCapture) -> Generator[str, None, None]:
    def _issue(
        request: contextunit_pb2.ContextUnit,
        context: grpc.ServicerContext,
    ) -> contextunit_pb2.ContextUnit:
        capture.authorization = _metadata_authorization(context)
        capture.payload = dict(ContextUnit.from_protobuf(request).payload)
        return ContextUnit(
            payload={
                "session_token": _ISSUED_BEARER,
                "kid": _ISSUED_KID,
                "expires_at": _ISSUED_EXPIRES,
            },
        ).to_protobuf(contextunit_pb2)

    handler = grpc.unary_unary_rpc_method_handler(
        _issue,
        request_deserializer=contextunit_pb2.ContextUnit.FromString,
        response_serializer=contextunit_pb2.ContextUnit.SerializeToString,
    )
    executor = ThreadPoolExecutor(max_workers=2)
    server = grpc.server(executor)
    server.add_generic_rpc_handlers(
        (grpc.method_handlers_generic_handler("contextunity.shield.ShieldService", {"IssueSessionToken": handler}),)
    )
    port = server.add_insecure_port("127.0.0.1:0")
    server.start()
    try:
        yield f"127.0.0.1:{port}"
    finally:
        server.stop(0)
        executor.shutdown(wait=False, cancel_futures=True)


def test_session_grpc_metadata_renews_via_public_issue_session_token() -> None:
    capture = _IssueCapture()
    hmac = HmacBackend("sample_project", "bootstrap-secret")
    token = ContextToken(
        token_id="sample_project-client-dev",
        user_id="dev",
        allowed_tenants=("sample_project",),
    )
    with _serve_issue_session(capture) as shield_url:
        backend = SessionTokenBackend(
            project_id="sample_project",
            session_token=_SESSION_BEARER,
            kid="sample_project:session-001",
            expires_at=0.0,
            shield_url=shield_url,
        )
        metadata = backend.create_grpc_metadata(token)
        requested = get_json_dict(capture.payload, "requested_token")
        renewal_header = capture.authorization
        refreshed = backend.get_auth_metadata()

    assert _auth_header(metadata) == _PREFIX + _ISSUED_BEARER
    assert _auth_header(refreshed) == _PREFIX + _ISSUED_BEARER
    assert renewal_header == _PREFIX + _SESSION_BEARER
    assert capture.authorization == _PREFIX + _SESSION_BEARER
    assert hmac.verify(renewal_header.removeprefix(_PREFIX)) is None
    assert get_str(requested, "user_id") == "dev"
    assert "sample_project" in get_str_list(requested, "allowed_tenants")


def test_service_auth_issues_worker_session_via_public_shield() -> None:
    capture = _IssueCapture()
    hmac = HmacBackend("sample_project", "bootstrap-secret")
    with _serve_issue_session(capture) as shield_url:
        backend = configure_service_signing_backend(
            SharedSecurityConfig(project_secret="bootstrap-secret"),
            project_id="sample_project",
            local_mode=False,
            shield_enabled=True,
            shield_url=shield_url,
            service_name="worker",
            allowed_tenants=("sample_project",),
            register_global=False,
        )

    assert isinstance(backend, SessionTokenBackend)
    proof = capture.authorization.removeprefix(_PREFIX)
    assert hmac.verify(proof) is not None
    required = get_json_dict(capture.payload, "required_services")
    assert get_bool(required, "worker") is True
    requested = get_json_dict(capture.payload, "requested_token")
    assert "sample_project" in get_str_list(requested, "allowed_tenants")
    permissions = get_str_list(requested, "permissions")
    worker_profile = service_session_permissions("worker")
    assert Permissions.BRAIN_EMBED in permissions
    assert Permissions.SHIELD_SESSION_TOKEN_ISSUE in permissions
    assert set(permissions) == set(worker_profile)
