from __future__ import annotations

from unittest.mock import patch
from uuid import uuid4

import pytest
from contextunity.core import (
    ContextUnit,
    SecurityScopes,
    contextunit_pb2,
    create_grpc_metadata_with_token,
)
from contextunity.core.signing import HmacBackend
from contextunity.core.tokens import ContextToken
from google.protobuf.json_format import MessageToDict
from grpc.aio import Metadata
from unit.runtime_evidence_server_support import RuntimeEvidenceContext

from contextunity.router.service.mixins.registration import RegistrationMixin


class DummyService(RegistrationMixin):
    def __init__(self) -> None:
        self._project_tools = {"tenant_a": ["execute_test_sql"]}
        self._project_graphs = {
            "tenant_a": {
                "default": "project:tenant_a:my_graph",
                "my_graph": "project:tenant_a:my_graph",
            }
        }
        self._project_configs = {}
        self._project_router_callbacks = {}

    async def _persist_registration(self, project_id: str, payload: dict[str, object]) -> None:
        _ = project_id, payload

    async def _check_manifest_hash(self, project_id: str, current_hash: str) -> bool:
        _ = project_id, current_hash
        return True

    async def _persist_registration_atomic(
        self, project_id: str, payload: dict[str, object], *, manifest_hash: str
    ) -> None:
        _ = project_id, payload, manifest_hash

    async def _save_manifest_hash(self, project_id: str, new_hash: str) -> None:
        _ = project_id, new_hash


def _make_mock_token() -> ContextToken:
    return ContextToken(
        token_id="reg-test", permissions=("tools:register:tenant_a",), allowed_tenants=("tenant_a",)
    )


def _make_context() -> RuntimeEvidenceContext:
    return RuntimeEvidenceContext(
        Metadata(
            *create_grpc_metadata_with_token(
                _make_mock_token(),
                backend=HmacBackend("tenant_a", "bootstrap-secret"),
            )
        )
    )


@pytest.mark.asyncio
async def test_hash_match_returns_registered_state() -> None:
    service = DummyService()
    request = ContextUnit(
        payload={
            "bundle": {
                "project_id": "tenant_a",
                "allowed_tenants": ["tenant_a"],
                "default_graph": "my_graph",
                "graph": {"my_graph": {"template": "yaml:retrieval_augmented"}},
                "policy": {},
            }
        },
        trace_id=uuid4(),
        security=SecurityScopes(write=["tools:register:tenant_a"]),
    ).to_protobuf(contextunit_pb2)
    with patch(
        "contextunity.core.token_utils.verify_token_string", return_value=_make_mock_token()
    ):
        res = await service.RegisterManifest(request, _make_context())
    payload = MessageToDict(res.payload)
    assert payload["hash_matched"] is True
    assert payload["registered_tools"] == ["execute_test_sql"]


pytestmark = pytest.mark.contract
