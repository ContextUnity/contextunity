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


@pytest.mark.asyncio
async def test_hash_matched_registration_revalidates_classify_pool_modality(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def hash_matches(_self: object, _project_id: str, _current_hash: str) -> bool:
        return True

    async def replay_default_graph(**_kwargs: object) -> str:
        return "project:project-1:main"

    monkeypatch.setattr(DispatcherService, "_check_manifest_hash", hash_matches)
    monkeypatch.setattr(
        "contextunity.router.service.mixins.registration.require_hash_matched_default_graph",
        replay_default_graph,
    )
    context = signed_registration_context(monkeypatch)
    response = await DispatcherService().RegisterManifest(
        ContextUnit(
            payload={
                "bundle": {
                    "project_id": "project-1",
                    "allowed_tenants": ["project-1"],
                    "default_graph": "main",
                    "tools": {
                        "classify": {
                            "tool": "platform:classify",
                            "pool": "text_generation",
                        }
                    },
                    "policy": {
                        "model_pools": {
                            "text_generation": {
                                "type": "llm",
                                "strategy": "fallback",
                                "models": [{"name": "openai/gpt-6-luna"}],
                            }
                        }
                    },
                    "graph": {"main": {"builtin": "dispatcher"}},
                }
            }
        ).to_protobuf(contextunit_pb2),
        context,
    )

    payload = ContextUnit.from_protobuf(response).payload
    assert get_str(payload, "error_type") == "ConfigurationError"


@pytest.mark.asyncio
async def test_hash_matched_registration_admits_compact_standalone_model_reference(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def hash_matches(_self: object, _project_id: str, _current_hash: str) -> bool:
        return True

    async def replay_default_graph(**_kwargs: object) -> str:
        return ""

    monkeypatch.setattr(DispatcherService, "_check_manifest_hash", hash_matches)
    monkeypatch.setattr(
        "contextunity.router.service.mixins.registration.require_hash_matched_default_graph",
        replay_default_graph,
    )
    context = signed_registration_context(monkeypatch)
    response = await DispatcherService().RegisterManifest(
        ContextUnit(
            payload={
                "bundle": {
                    "project_id": "project-1",
                    "allowed_tenants": ["project-1"],
                    "tools": {
                        "classify": {
                            "tool": "platform:classify",
                            "model": "subq/classifier:SUBQ_API_KEY",
                        }
                    },
                }
            }
        ).to_protobuf(contextunit_pb2),
        context,
    )

    payload = ContextUnit.from_protobuf(response).payload
    assert "error_type" not in payload
    assert get_str(payload, "status") == "ok"
    assert payload.get("hash_matched") is True


@pytest.mark.asyncio
@pytest.mark.parametrize("secret_ref", ["", "   "])
@pytest.mark.parametrize("binding_kind", ["pool", "model"])
async def test_registration_rejects_blank_candidate_secret_reference(
    monkeypatch: pytest.MonkeyPatch,
    secret_ref: str,
    binding_kind: str,
) -> None:
    async def hash_matches(_self: object, _project_id: str, _current_hash: str) -> bool:
        return True

    async def replay_default_graph(**_kwargs: object) -> str:
        return ""

    monkeypatch.setattr(DispatcherService, "_check_manifest_hash", hash_matches)
    monkeypatch.setattr(
        "contextunity.router.service.mixins.registration.require_hash_matched_default_graph",
        replay_default_graph,
    )
    bundle: JsonDict = {
        "project_id": "project-1",
        "allowed_tenants": ["project-1"],
    }
    if binding_kind == "pool":
        bundle["policy"] = {
            "model_pools": {
                "classifiers": {
                    "type": "classifier",
                    "strategy": "fallback",
                    "models": [{"name": "subq/classifier", "secret_ref": secret_ref}],
                }
            }
        }
    else:
        bundle["tools"] = {
            "classify": {
                "tool": "platform:classify",
                "model": "subq/classifier:SUBQ_API_KEY",
                "model_secret_ref": secret_ref,
            }
        }

    payload = await _register(bundle, monkeypatch)

    assert get_str(payload, "error_type") == "ConfigurationError"


pytestmark = pytest.mark.ordinary
