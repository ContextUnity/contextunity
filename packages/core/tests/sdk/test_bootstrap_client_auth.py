"""Bootstrap client auth metadata — SessionTokenBackend attenuation."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

import pytest
from contextunity.core import ContextUnit, contextunit_pb2
from contextunity.core.sdk.bootstrap import client
from contextunity.core.tokens import ContextToken
from contextunity.core.types import is_json_dict

pytestmark = pytest.mark.unit


class _Channel:
    def __init__(self) -> None:
        self.closed = False

    def close(self) -> None:
        self.closed = True


class _RecordingBackend:
    def __init__(self) -> None:
        self.tokens: list[ContextToken] = []

    def create_grpc_metadata(self, token: ContextToken | str) -> tuple[tuple[str, str], ...]:
        if isinstance(token, str):
            raise TypeError("expected ContextToken")
        self.tokens.append(token)
        return (("authorization", "Bearer token"),)


@dataclass
class _PutSecretStub:
    channel: object
    captured: list[dict[str, object]] = field(default_factory=list)
    metadata_seen: list[object] = field(default_factory=list)

    def PutSecret(self, request: object, *, metadata: object, timeout: object) -> object:
        _ = timeout
        self.metadata_seen.append(metadata)
        if not isinstance(request, contextunit_pb2.ContextUnit):
            raise TypeError("PutSecret requires a ContextUnit protobuf")
        unit = ContextUnit.from_protobuf(request)
        self.captured.append(dict(unit.payload))
        return object()


WriteKind = Literal["secrets", "prompts", "graph_prompts"]


@pytest.mark.parametrize(
    ("kind", "payload", "tenants"),
    (
        ("secrets", {"planner/model_secret_ref": "api-key"}, ("tenant-a", "tenant-b")),
        ("prompts", {"planner": "Canonical prompt"}, ("tenant-a", "tenant-b")),
        ("graph_prompts", {"main/planner": "Graph-scoped prompt"}, ("tenant-a",)),
    ),
    ids=("secrets", "prompts", "graph_prompts"),
)
def test_bootstrap_writes_each_allowed_tenant_to_shield(
    monkeypatch: pytest.MonkeyPatch,
    kind: WriteKind,
    payload: dict[str, str],
    tenants: tuple[str, ...],
) -> None:
    backend = _RecordingBackend()
    captured: list[dict[str, object]] = []
    channel = _Channel()

    def _stub_factory(bound_channel: object) -> _PutSecretStub:
        return _PutSecretStub(bound_channel, captured=captured)

    def _open_channel(_url: str) -> _Channel:
        return channel

    monkeypatch.setattr("contextunity.core.grpc_utils.create_channel_sync", _open_channel)
    monkeypatch.setattr("contextunity.core.shield_pb2_grpc.ShieldServiceStub", _stub_factory)
    monkeypatch.setattr("contextunity.core.signing.get_signing_backend", lambda: backend)

    if kind == "secrets":
        synced = client.put_secrets_to_shield(
            "sample_project",
            payload,
            "shield:50054",
            None,
            allowed_tenants=tenants,
        )
        assert synced == [
            "tenant-a:planner/model_secret_ref",
            "tenant-b:planner/model_secret_ref",
        ]
        assert [item["path"] for item in captured] == [
            "tenant-a/api_keys/planner/model_secret_ref",
            "tenant-b/api_keys/planner/model_secret_ref",
        ]
        assert [item["tenant_id"] for item in captured] == ["tenant-a", "tenant-b"]
        assert backend.tokens[0].permissions == ("shield:secrets:write",)
        assert backend.tokens[0].allowed_tenants == ("tenant-a", "tenant-b")
    elif kind == "prompts":
        synced = client.put_prompts_to_shield(
            "sample_project",
            payload,
            "shield:50054",
            None,
            allowed_tenants=tenants,
        )
        assert synced == ["tenant-a:planner", "tenant-b:planner"]
        assert [item["path"] for item in captured] == [
            "sample_project/prompts/planner",
            "sample_project/prompts/planner",
        ]
        assert [item["tenant_id"] for item in captured] == ["tenant-a", "tenant-b"]
        assert all(item["value"] == "Canonical prompt" for item in captured)
        assert backend.tokens[0].permissions == ("shield:secrets:write",)
        assert backend.tokens[0].allowed_tenants == ("tenant-a", "tenant-b")
    else:
        synced = client.put_prompts_to_shield(
            "sample_project",
            payload,
            "shield:50054",
            None,
            allowed_tenants=tenants,
        )
        assert synced == ["tenant-a:main/planner"]
        assert captured[0]["path"] == "sample_project/prompts/main/planner"
        tags = captured[0]["tags"]
        assert is_json_dict(tags)
        assert tags["graph_key"] == "main"
        assert tags["node"] == "planner"

    assert channel.closed is True
