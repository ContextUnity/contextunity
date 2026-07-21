"""Contract tests for Forge's authorized Router prompt-owner client."""

from __future__ import annotations

from contextunity.core import contextunit_pb2
from contextunity.core.sdk.contextunit import ContextUnit
from contextunity.core.sdk.types import GrpcMetadata
from contextunity.core.types import ContextUnitPayload
from pytest import MonkeyPatch

from contextunity.forge.data import prompt_owner_client


class _Channel:
    async def close(self) -> None:
        return None


class _Stub:
    def __init__(self, response_payload: ContextUnitPayload) -> None:
        self.response_payload = response_payload
        self.request_payload: ContextUnitPayload = {}
        self.metadata: GrpcMetadata = ()

    async def IntrospectRegistrations(
        self,
        request: contextunit_pb2.ContextUnit,
        *,
        metadata: GrpcMetadata,
    ) -> contextunit_pb2.ContextUnit:
        self.request_payload = ContextUnit.from_protobuf(request).payload
        self.metadata = metadata
        return ContextUnit(payload=self.response_payload).to_protobuf(contextunit_pb2)


def _client(
    monkeypatch: MonkeyPatch,
    response_payload: ContextUnitPayload,
) -> tuple[prompt_owner_client.RouterPromptOwnerClient, _Stub]:
    stub = _Stub(response_payload)
    monkeypatch.setattr(prompt_owner_client, "create_channel", lambda *_args, **_kwargs: _Channel())
    monkeypatch.setattr(prompt_owner_client, "RouterServiceStub", lambda _channel: stub)
    monkeypatch.setattr(
        prompt_owner_client,
        "resolve_operator_bearer_string",
        lambda: "active-operator-bearer",
    )
    return prompt_owner_client.RouterPromptOwnerClient("router:50050"), stub


async def test_lookup_forwards_exact_scope_and_active_operator_bearer(
    monkeypatch: MonkeyPatch,
) -> None:
    client, stub = _client(
        monkeypatch,
        {
            "prompt_lookup": {
                "status": "resolved",
                "prompt_ref": "prompts/planner.yaml",
                "prompt_version": "sha256:abc",
                "content": "full registered prompt",
            }
        },
    )

    result = await client.lookup_system_prompt(
        tenant_id="tenant-a",
        project_id="project-1",
        prompt_ref="prompts/planner.yaml",
        prompt_version="sha256:abc",
    )

    assert result.status == "resolved"
    assert result.content == "full registered prompt"
    assert stub.request_payload == {
        "tenant_id": "tenant-a",
        "project_id": "project-1",
        "prompt_ref": "prompts/planner.yaml",
        "prompt_version": "sha256:abc",
    }
    assert stub.metadata == (("authorization", "Bearer active-operator-bearer"),)


async def test_lookup_rejects_resolved_response_for_a_different_version(
    monkeypatch: MonkeyPatch,
) -> None:
    client, _stub = _client(
        monkeypatch,
        {
            "prompt_lookup": {
                "status": "resolved",
                "prompt_ref": "prompts/planner.yaml",
                "prompt_version": "sha256:stale",
                "content": "wrong version content",
            }
        },
    )

    result = await client.lookup_system_prompt(
        tenant_id="tenant-a",
        project_id="project-1",
        prompt_ref="prompts/planner.yaml",
        prompt_version="sha256:abc",
    )

    assert result.status == "version_mismatch"
    assert result.content == ""


async def test_lookup_without_active_bearer_fails_closed(monkeypatch: MonkeyPatch) -> None:
    client, stub = _client(monkeypatch, {})
    monkeypatch.setattr(prompt_owner_client, "resolve_operator_bearer_string", lambda: "")

    result = await client.lookup_system_prompt(
        tenant_id="tenant-a",
        project_id="project-1",
        prompt_ref="prompts/planner.yaml",
        prompt_version="sha256:abc",
    )

    assert result.status == "unauthorized"
    assert stub.request_payload == {}
