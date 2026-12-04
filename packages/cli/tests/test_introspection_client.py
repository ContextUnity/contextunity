"""Tests for CLI introspection wire parsing."""

from __future__ import annotations

import pytest
from contextunity.cli.introspection_client import (
    extract_introspection_projects,
    parse_introspection_project,
)


def test_parse_introspection_project_round_trip() -> None:
    wire: dict[str, object] = {
        "project_id": "demo",
        "tools": [{"name": "search", "type": "platform"}],
        "graphs": {
            "main": {
                "name": "main",
                "default": True,
                "source": "inline",
                "nodes": [{"name": "n1", "type": "llm", "model": "gpt-test"}],
                "edges": [{"from": "n1", "to": "n2"}],
            }
        },
        "services": {"brain": {"enabled": True}},
        "policy": {
            "default_llm": "gpt-test",
            "fallback_llms": ["gpt-backup"],
        },
    }
    parsed = parse_introspection_project(wire)
    assert parsed.get("project_id") == "demo"
    tools = parsed.get("tools")
    graphs = parsed.get("graphs")
    policy = parsed.get("policy")
    services = parsed.get("services")
    assert tools is not None
    assert graphs is not None
    assert policy is not None
    assert services is not None
    assert tools[0].get("name") == "search"
    main = graphs.get("main")
    assert main is not None
    nodes = main.get("nodes")
    edges = main.get("edges")
    assert nodes is not None
    assert edges is not None
    assert nodes[0].get("model") == "gpt-test"
    assert edges[0].get("from_") == "n1"
    assert policy.get("default_llm") == "gpt-test"
    brain = services.get("brain")
    assert brain is not None
    assert brain.get("enabled") is True


def test_extract_introspection_projects_skips_invalid_rows() -> None:
    payload: dict[str, object] = {
        "projects": [
            {"project_id": "ok", "tools": []},
            {"no_id": True},
            "not-a-dict",
        ]
    }
    out = extract_introspection_projects(payload)
    assert len(out) == 1
    assert out[0].get("project_id") == "ok"


def test_fetch_introspection_registrations_uses_core_channel_builder(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace

    import contextunity.core.grpc_utils as grpc_utils
    import contextunity.core.signing as signing
    import contextunity.core.token_utils as token_utils
    from contextunity.cli.introspection_client import fetch_introspection_registrations
    from contextunity.core import router_pb2_grpc
    from contextunity.core.contextunit_pb2 import ContextUnit
    from google.protobuf import struct_pb2

    calls: list[str] = []
    closed = False

    class FakeChannel:
        def close(self) -> None:
            nonlocal closed
            closed = True

    class FakeStub:
        def __init__(self, channel: object) -> None:
            self.channel = channel

        def IntrospectRegistrations(
            self,
            _unit: ContextUnit,
            *,
            metadata: object,
            timeout: float,
        ) -> ContextUnit:
            del metadata, timeout
            payload = struct_pb2.Struct()
            payload.update({"projects": [{"project_id": "demo", "tools": []}]})
            return ContextUnit(payload=payload)

    def fake_channel(target: str) -> FakeChannel:
        calls.append(target)
        return FakeChannel()

    def fake_signing_backend(**_kwargs: object) -> SimpleNamespace:
        return SimpleNamespace()

    def fake_metadata(*_args: object, **_kwargs: object) -> tuple[tuple[str, str], ...]:
        return ()

    monkeypatch.setattr(grpc_utils, "create_channel_sync", fake_channel)
    monkeypatch.setattr(router_pb2_grpc, "RouterServiceStub", FakeStub)
    monkeypatch.setattr(signing, "get_signing_backend", fake_signing_backend)
    monkeypatch.setattr(token_utils, "create_grpc_metadata_with_token", fake_metadata)

    rows = fetch_introspection_registrations(router_url="localhost:50051", token="tok")

    assert calls == ["localhost:50051"]
    assert closed is True
    assert [row.get("project_id") for row in rows] == ["demo"]


def test_fetch_introspection_forwards_the_stored_bearer_and_never_signs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The client holds no signing path: the bearer is sent verbatim and no backend is installed."""
    import contextunity.core.grpc_utils as grpc_utils
    from contextunity.cli.introspection_client import fetch_introspection_registrations
    from contextunity.core import router_pb2_grpc
    from contextunity.core.contextunit_pb2 import ContextUnit
    from contextunity.core.exceptions import ConfigurationError
    from contextunity.core.signing import get_signing_backend, reset_signing_backend

    sent: list[object] = []

    class _Channel:
        def close(self) -> None:
            return None

    class _Stub:
        def __init__(self, channel: object) -> None:
            del channel

        def IntrospectRegistrations(self, _unit: ContextUnit, *, metadata: object, timeout: float) -> ContextUnit:
            del timeout
            sent.append(metadata)
            return ContextUnit()

    def open_channel(target: str) -> _Channel:
        del target
        return _Channel()

    monkeypatch.setenv("CU_PLATFORM_SECRET", "introspection-secret")
    monkeypatch.setattr(grpc_utils, "create_channel_sync", open_channel)
    monkeypatch.setattr(router_pb2_grpc, "RouterServiceStub", _Stub)
    reset_signing_backend()

    rows = fetch_introspection_registrations(router_url="localhost:50050", token="platform.bearer.sig")

    assert rows == []
    assert sent == [(("authorization", "Bearer platform.bearer.sig"),)]
    with pytest.raises(ConfigurationError, match="No signing backend configured"):
        _ = get_signing_backend()
