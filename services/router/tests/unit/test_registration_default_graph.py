"""Tests for RegisterManifest default_graph validation."""

from __future__ import annotations

import pytest
from contextunity.core import ContextUnit, contextunit_pb2
from contextunity.core.sdk.payload import get_str
from contextunity.core.types import ContextUnitPayload, JsonDict
from unit.runtime_evidence_server_support import signed_registration_context

from contextunity.router.service.dispatcher_service import DispatcherService


async def _register(bundle: JsonDict, monkeypatch: pytest.MonkeyPatch) -> ContextUnitPayload:
    """Exercise default selection through the public registration RPC."""
    context = signed_registration_context(monkeypatch)
    response = await DispatcherService().RegisterManifest(
        ContextUnit(payload={"bundle": bundle}).to_protobuf(contextunit_pb2),
        context,
    )
    assert context.code_value is not None
    return ContextUnit.from_protobuf(response).payload


@pytest.mark.asyncio
async def test_multi_graph_requires_default_graph(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = await _register(
        {
            "project_id": "project-1",
            "allowed_tenants": ["project-1"],
            "graph": {
                "a": {"builtin": "dispatcher"},
                "b": {"builtin": "dispatcher"},
            },
        },
        monkeypatch,
    )

    assert get_str(payload, "error_type") == "ConfigurationError"


@pytest.mark.asyncio
async def test_default_graph_must_exist_in_map(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = await _register(
        {
            "project_id": "project-1",
            "allowed_tenants": ["project-1"],
            "default_graph": "missing",
            "graph": {"a": {"builtin": "dispatcher"}},
        },
        monkeypatch,
    )

    assert get_str(payload, "error_type") == "ConfigurationError"


pytestmark = pytest.mark.ordinary
