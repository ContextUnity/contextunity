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
from typing import Iterator
from unittest.mock import MagicMock, patch

import pytest
from contextunity.core import SecurityScopes
from contextunity.core.authz.context import VerifiedAuthContext
from contextunity.core.permissions import Permissions
from contextunity.core.tokens import ContextToken
from google.protobuf.json_format import MessageToDict

from contextunity.router.service.mixins.introspection import IntrospectionMixin
from contextunity.router.service.mixins.registration import RegistrationMixin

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
        self._project_tools: dict[str, list[str]] = {}
        self._project_graphs: dict[str, dict[str, str]] = {}
        self._project_configs: dict[str, dict[str, object]] = {}


def _mock_unit(payload: dict[str, object] | None = None) -> MagicMock:
    unit = MagicMock()
    unit.payload = payload or {}
    unit.trace_id = __import__("uuid").uuid4()
    unit.security = SecurityScopes(read=["router:introspect"])
    return unit


@contextmanager
def _introspect_auth(
    token: ContextToken, payload: dict[str, object] | None = None
) -> Iterator[None]:
    unit = _mock_unit(payload)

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
            "contextunity.router.service.mixins.introspection.parse_unit",
            return_value=unit,
        ),
        patch(
            "contextunity.router.service.mixins.introspection.validate_introspection_access",
            side_effect=_validate,
        ),
    ):
        yield


def _collect_keys(value: object, sink: set[str]) -> None:
    if isinstance(value, dict):
        for key, child in value.items():
            sink.add(str(key))
            _collect_keys(child, sink)
    elif isinstance(value, list):
        for item in value:
            _collect_keys(item, sink)


@pytest.mark.asyncio
async def test_discovery_json_never_leaks_tenant_or_secret_fields() -> None:
    """Introspection JSON must expose only the sanitized contract keys."""
    service = _DiscoveryService()
    service._project_tools["sample_project"] = ["medical_sql"]
    service._project_graphs["sample_project"] = {
        "default": "project:sample_project:analytics",
        "analytics": "project:sample_project:analytics",
    }
    # In-memory config deliberately carries ownership + credential fields that
    # MUST be stripped from the wire.
    service._project_configs["sample_project"] = {
        "project_id": "sample_project",
        "owner_tenant": "sample_project",
        "tenant_id": "sample_project",
        "allowed_tenants": ["sample_project", "sample_project-staging"],
        "project_secret": "super-secret-hmac",
        "api_keys": {"openai": "sk-leak"},
        "secrets": {"CU_ROUTER_DEFAULT_MODEL_KEY": "leak"},
        "tools": [{"name": "medical_sql", "type": "sql"}],
        "graph": {
            "analytics": {
                "template": "yaml:retrieval_augmented",
                "nodes": [{"name": "planner", "type": "llm", "model": "openai/gpt-5-mini"}],
                "edges": [{"from": "__start__", "to": "planner"}],
            }
        },
        "policy": {"models": {"llm": {"default": "openai/gpt-5-mini"}}},
        "services": {"router": {"enabled": True}},
    }

    token = ContextToken(
        token_id="introspect-sample_project",
        permissions=(Permissions.ROUTER_INTROSPECT, Permissions.introspect("sample_project")),
        allowed_tenants=("sample_project",),
    )

    with _introspect_auth(token):
        response = await service.IntrospectRegistrations(request=MagicMock(), context=MagicMock())

    payload = MessageToDict(response.payload)
    projects = payload["projects"]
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


class _StubGrpcContext:
    def __init__(self) -> None:
        self._code: object = None
        self._details: str = ""

    def invocation_metadata(self) -> tuple[tuple[str, str], ...]:
        return ()

    def set_trailing_metadata(self, metadata: tuple[tuple[str, str], ...]) -> None:
        _ = metadata

    async def abort(self, code: object, details: str) -> None:
        _ = code, details

    def set_code(self, code: object) -> None:
        self._code = code

    def set_details(self, details: str) -> None:
        self._details = details


class _RegistrationService(RegistrationMixin):
    def __init__(self) -> None:
        self._project_tools: dict[str, list[str]] = {}
        self._project_graphs: dict[str, dict[str, str]] = {}
        self._project_configs: dict[str, dict[str, object]] = {}
        self._project_router_callbacks: dict[str, dict[str, list[str]]] = {}

    async def _persist_registration(self, pid: str, bundle: dict[str, object]) -> None:
        _ = pid, bundle

    async def _check_manifest_hash(self, pid: str, h: str) -> bool:
        _ = pid, h
        return bool(getattr(self, "hash_matches", False))

    async def _persist_registration_atomic(
        self, pid: str, bundle: dict[str, object], *, manifest_hash: str
    ) -> None:
        _ = pid, bundle, manifest_hash

    async def _save_manifest_hash(self, pid: str, h: str) -> None:
        _ = pid, h

    def _register_graph(self, pid: str, config: object, **kwargs: object) -> str:
        _ = kwargs
        name = getattr(config, "name", "main")
        return f"project:{pid}:{name}"


def _multi_tenant_bundle() -> dict[str, object]:
    return {
        "project_id": "sample_project",
        "allowed_tenants": ["sample_project", "sample_project-staging"],
        "default_graph": "main",
        "graph": {
            "main": {
                "nodes": [{"name": "n1", "type": "llm", "model": "openai/gpt-5-mini"}],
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
def _register_auth(auth_ctx: VerifiedAuthContext, bundle: dict[str, object]) -> Iterator[None]:
    unit = MagicMock()
    unit.payload = {"bundle": bundle}
    unit.trace_id = __import__("uuid").uuid4()
    unit.security = SecurityScopes(write=["tools:register:sample_project"])

    async def _get_ctx(
        _context: object,
        *,
        project_id: str,
        shield_enabled: bool,
    ) -> VerifiedAuthContext:
        _ = project_id
        _ = shield_enabled
        return auth_ctx

    with (
        patch("contextunity.router.service.mixins.registration.parse_unit", return_value=unit),
        patch(
            "contextunity.router.service.mixins.registration.get_verified_registration_auth_context",
            side_effect=_get_ctx,
        ),
    ):
        yield


@pytest.mark.asyncio
async def test_register_manifest_rejects_token_not_covering_bundle_tenants() -> None:
    """Bootstrap token scoped to a subset of bundle tenants must be denied."""
    service = _RegistrationService()
    bundle = _multi_tenant_bundle()
    # Token covers only 'sample_project', bundle requires {'sample_project', 'sample_project-staging'}.
    auth_ctx = _auth_ctx(("sample_project",))
    context = _StubGrpcContext()

    with _register_auth(auth_ctx, bundle):
        response = await service.RegisterManifest(MagicMock(), context)

    assert context._code is not None
    payload = MessageToDict(response.payload)
    assert "error" in payload or payload.get("status") == "error"
    # Project state must not be mutated on rejection.
    assert "sample_project" not in service._project_tools


@pytest.mark.asyncio
async def test_register_manifest_accepts_token_covering_all_bundle_tenants() -> None:
    """Bootstrap token covering every bundle tenant passes the tenant gate."""
    service = _RegistrationService()
    # Hash-match early-return path: tenant gate runs, then idempotent return.
    service._project_graphs["sample_project"] = {
        "default": "project:sample_project:main",
        "main": "project:sample_project:main",
    }
    service._project_tools["sample_project"] = ["medical_sql"]

    bundle = _multi_tenant_bundle()
    auth_ctx = _auth_ctx(("sample_project", "sample_project-staging"))
    context = _StubGrpcContext()

    allow_decision = MagicMock()
    allow_decision.denied = False
    allow_decision.reason = ""
    service.hash_matches = True

    with _register_auth(auth_ctx, bundle):
        with patch("contextunity.core.authz.authorize", return_value=allow_decision):
            response = await service.RegisterManifest(MagicMock(), context)

    payload = MessageToDict(response.payload)
    assert context._code is None
    assert payload["status"] == "ok"
    assert payload["hash_matched"] is True
