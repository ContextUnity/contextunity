"""Production interceptor maps and service Brain tokens (not the generic core interceptor)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterator
from typing import NamedTuple

import grpc
import pytest
from contextunity.brain.service.interceptors import BrainPermissionInterceptor
from contextunity.core import ContextToken
from contextunity.core.config import get_core_config, reset_core_config
from contextunity.core.sdk.identity import reset_project_identity, set_project_identity
from contextunity.core.security import ServicePermissionInterceptor
from contextunity.core.signing import HmacBackend, reset_signing_backend, set_signing_backend
from contextunity.core.token_utils import serialize_token
from contextunity.router.service.interceptors import RouterPermissionInterceptor
from contextunity.worker.interceptors import WorkerPermissionInterceptor

pytestmark = pytest.mark.contract

_PROJECT_ID = "test-project"
_PLATFORM_SECRET = "test-secret-1234"
_hmac = HmacBackend(_PROJECT_ID, _PLATFORM_SECRET)


class _CallDetailsBase(NamedTuple):
    method: str
    invocation_metadata: tuple[tuple[str, str | bytes], ...]


class _CallDetails(_CallDetailsBase, grpc.HandlerCallDetails):
    pass


class _AbortContext:
    def __init__(self) -> None:
        self.code: object | None = None
        self.details: str | None = None

    def set_trailing_metadata(self, metadata: tuple[tuple[str, str], ...]) -> None:
        del metadata

    async def abort(self, code: object, details: str) -> None:
        self.code = code
        self.details = details

    def set_code(self, code: object) -> None:
        self.code = code

    def set_details(self, details: str) -> None:
        self.details = details

    def invocation_metadata(self) -> list[tuple[str, str | bytes]]:
        return []


async def _ok(_request: object, _context: object) -> bytes:
    return b"ok"


_PASSTHROUGH: grpc.RpcMethodHandler[object, object] = grpc.unary_unary_rpc_method_handler(_ok)


async def _continuation(_details: object) -> grpc.RpcMethodHandler[object, object]:
    return _PASSTHROUGH


@pytest.fixture(autouse=True)
def _auth_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    reset_core_config()
    monkeypatch.setenv("CU_PLATFORM_SECRET", _PLATFORM_SECRET)
    monkeypatch.setenv("CU_PROJECT_SECRET", "")
    monkeypatch.setenv("CU_SHIELD_GRPC_URL", "")
    config = get_core_config()
    monkeypatch.setattr(config.security, "platform_secret", _PLATFORM_SECRET)
    monkeypatch.setattr(config.security, "project_secret", "")
    monkeypatch.setattr(config, "shield_url", "")
    set_project_identity(project_id=_PROJECT_ID, allowed_tenants=(_PROJECT_ID,))
    set_signing_backend(_hmac)
    try:
        yield
    finally:
        reset_signing_backend()
        reset_project_identity()
        reset_core_config()


_AUTH_ENV_FIXTURE = _auth_env


def _details(rpc_name: str, token: ContextToken) -> grpc.HandlerCallDetails:
    token_str = serialize_token(token, backend=_hmac)
    return _CallDetails(
        f"/test.Service/{rpc_name}",
        (("authorization", f"Bearer {token_str}"),),
    )


async def _intercept(
    interceptor: ServicePermissionInterceptor,
    details: grpc.HandlerCallDetails,
) -> object:
    return await interceptor.intercept_service(_continuation, details)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("factory", "rpc_name", "permissions", "allowed"),
    [
        (BrainPermissionInterceptor, "LogTrace", ("trace:write",), True),
        (RouterPermissionInterceptor, "RegisterManifest", (), True),
        (WorkerPermissionInterceptor, "GetTaskStatus", ("worker:read",), True),
        (WorkerPermissionInterceptor, "StartWorkflow", ("worker:execute",), True),
    ],
    ids=[
        "brain-log-trace-write",
        "router-register-skip",
        "worker-status-read",
        "worker-start-execute",
    ],
)
async def test_production_interceptor_maps_allow_or_deny(
    factory: Callable[[], ServicePermissionInterceptor],
    rpc_name: str,
    permissions: tuple[str, ...],
    allowed: bool,
) -> None:
    interceptor = factory()
    if rpc_name == "RegisterManifest":
        # RouterPermissionInterceptor skips methods ending /RegisterManifest
        # before token/expiry/permission checks.
        handler = await _intercept(
            interceptor,
            _CallDetails("/test.Service/RegisterManifest", ()),
        )
        assert handler is _PASSTHROUGH
        return
    token = ContextToken(token_id="mesh", permissions=permissions)
    handler = await _intercept(interceptor, _details(rpc_name, token))
    if allowed:
        assert handler is _PASSTHROUGH
        return
    assert handler is not _PASSTHROUGH
    unary_obj: object = getattr(handler, "unary_unary", None)
    assert callable(unary_obj)
    unary: Callable[..., object] = unary_obj
    ctx = _AbortContext()
    result = unary(None, ctx)
    if isinstance(result, Awaitable):
        await result
    assert ctx.code is grpc.StatusCode.PERMISSION_DENIED


@pytest.mark.parametrize(
    ("import_path", "caller", "required", "forbidden"),
    [
        (
            "contextunity.router.core.brain_token.get_brain_service_token",
            None,
            ("brain:read", "brain:write", "trace:write", "memory:read", "memory:write"),
            (),
        ),
        (
            "contextunity.core.tokens.get_brain_service_token",
            "worker",
            ("brain:read", "brain:write", "brain:embed", "trace:write"),
            (),
        ),
        (
            "contextunity.core.tokens.get_brain_service_token",
            "view",
            ("brain:read", "memory:read", "trace:read"),
            ("brain:write", "brain:embed"),
        ),
        (
            "contextunity.commerce.core.brain_token.get_brain_service_token",
            None,
            ("brain:read", "brain:write", "trace:write"),
            (),
        ),
    ],
    ids=["router", "worker", "view-read-only", "commerce"],
)
def test_service_brain_tokens_cover_required_permissions(
    import_path: str,
    caller: str | None,
    required: tuple[str, ...],
    forbidden: tuple[str, ...],
) -> None:
    module_name, attr = import_path.rsplit(".", 1)
    module = __import__(module_name, fromlist=[attr])
    factory = getattr(module, attr)
    if caller is not None:
        token = factory(caller, allowed_tenants=("sample",))
    elif module_name.endswith("router.core.brain_token"):
        token = factory(allowed_tenants=("default",))
    else:
        token = factory()
    missing = [perm for perm in required if perm not in token.permissions]
    assert missing == []
    leaked = [perm for perm in forbidden if perm in token.permissions]
    assert leaked == []
