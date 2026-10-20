"""v1alpha7 registration conformance tests.

Two contract guarantees that must not regress as the manifest/tenant work lands:

1. **No tenant/secret leakage in discovery JSON.** ``IntrospectRegistrations``
   emits only the sanitized observable contract — never ``owner_tenant``,
   ``tenant_id``, ``allowed_tenants``, or any credential field — even when the
   in-memory project config still carries them.
2. **Bootstrap token tenants must cover the bundle tenants.** ``RegisterManifest``
   rejects a project bootstrap token whose ``allowed_tenants`` do not cover the
   full set declared on the bundle (``require_token_covers_allowed_tenants``).
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import Generator
from unittest.mock import MagicMock, patch

import pytest
from contextunity.core import ContextUnit, contextunit_pb2
from contextunity.core.authz.context import VerifiedAuthContext
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.payload import get_json_dict_list
from contextunity.core.tokens import ContextToken
from contextunity.core.types import JsonDict, is_json_dict, is_json_value
from google.protobuf.json_format import MessageToDict
from unit.runtime_evidence_server_support import RuntimeEvidenceContext

from contextunity.router.cortex.types import is_registered_project_config
from contextunity.router.modules.models.pricing import get_default_model
from contextunity.router.service.mixins.execution.types import (
    ProjectConfigMap,
    ProjectGraphMap,
    ProjectToolMap,
    RouterCallbackMap,
)
from contextunity.router.service.mixins.introspection import IntrospectionMixin
from contextunity.router.service.mixins.registration import RegistrationMixin
from contextunity.router.service.payloads import GraphEntry

# Keys that must never appear anywhere in the introspection JSON wire.
_FORBIDDEN_DISCOVERY_KEYS = frozenset(
    {
        "owner_tenant",
        "tenant_id",
        "allowed_tenants",
        "project_secret",
        "api_keys",
        "secrets",
        "__registration_hash",
    }
)

_ALLOWED_PROJECT_KEYS = frozenset({"project_id", "tools", "graphs", "services", "policy"})


# ────────────────────────── Conformance 1: discovery JSON ──────────────────────────


class _DiscoveryService(IntrospectionMixin):
    def __init__(self) -> None:
        self._project_tools: ProjectToolMap = {}
        self._project_graphs: ProjectGraphMap = {}
        self._project_configs: ProjectConfigMap = {}

    def configure_registration(self, project_id: str) -> None:
        """Seed the typed runtime projection that public introspection reads."""
        self._project_tools[project_id] = ["medical_sql"]
        self._project_graphs[project_id] = {
            "default": f"project:{project_id}:analytics",
            "analytics": f"project:{project_id}:analytics",
        }
        raw_config: JsonDict = {
            "project_id": project_id,
            "owner_tenant": project_id,
            "tenant_id": project_id,
            "allowed_tenants": [project_id, f"{project_id}-staging"],
            "project_secret": "super-secret-hmac",
            "api_keys": {"openai": "sk-leak"},
            "secrets": {"CU_ROUTER_DEFAULT_MODEL_KEY": "leak"},
            "tools": [{"name": "medical_sql", "type": "sql"}],
            "graph": {
                "analytics": {
                    "template": "yaml:retrieval_augmented",
                    "nodes": [{"name": "planner", "type": "llm", "model": get_default_model()}],
                    "edges": [{"from": "__start__", "to": "planner"}],
                }
            },
            "policy": {"models": {"llm": {"default": get_default_model()}}},
            "services": {"router": {"enabled": True}},
        }
        assert is_registered_project_config(raw_config)
        self._project_configs[project_id] = raw_config


@contextmanager
def _introspect_auth(token: ContextToken) -> Generator[None]:
    def _validate(
        _unit: object, _context: object, *, project_id: str | None = None
    ) -> ContextToken:
        from contextunity.core.permissions.access import has_introspection_access

        if project_id is not None and not has_introspection_access(token.permissions, project_id):
            from contextunity.core.exceptions import SecurityError

            raise SecurityError(f"Introspection denied for project '{project_id}'")
        return token

    with (
        patch(
            "contextunity.router.service.mixins.introspection.validate_introspection_access",
            side_effect=_validate,
        ),
    ):
        yield


def _collect_keys(value: object, sink: set[str]) -> None:
    if not is_json_value(value):
        return
    if is_json_dict(value):
        for key, child in value.items():
            sink.add(key)
            _collect_keys(child, sink)
    elif isinstance(value, list):
        for item in value:
            _collect_keys(item, sink)


@pytest.mark.asyncio
async def test_discovery_json_never_leaks_tenant_or_secret_fields() -> None:
    """Introspection JSON must expose only the sanitized contract keys."""
    service = _DiscoveryService()
    service.configure_registration("sample_project")

    token = ContextToken(
        token_id="introspect-sample_project",
        permissions=(Permissions.ROUTER_INTROSPECT, Permissions.introspect("sample_project")),
        allowed_tenants=("sample_project",),
    )

    with _introspect_auth(token):
        response = await service.IntrospectRegistrations(
            request=ContextUnit(payload={}).to_protobuf(contextunit_pb2),
            context=RuntimeEvidenceContext(),
        )

    payload = MessageToDict(response.payload)
    assert is_json_dict(payload)
    projects = get_json_dict_list(payload, "projects")
    assert len(projects) == 1
    project = projects[0]

    assert set(project.keys()) == _ALLOWED_PROJECT_KEYS
    assert project["project_id"] == "sample_project"

    seen_keys: set[str] = set()
    _collect_keys(payload, seen_keys)
    leaked = seen_keys & _FORBIDDEN_DISCOVERY_KEYS
    assert leaked == set(), f"discovery JSON leaked forbidden keys: {sorted(leaked)}"

    # Spot check secret values are absent from the serialized wire.
    flat = repr(payload)
    assert "super-secret-hmac" not in flat
    assert "sk-leak" not in flat


# ────────────────────── Conformance 2: token tenants ⊇ bundle ──────────────────────


class _RegistrationService(RegistrationMixin):
    def __init__(self) -> None:
        self._project_tools: ProjectToolMap = {}
        self._project_graphs: ProjectGraphMap = {}
        self._project_configs: ProjectConfigMap = {}
        self._project_router_callbacks: RouterCallbackMap = {}
        self.hash_matches = False

    async def _persist_registration(self, project_id: str, payload: dict[str, object]) -> None:
        _ = project_id, payload

    async def _check_manifest_hash(self, project_id: str, current_hash: str) -> bool:
        _ = project_id, current_hash
        return self.hash_matches

    async def _persist_registration_atomic(
        self, project_id: str, payload: dict[str, object], *, manifest_hash: str
    ) -> None:
        _ = project_id, payload, manifest_hash

    async def _save_manifest_hash(self, project_id: str, new_hash: str) -> None:
        _ = project_id, new_hash

    def _register_graph(
        self,
        project_id: str,
        graph_config: GraphEntry,
        *,
        available_tools: set[str] | None = None,
    ) -> str:
        _ = available_tools
        return f"project:{project_id}:{graph_config.name or 'main'}"

    def seed_hash_matched_registration(self, project_id: str) -> None:
        self._project_graphs[project_id] = {
            "default": f"project:{project_id}:main",
            "main": f"project:{project_id}:main",
        }
        self._project_tools[project_id] = ["medical_sql"]
        self.hash_matches = True

    def has_registered_tools(self, project_id: str) -> bool:
        return project_id in self._project_tools


def _multi_tenant_bundle() -> JsonDict:
    return {
        "project_id": "sample_project",
        "allowed_tenants": ["sample_project", "sample_project-staging"],
        "default_graph": "main",
        "graph": {
            "main": {
                "nodes": [{"name": "n1", "type": "llm", "model": get_default_model()}],
                "edges": [{"from_node": "__start__", "to_node": "n1"}],
            }
        },
        "policy": {},
    }


def _auth_ctx(allowed_tenants: tuple[str, ...]) -> VerifiedAuthContext:
    token = ContextToken(
        token_id="bootstrap-sample_project",
        permissions=(Permissions.register("sample_project"),),
        allowed_tenants=allowed_tenants,
    )
    from contextunity.core.tokens import ProjectBound

    return VerifiedAuthContext.from_token(
        token, "raw-token", project_binding=ProjectBound("sample_project")
    )


@contextmanager
def _register_auth(auth_ctx: VerifiedAuthContext) -> Generator[None]:
    async def _get_ctx(
        _context: object,
        *,
        project_id: str,
        shield_enabled: bool,
    ) -> VerifiedAuthContext:
        _ = project_id
        _ = shield_enabled
        return auth_ctx

    with patch(
        "contextunity.router.service.mixins.registration.get_verified_registration_auth_context",
        side_effect=_get_ctx,
    ):
        yield


@pytest.mark.asyncio
async def test_register_manifest_rejects_token_not_covering_bundle_tenants() -> None:
    """Bootstrap token scoped to a subset of bundle tenants must be denied."""
    service = _RegistrationService()
    bundle = _multi_tenant_bundle()
    # Token covers only 'sample_project', bundle requires {'sample_project', 'sample_project-staging'}.
    auth_ctx = _auth_ctx(("sample_project",))
    context = RuntimeEvidenceContext()

    with _register_auth(auth_ctx):
        response = await service.RegisterManifest(
            ContextUnit(payload={"bundle": bundle}).to_protobuf(contextunit_pb2), context
        )

    assert context.code_value is not None
    payload = MessageToDict(response.payload)
    assert "error" in payload or payload.get("status") == "error"
    # Project state must not be mutated on rejection.
    assert not service.has_registered_tools("sample_project")


@pytest.mark.asyncio
async def test_register_manifest_accepts_token_covering_all_bundle_tenants() -> None:
    """Bootstrap token covering every bundle tenant passes the tenant gate."""
    service = _RegistrationService()
    # Hash-match early-return path: tenant gate runs, then idempotent return.
    service.seed_hash_matched_registration("sample_project")

    bundle = _multi_tenant_bundle()
    auth_ctx = _auth_ctx(("sample_project", "sample_project-staging"))
    context = RuntimeEvidenceContext()

    allow_decision = MagicMock()
    allow_decision.denied = False
    allow_decision.reason = ""
    with _register_auth(auth_ctx):
        with patch("contextunity.core.authz.authorize", return_value=allow_decision):
            response = await service.RegisterManifest(
                ContextUnit(payload={"bundle": bundle}).to_protobuf(contextunit_pb2), context
            )

    payload = MessageToDict(response.payload)
    assert context.code_value is None
    assert payload["status"] == "ok"
    assert payload["hash_matched"] is True


pytestmark = pytest.mark.contract
