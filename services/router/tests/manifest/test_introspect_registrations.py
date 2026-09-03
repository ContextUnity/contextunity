"""Public RegisterManifest → IntrospectRegistrations composition contracts."""

from __future__ import annotations

import json
from collections.abc import AsyncGenerator, Iterator
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING

import grpc
import pytest

if TYPE_CHECKING:
    from contextunity.core import ContextToken
    from contextunity.core.sdk.types import GrpcMetadata
    from contextunity.core.signing import VerifierBackend
    from contextunity.core.types import ContextUnitPayload

_PROJECT_ID = "test-project"
_SECOND_PROJECT_ID = "hidden-project"
_TENANT_ID = "clinical-tenant-a"
_GRAPH_KEY = "analytics"
_PROMPT_CONTENT = "Registered system prompt"
_FORBIDDEN_DISCOVERY_FIELDS = frozenset(
    {"allowed_tenants", "owner_tenant", "tenant_id", "project_secret", "api_keys", "secrets"}
)


def _registered_shield_prompt(path: str, *, tenant_id: str) -> str:
    _ = path, tenant_id
    return _PROMPT_CONTENT


def _changed_shield_prompt(path: str, *, tenant_id: str) -> str:
    _ = path, tenant_id
    return "changed"


def _unavailable_shield_prompt(path: str, *, tenant_id: str) -> None:
    _ = path, tenant_id


async def _shield_registration_verifier(
    *, token_str: str, project_id: str, shield_enabled: bool
) -> VerifierBackend:
    """Represent Shield's unavailable verifier port with the local test signer."""
    _ = token_str, shield_enabled
    from contextunity.core.signing import HmacBackend

    return HmacBackend(project_id, "test-secret-1234")


def _registration_bundle(
    project_id: str = _PROJECT_ID, *, prompt_version: str | None = None
) -> ContextUnitPayload:
    planner: dict[str, object] = {
        "name": "planner",
        "type": "llm",
        "model": "openai/gpt-5-mini",
        "pii_masking": True,
    }
    services: dict[str, object] = {"router": {"enabled": True}, "brain": {"enabled": True}}
    if prompt_version is not None:
        planner["prompt_ref"] = "src/prompts.py::SYSTEM"
        planner["prompt_version"] = prompt_version
        services["shield"] = {"enabled": True}
    return {
        "project_id": project_id,
        "allowed_tenants": [_TENANT_ID],
        "default_graph": _GRAPH_KEY,
        "graph": {
            _GRAPH_KEY: {
                "nodes": [
                    planner,
                    {
                        "name": "executor",
                        "type": "tool",
                        "tool_binding": "federated:execute_test_sql",
                    },
                ],
                "edges": [
                    {"from_node": "__start__", "to_node": "planner"},
                    {"from_node": "planner", "to_node": "executor"},
                ],
                "config": {
                    "planner_prompt": _PROMPT_CONTENT if prompt_version is not None else "",
                    "federated_tools": [
                        {
                            "name": "execute_test_sql",
                            "type": "bidi",
                            "description": "Execute SQL",
                            "config": {"graph_key": _GRAPH_KEY},
                        }
                    ],
                },
            }
        },
        "policy": {
            "models": {"llm": {"default": "openai/gpt-5-mini", "fallback": ["inception/mercury-2"]}}
        },
        "services": services,
    }


def _token(*, project_id: str, permissions: tuple[str, ...]) -> ContextToken:
    from contextunity.core import TokenBuilder
    from contextunity.core.tokens import ProjectBound

    return TokenBuilder().mint_root(
        user_ctx={},
        permissions=permissions,
        project_binding=ProjectBound(project_id),
        allowed_tenants=(_TENANT_ID,),
        ttl_s=3600.0,
    )


@pytest.fixture
def router_auth_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Configure production HMAC authentication for the in-process interceptor."""
    from contextunity.core.authz.context import reset_auth_context
    from contextunity.core.config import get_core_config, reset_core_config
    from contextunity.core.config.models import SharedSecurityConfig
    from contextunity.core.sdk.identity import reset_project_identity, set_project_identity
    from contextunity.core.signing import reset_signing_backend, set_signing_backend

    from contextunity.router.core.config import get_core_config as get_router_config
    from contextunity.router.core.config import reset_core_config as reset_router_config

    reset_auth_context()
    reset_core_config()
    reset_router_config()
    monkeypatch.setenv("CU_PLATFORM_SECRET", "test-secret-1234")
    core_config = get_core_config()
    monkeypatch.setattr(core_config, "local_mode", True)
    monkeypatch.setattr(
        core_config, "security", SharedSecurityConfig(platform_secret="test-secret-1234")
    )
    router_config = get_router_config()
    monkeypatch.setattr(router_config, "local_mode", True)
    monkeypatch.setattr(
        router_config, "security", SharedSecurityConfig(platform_secret="test-secret-1234")
    )
    set_project_identity(project_id=_PROJECT_ID, allowed_tenants=(_TENANT_ID,))
    from contextunity.core.signing import HmacBackend

    set_signing_backend(HmacBackend(_PROJECT_ID, "test-secret-1234"))
    try:
        yield
    finally:
        reset_auth_context()
        reset_signing_backend()
        reset_project_identity()
        reset_core_config()
        reset_router_config()


@asynccontextmanager
async def _router_addr() -> AsyncGenerator[str]:
    from contextunity.core import router_pb2_grpc

    from contextunity.router.core.config import get_core_config
    from contextunity.router.service.dispatcher_service import DispatcherService
    from contextunity.router.service.interceptors import RouterPermissionInterceptor

    config = get_core_config()
    server = grpc.aio.server(
        interceptors=[RouterPermissionInterceptor(shield_url="", config=config)]
    )
    router_pb2_grpc.add_RouterServiceServicer_to_server(DispatcherService(), server)
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    try:
        yield f"127.0.0.1:{port}"
    finally:
        await server.stop(5.0)


def _metadata(token: ContextToken, *, project_id: str) -> GrpcMetadata:
    from contextunity.core import create_grpc_metadata_with_token
    from contextunity.core.signing import HmacBackend

    return create_grpc_metadata_with_token(
        token, backend=HmacBackend(project_id, "test-secret-1234")
    )


async def _register(
    channel: grpc.aio.Channel, bundle: ContextUnitPayload, token: ContextToken, *, project_id: str
) -> ContextUnitPayload:
    from contextunity.core import ContextUnit, contextunit_pb2

    register = channel.unary_unary(
        "/contextunity.router.RouterService/RegisterManifest",
        request_serializer=contextunit_pb2.ContextUnit.SerializeToString,
        response_deserializer=contextunit_pb2.ContextUnit.FromString,
    )
    response = await register(
        ContextUnit(payload={"bundle": bundle}).to_protobuf(contextunit_pb2),
        metadata=_metadata(token, project_id=project_id),
    )
    return ContextUnit.from_protobuf(response).payload


async def _introspect(
    channel: grpc.aio.Channel, payload: ContextUnitPayload, token: ContextToken
) -> ContextUnitPayload:
    from contextunity.core import ContextUnit, contextunit_pb2

    introspect = channel.unary_unary(
        "/contextunity.router.RouterService/IntrospectRegistrations",
        request_serializer=contextunit_pb2.ContextUnit.SerializeToString,
        response_deserializer=contextunit_pb2.ContextUnit.FromString,
    )
    response = await introspect(
        ContextUnit(payload=payload).to_protobuf(contextunit_pb2),
        metadata=_metadata(token, project_id=_PROJECT_ID),
    )
    return ContextUnit.from_protobuf(response).payload


@pytest.mark.asyncio
async def test_introspection_projects_preserve_registered_projections(
    router_auth_env: None,
) -> None:
    from contextunity.core.permissions import Permissions
    from contextunity.core.sdk.payload import get_json_dict, get_json_dict_list, get_str

    registration_token = _token(
        project_id=_PROJECT_ID,
        permissions=(Permissions.register(_PROJECT_ID),),
    )
    introspection_token = _token(
        project_id=_PROJECT_ID,
        permissions=(Permissions.ROUTER_INTROSPECT, Permissions.introspect(_PROJECT_ID)),
    )
    async with _router_addr() as address:
        async with grpc.aio.insecure_channel(address) as channel:
            assert (
                get_str(
                    await _register(
                        channel, _registration_bundle(), registration_token, project_id=_PROJECT_ID
                    ),
                    "status",
                )
                == "ok"
            )
            projects = get_json_dict_list(
                await _introspect(channel, {}, introspection_token), "projects"
            )

    assert len(projects) == 1
    project = projects[0]
    assert get_str(project, "project_id") == _PROJECT_ID
    assert get_json_dict_list(project, "tools") == [
        {
            "name": "execute_test_sql",
            "type": "bidi",
        }
    ]
    graph = get_json_dict(get_json_dict(project, "graphs"), _GRAPH_KEY)
    assert graph["default"] is True
    assert get_json_dict_list(graph, "nodes")[0] == {
        "name": "planner",
        "type": "llm",
        "model": "openai/gpt-5-mini",
        "pii_masking": True,
    }
    policy = get_json_dict(project, "policy")
    assert policy == {"default_llm": "openai/gpt-5-mini", "fallback_llms": ["inception/mercury-2"]}
    assert get_json_dict(project, "services") == {
        "router": {"enabled": True},
        "brain": {"enabled": True},
    }
    serialized_project = json.dumps(project, sort_keys=True)
    assert all(f'"{field}"' not in serialized_project for field in _FORBIDDEN_DISCOVERY_FIELDS)


@pytest.mark.asyncio
async def test_introspection_filters_to_requested_visible_project(
    router_auth_env: None,
) -> None:
    from contextunity.core.permissions import Permissions
    from contextunity.core.sdk.payload import get_json_dict_list, get_str

    visible_registration_token = _token(
        project_id=_PROJECT_ID,
        permissions=(Permissions.register(_PROJECT_ID),),
    )
    invisible_registration_token = _token(
        project_id=_SECOND_PROJECT_ID,
        permissions=(Permissions.register(_SECOND_PROJECT_ID),),
    )
    introspection_token = _token(
        project_id=_PROJECT_ID,
        permissions=(Permissions.ROUTER_INTROSPECT, Permissions.introspect(_PROJECT_ID)),
    )
    async with _router_addr() as address:
        async with grpc.aio.insecure_channel(address) as channel:
            await _register(
                channel,
                _registration_bundle(),
                visible_registration_token,
                project_id=_PROJECT_ID,
            )
            await _register(
                channel,
                _registration_bundle(_SECOND_PROJECT_ID),
                invisible_registration_token,
                project_id=_SECOND_PROJECT_ID,
            )
            projects = get_json_dict_list(
                await _introspect(channel, {}, introspection_token), "projects"
            )

    assert [get_str(project, "project_id") for project in projects] == [_PROJECT_ID]


@pytest.mark.asyncio
async def test_introspection_empty_and_foreign_project_denial(
    router_auth_env: None,
) -> None:
    from contextunity.core.permissions import Permissions
    from contextunity.core.sdk.payload import get_json_dict_list

    introspection_token = _token(
        project_id=_PROJECT_ID,
        permissions=(Permissions.ROUTER_INTROSPECT, Permissions.introspect(_PROJECT_ID)),
    )
    async with _router_addr() as address:
        async with grpc.aio.insecure_channel(address) as channel:
            assert (
                get_json_dict_list(await _introspect(channel, {}, introspection_token), "projects")
                == []
            )
            with pytest.raises(grpc.aio.AioRpcError) as denied:
                await _introspect(channel, {"project_id": _SECOND_PROJECT_ID}, introspection_token)

    assert denied.value.code() is grpc.StatusCode.UNKNOWN


@pytest.mark.asyncio
async def test_prompt_lookup_fails_closed_for_tenant_and_identity(
    monkeypatch: pytest.MonkeyPatch, router_auth_env: None
) -> None:
    from contextunity.core import compute_prompt_version
    from contextunity.core.permissions import Permissions
    from contextunity.core.sdk.payload import get_json_dict

    from contextunity.router.service import registration_auth, shield_client

    version = compute_prompt_version(_PROMPT_CONTENT)
    registration_token = _token(
        project_id=_PROJECT_ID,
        permissions=(Permissions.register(_PROJECT_ID),),
    )
    introspection_token = _token(
        project_id=_PROJECT_ID,
        permissions=(Permissions.ROUTER_INTROSPECT, Permissions.introspect(_PROJECT_ID)),
    )
    monkeypatch.setattr(shield_client, "shield_get_secret", _registered_shield_prompt)
    monkeypatch.setattr(
        registration_auth, "build_registration_verifier", _shield_registration_verifier
    )
    async with _router_addr() as address:
        async with grpc.aio.insecure_channel(address) as channel:
            await _register(
                channel,
                _registration_bundle(prompt_version=version),
                registration_token,
                project_id=_PROJECT_ID,
            )
            resolved = await _introspect(
                channel,
                {
                    "tenant_id": _TENANT_ID,
                    "project_id": _PROJECT_ID,
                    "prompt_ref": "src/prompts.py::SYSTEM",
                    "prompt_version": version,
                },
                introspection_token,
            )
            assert get_json_dict(resolved, "prompt_lookup")["content"] == _PROMPT_CONTENT
            with pytest.raises(grpc.aio.AioRpcError) as missing:
                await _introspect(
                    channel,
                    {"project_id": _PROJECT_ID, "prompt_ref": "src/prompts.py::SYSTEM"},
                    introspection_token,
                )
            with pytest.raises(grpc.aio.AioRpcError) as tenant:
                await _introspect(
                    channel,
                    {
                        "tenant_id": "outside-scope",
                        "project_id": _PROJECT_ID,
                        "prompt_ref": "src/prompts.py::SYSTEM",
                        "prompt_version": "deadbeef",
                    },
                    introspection_token,
                )
            with pytest.raises(grpc.aio.AioRpcError) as registered_mismatch:
                await _introspect(
                    channel,
                    {
                        "tenant_id": _TENANT_ID,
                        "project_id": _PROJECT_ID,
                        "prompt_ref": "src/prompts.py::SYSTEM",
                        "prompt_version": "deadbeef",
                    },
                    introspection_token,
                )
            monkeypatch.setattr(shield_client, "shield_get_secret", _changed_shield_prompt)
            with pytest.raises(grpc.aio.AioRpcError) as canonical_mismatch:
                await _introspect(
                    channel,
                    {
                        "tenant_id": _TENANT_ID,
                        "project_id": _PROJECT_ID,
                        "prompt_ref": "src/prompts.py::SYSTEM",
                        "prompt_version": version,
                    },
                    introspection_token,
                )
            monkeypatch.setattr(shield_client, "shield_get_secret", _unavailable_shield_prompt)
            unavailable = await _introspect(
                channel,
                {
                    "tenant_id": _TENANT_ID,
                    "project_id": _PROJECT_ID,
                    "prompt_ref": "src/prompts.py::SYSTEM",
                    "prompt_version": version,
                },
                introspection_token,
            )

    assert missing.value.code() is grpc.StatusCode.UNKNOWN
    assert tenant.value.code() is grpc.StatusCode.UNKNOWN
    assert registered_mismatch.value.code() is grpc.StatusCode.UNKNOWN
    assert canonical_mismatch.value.code() is grpc.StatusCode.UNKNOWN
    assert get_json_dict(unavailable, "prompt_lookup") == {
        "status": "unavailable",
        "prompt_ref": "src/prompts.py::SYSTEM",
        "prompt_version": version,
    }


pytestmark = pytest.mark.inproc
