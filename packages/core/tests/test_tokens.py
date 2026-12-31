"""ContextToken, TokenBuilder, and service-token cache contracts."""

from __future__ import annotations

import time
from dataclasses import replace
from uuid import UUID

import pytest
from contextunity.core import ContextToken, ContextUnit, SecurityScopes, TokenBuilder
from contextunity.core import tokens as core_tokens
from contextunity.core.engram_audience import TenantEngramAudience
from contextunity.core.exceptions import ConfigurationError, SecurityError
from contextunity.core.parsing import json_dumps
from contextunity.core.signing import HmacBackend
from contextunity.core.token_utils import identity, serialize_token, verify_token_string
from contextunity.core.tokens import (
    EngramServiceBinding,
    ProjectBound,
    TokenKind,
    get_brain_service_token,
    is_canonical_token_id,
    is_session_token,
    mint_service_token,
    new_token_id,
    parse_legacy_session_project_id,
)
from contextunity.core.types import JsonValue

pytestmark = pytest.mark.unit

_NOW = 1_700_000_000.0
_UUID4 = "3f2b8c1e-9a4d-4e7b-8c2a-1d5f6a7b8c9d"
_NO_KIND = "<absent>"


def _builder() -> TokenBuilder:
    return TokenBuilder()


def _mint(
    permissions: list[str],
    *,
    ttl_s: float = 3600,
    allowed_tenants: list[str] | None = None,
    user_id: str | None = None,
    agent_id: str | None = None,
) -> ContextToken:
    return _builder().mint_root(
        user_ctx={},
        permissions=permissions,
        ttl_s=ttl_s,
        allowed_tenants=allowed_tenants,
        user_id=user_id,
        agent_id=agent_id,
    )


def _unit(*, read: list[str] | None = None, write: list[str] | None = None) -> ContextUnit:
    return ContextUnit(security=SecurityScopes(read=read or [], write=write or []))


class TestContextToken:
    @pytest.mark.parametrize(
        ("exp_unix", "now", "expected"),
        [
            (_NOW + 3600, _NOW, False),
            (_NOW, _NOW, True),
            (_NOW - 1, _NOW, True),
            (None, _NOW, False),
        ],
        ids=["future", "exact-boundary", "past", "no-expiration"],
    )
    def test_token_expired(self, exp_unix: float | None, now: float, expected: bool) -> None:
        token = ContextToken(token_id="t", permissions=(), exp_unix=exp_unix)
        assert token.is_expired(now=now) is expected

    @pytest.mark.parametrize(
        ("perms", "scope_read", "scope_write", "op", "expected"),
        [
            (("read:data",), [], [], "read", True),
            (("read:data", "write:data"), ["read:data"], [], "read", True),
            (("read:other",), ["read:data"], [], "read", False),
            (("write:data",), [], [], "write", True),
            (("write:data",), [], ["write:data"], "write", True),
            (("write:other",), [], ["write:data"], "write", False),
            ((), ["read:data"], [], "read", False),
            ((), [], ["write:data"], "write", False),
        ],
        ids=[
            "read-empty-scope",
            "read-match",
            "read-nomatch",
            "write-empty-scope",
            "write-match",
            "write-nomatch",
            "read-no-perms",
            "write-no-perms",
        ],
    )
    def test_scope_access(
        self,
        perms: tuple[str, ...],
        scope_read: list[str],
        scope_write: list[str],
        op: str,
        expected: bool,
    ) -> None:
        token = ContextToken(token_id="t", permissions=perms)
        scopes = SecurityScopes(read=scope_read, write=scope_write)
        result = token.can_read(scopes) if op == "read" else token.can_write(scopes)
        assert result is expected
        if perms:
            assert token.has_permission(perms[0]) is True
        assert token.has_permission("missing:scope") is False

    @pytest.mark.parametrize(
        ("perms", "allowed_tenants", "tenant_id", "expected"),
        [
            (("router:execute",), (), "tenant_b", False),
            (("router:execute",), ("tenant_b",), "tenant_b", True),
            (("router:execute",), ("tenant_b",), "tenant_a", False),
            (("router:execute",), ("tenant_b", "tenant_c"), "tenant_c", True),
            (("router:execute",), ("tenant_b", "tenant_c"), "tenant_a", False),
            (("router:execute",), (), "", False),
            (("admin:all",), (), "tenant_a", True),
        ],
        ids=[
            "empty-scope",
            "scoped-match",
            "scoped-nomatch",
            "multi-match",
            "multi-nomatch",
            "empty-id",
            "admin-all",
        ],
    )
    def test_can_access_tenant(
        self,
        perms: tuple[str, ...],
        allowed_tenants: tuple[str, ...],
        tenant_id: str,
        expected: bool,
    ) -> None:
        token = ContextToken(
            token_id="t",
            permissions=perms,
            allowed_tenants=allowed_tenants,
        )
        assert token.can_access_tenant(tenant_id) is expected


class TestTokenBuilder:
    def test_mint_root_token_with_tenants(self) -> None:
        token = _mint(["router:execute"], allowed_tenants=["tenant_b", "tenant_c"])
        assert token.allowed_tenants == ("tenant_b", "tenant_c")
        assert token.can_access_tenant("tenant_b") is True
        assert token.can_access_tenant("tenant_a") is False

    def test_revocation_id_uniqueness(self) -> None:
        t1 = _mint([], ttl_s=60)
        t2 = _mint([], ttl_s=60)
        assert t1.revocation_id != t2.revocation_id

    def test_attenuate_token_permissions(self) -> None:
        original = _mint(["read:data", "write:data", "delete:data"])
        attenuated = _builder().attenuate(original, permissions=["read:data"])
        assert attenuated.token_id == original.token_id
        assert "read:data" in attenuated.permissions
        assert "write:data" not in attenuated.permissions
        assert "delete:data" not in attenuated.permissions

    def test_attenuate_token_ttl(self) -> None:
        original = _mint(["read:data"], ttl_s=3600)
        attenuated = _builder().attenuate(original, ttl_s=1800)
        assert attenuated.token_id == original.token_id
        assert attenuated.exp_unix is not None
        assert original.exp_unix is not None
        assert attenuated.exp_unix < original.exp_unix

    @pytest.mark.parametrize(
        "case",
        ["accepted", "missing", "expired", "empty-permission", "non-token-str", "non-token-none", "non-token-int"],
    )
    def test_verify_token_success(self, case: str) -> None:
        builder = _builder()
        if case == "accepted":
            builder.verify(_mint(["read:data"]), required_permission="read:data")
            return
        token: object
        required = "read:data"
        match = "Missing token"
        if case == "missing":
            token = _mint(["read:data"])
            required = "write:data"
            match = "Missing permission"
        elif case == "expired":
            token = ContextToken(token_id="test", permissions=("read:data",), exp_unix=_NOW - 1)
            match = "Token expired"
        elif case == "empty-permission":
            token = _mint(["read:data"])
            required = ""
            match = "Missing permission"
        elif case == "non-token-none":
            token = None
        elif case == "non-token-int":
            token = 42
        else:
            token = "not_a_token"
        with pytest.raises(PermissionError, match=match):
            builder.verify(token, required_permission=required)

    @pytest.mark.parametrize(
        ("perms", "operation"),
        [(["read:data"], "read"), (["write:data"], "write")],
        ids=["read", "write"],
    )
    def test_verify_unit_access_read(self, perms: list[str], operation: str) -> None:
        token = _mint(perms)
        unit = _unit(read=["read:data"], write=["write:data"])
        _builder().verify_unit_access(token, unit, operation=operation)

    @pytest.mark.parametrize(
        "case",
        ["read-denied", "write-denied", "expired", "non-token", "invalid-operation"],
    )
    def test_verify_unit_access_no_permission(self, case: str) -> None:
        builder = _builder()
        unit = _unit(read=["read:data"], write=["write:data"])
        if case == "read-denied":
            with pytest.raises(PermissionError):
                builder.verify_unit_access(_mint(["read:other"]), unit, operation="read")
            return
        if case == "write-denied":
            with pytest.raises(PermissionError, match="write permission"):
                builder.verify_unit_access(_mint(["brain:read"]), unit, operation="write")
            return
        if case == "expired":
            token = ContextToken(token_id="expired", permissions=("read:data",), exp_unix=_NOW - 1)
            with pytest.raises(PermissionError, match="Token expired"):
                builder.verify_unit_access(token, unit, operation="read")
            return
        if case == "non-token":
            with pytest.raises(PermissionError, match="Missing token"):
                builder.verify_unit_access("not_a_token", unit, operation="read")
            return
        with pytest.raises(ConfigurationError, match="Invalid operation"):
            builder.verify_unit_access(_mint(["read:data"]), _unit(read=["read:data"]), operation="invalid")

    def test_verify_unit_access_empty_scopes(self) -> None:
        token = _mint(["read:data"])
        unit = _unit()
        _builder().verify_unit_access(token, unit, operation="read")
        _builder().verify_unit_access(token, unit, operation="write")


class TestTokenEdgeCases:
    def test_mint_root_with_negative_ttl(self) -> None:
        token = _mint(["read:data"], ttl_s=-100)
        assert token.exp_unix is not None
        assert token.is_expired()

    def test_attenuate_appends_provenance(self) -> None:
        root = _mint(["router:execute", "brain:write"], agent_id="router_agent")
        assert root.provenance == ("*router_agent",)
        same_agent = _builder().attenuate(root, permissions=["brain:write"])
        assert same_agent.provenance == ("*router_agent",)
        delegated = _builder().attenuate(root, permissions=["brain:write"], agent_id="tool_agent")
        assert delegated.provenance == ("*router_agent", ">tool_agent")
        assert delegated.agent_id == "tool_agent"


class TestMintRootDefaults:
    def test_defaults(self) -> None:
        token = _mint(["brain:read"], ttl_s=300)
        assert token.user_namespace == "default"
        assert token.revocation_id is not None
        assert token.revocation_id.startswith("rev-")
        assert token.user_id is None
        assert token.agent_id is None
        assert token.allowed_tenants == ()
        assert is_canonical_token_id(token.token_id)
        assert UUID(token.token_id).version == 4
        assert token.token_kind is TokenKind.ROOT
        assert token.provenance == ("*system",)
        assert token.exp_unix is not None
        assert token.exp_unix > _NOW - 10_000
        empty = _mint([])
        assert empty.permissions == ()

    def test_provenance_uses_user_id_over_agent_id(self) -> None:
        token = _mint(["brain:read"], ttl_s=300, user_id="alice", agent_id="dispatcher")
        assert token.provenance == ("*alice",)


class TestServiceTokenTenants:
    @pytest.fixture(autouse=True)
    def _isolate_service_token_cache(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(core_tokens, "_service_token_cache", {})

    def test_service_token_allows_explicit_tenant_scope(self) -> None:
        token = get_brain_service_token("router", allowed_tenants=("tenant-a",))
        assert token.allowed_tenants == ("tenant-a",)
        assert token.can_access_tenant("tenant-a") is True
        assert token.can_access_tenant("tenant-b") is False

    def test_service_token_cache_isolated_by_tenant_scope(self) -> None:
        empty_scope = get_brain_service_token("router")
        cached = get_brain_service_token("router")
        tenant_scope = get_brain_service_token("router", allowed_tenants=("tenant-a",))
        assert empty_scope is cached
        assert empty_scope.allowed_tenants == ()
        assert tenant_scope.allowed_tenants == ("tenant-a",)
        assert empty_scope is not tenant_scope

    def test_each_issuance_mints_uuid4_and_keeps_stable_identity(self) -> None:
        tokens = [mint_service_token(name, permissions=("brain:read",)) for name in ("svc-a", "svc-b")]
        assert mint_service_token("svc-a", permissions=("brain:read",)) is tokens[0]
        assert tokens[0].token_id != tokens[1].token_id
        for token, name in zip(tokens, ("svc-a", "svc-b"), strict=True):
            assert is_canonical_token_id(token.token_id)
            assert (token.token_kind, token.provenance) == (TokenKind.SERVICE, (f"service:{name}",))
            assert token.iat is not None

    @pytest.mark.parametrize("identity", ["", "   "])
    def test_service_token_rejects_blank_identity(self, identity: str) -> None:
        with pytest.raises(ConfigurationError, match="non-empty service identity"):
            _ = mint_service_token(identity, permissions=("brain:read",))

    def test_service_token_remint_after_expiry(self, monkeypatch: pytest.MonkeyPatch) -> None:
        now = 2_000_000.0
        monkeypatch.setattr(time, "time", lambda: now)
        first = mint_service_token("svc", permissions=("brain:read",), ttl_s=5)
        monkeypatch.setattr(time, "time", lambda: now + 10.0)
        second = mint_service_token("svc", permissions=("brain:read",), ttl_s=5)
        assert second is not first
        assert not second.is_expired()
        assert second.token_id != first.token_id
        assert second.provenance == first.provenance

    def test_service_token_unknown_caller(self) -> None:
        with pytest.raises(ConfigurationError, match="Unsupported Brain service caller"):
            get_brain_service_token("not-a-service")


class TestAttenuateEdgeCases:
    def test_attenuate_ttl_clamped_to_parent(self) -> None:
        parent = _mint(["brain:read"], ttl_s=60)
        child = _builder().attenuate(parent, ttl_s=3600)
        assert parent.exp_unix is not None
        assert child.exp_unix is not None
        assert child.exp_unix <= parent.exp_unix

    def test_attenuate_inherits_revocation_id(self) -> None:
        parent = _mint(["brain:read"], ttl_s=300)
        child = _builder().attenuate(parent, permissions=["brain:read"])
        assert child.revocation_id == parent.revocation_id

    @pytest.mark.parametrize("case", ["permissions", "tenants"])
    def test_attenuate_rejects_expansion(self, case: str) -> None:
        parent = _mint(["brain:read"], allowed_tenants=["tenant-a"])
        if case == "permissions":
            with pytest.raises(SecurityError, match="requested permissions"):
                _builder().attenuate(parent, permissions=["brain:write"])
            return
        with pytest.raises(SecurityError, match="requested tenants"):
            _builder().attenuate(parent, allowed_tenants=["tenant-b"])


class TestTokenIdentity:
    @pytest.mark.parametrize("kind", [TokenKind.ROOT, TokenKind.SESSION, TokenKind.SERVICE, None])
    def test_issued_identity_survives_attenuation_and_wire(self, kind: TokenKind | None) -> None:
        backend = HmacBackend("identity", project_secret="identity-secret")
        parent = replace(_mint(["brain:read"]), token_kind=kind)
        child = _builder().attenuate(parent, agent_id="child")
        restored = verify_token_string(serialize_token(child, backend=backend), backend)
        assert restored is not None
        for token in (child, restored):
            assert (token.token_id, token.token_kind) == (parent.token_id, kind)
        assert new_token_id() != new_token_id()

    @pytest.mark.parametrize(
        ("token_id", "kind", "compat", "strict"),
        [
            (_UUID4, "root", True, True),
            (_UUID4, "session", True, True),
            (_UUID4, "service", True, True),
            (_UUID4, _NO_KIND, True, True),
            ("tok-abc_-9", _NO_KIND, True, False),
            ("session:my_project:1700000000", _NO_KIND, True, False),
            ("router-brain-service", _NO_KIND, True, False),
            ("a" * 128, _NO_KIND, True, False),
            ("a" * 129, _NO_KIND, False, False),
            ("", _NO_KIND, False, False),
            ("   ", _NO_KIND, False, False),
            ("tok\nabc", _NO_KIND, False, False),
            ("tök", _NO_KIND, False, False),
            ("_leading", _NO_KIND, False, False),
            ("-leading", _NO_KIND, False, False),
            ("tok-abc", "root", False, False),
            ("session:proj:1", "session", False, False),
            (_UUID4.upper(), "root", False, False),
            (_UUID4.replace("-", ""), "root", False, False),
            (_UUID4.replace("-4e7b", "-1e7b"), "root", False, False),
            (_UUID4.replace("-4e7b", "-5e7b"), "service", False, False),
            (_UUID4.replace("-8c2a", "-cc2a"), "root", False, False),
            ("00000000-0000-0000-0000-000000000000", "root", False, False),
            (_UUID4, "admin", False, False),
            (_UUID4, "", False, False),
            (_UUID4, 123, False, False),
            (_UUID4, None, False, False),
        ],
    )
    def test_signed_identity_policy(
        self,
        monkeypatch: pytest.MonkeyPatch,
        token_id: str,
        kind: JsonValue,
        compat: bool,
        strict: bool,
    ) -> None:
        backend = HmacBackend("identity", project_secret="identity-secret")
        payload: dict[str, JsonValue] = {"token_id": token_id}
        if kind != _NO_KIND:
            payload["token_kind"] = kind
        raw = backend.sign(json_dumps(payload).encode()).serialize()
        for enabled, accepted in ((True, compat), (False, strict)):
            monkeypatch.setattr(identity, "LEGACY_TOKEN_ID_COMPAT_ENABLED", enabled)
            restored = verify_token_string(raw, backend)
            assert (restored is not None) is accepted
            if restored is not None:
                assert restored.token_id == token_id
                assert restored.token_kind == payload.get("token_kind")

    def test_signed_kind_requires_uuid4_at_construction(self) -> None:
        with pytest.raises(ValueError, match="UUIDv4"):
            _ = ContextToken(token_id="tok-abc", token_kind=TokenKind.SERVICE)

    @pytest.mark.parametrize(
        ("token_id", "kind", "error"),
        [
            (_UUID4, TokenKind.SERVICE, None),
            (_UUID4, None, None),
            (_UUID4, TokenKind.ROOT, "requires a service token"),
            (_UUID4, TokenKind.SESSION, "requires a service token"),
            (_UUID4.upper(), None, "UUIDv4"),
        ],
    )
    def test_engram_binding_identity(self, token_id: str, kind: TokenKind | None, error: str | None) -> None:
        binding = EngramServiceBinding(
            issuer="contextunity.router",
            service_id="contextunity.router",
            purpose="engram_consolidation",
            tenant_id="t1",
            producer_project_id="p1",
            audience=TenantEngramAudience(kind="tenant", tenant_id="t1"),
        )
        now = time.time()

        def build() -> ContextToken:
            return ContextToken(
                token_id=token_id,
                token_kind=kind,
                project_binding=ProjectBound("p1"),
                permissions=("brain:engram:consolidate",),
                allowed_tenants=("t1",),
                iat=now,
                exp_unix=now + 60,
                service_binding=binding,
            )

        if error is None:
            assert build().service_binding == binding
            return
        with pytest.raises(ValueError, match=error):
            _ = build()

    @pytest.mark.parametrize(
        ("token_id", "kind", "compat", "session", "project"),
        [
            (_UUID4, TokenKind.SESSION, False, True, None),
            ("session:proj:1", None, True, True, "proj"),
            ("session:proj:1", None, False, False, "proj"),
            ("session:proj:1", TokenKind.ROOT, True, False, "proj"),
            ("session:BAD:1", None, True, True, None),
            (_UUID4, None, True, False, None),
        ],
    )
    def test_session_recognition(
        self,
        monkeypatch: pytest.MonkeyPatch,
        token_id: str,
        kind: TokenKind | None,
        compat: bool,
        session: bool,
        project: str | None,
    ) -> None:
        monkeypatch.setattr(identity, "LEGACY_TOKEN_ID_COMPAT_ENABLED", compat)
        assert is_session_token(token_id, kind) is session
        assert parse_legacy_session_project_id(token_id) == project

    @pytest.mark.parametrize(
        ("extra_claims", "expected_iat", "expected_rid", "accepted"),
        [
            ({}, None, None, True),
            ({"iat": 1000.5, "revocation_id": "session:proj:rid"}, 1000.5, "session:proj:rid", True),
            ({"iat": 1000, "revocation_id": ""}, 1000, "", True),
            ({"iat": None}, None, None, False),
            ({"iat": True}, None, None, False),
            ({"iat": "1000"}, None, None, False),
            ({"iat": 10**400}, None, None, False),
            ({"revocation_id": None}, None, None, False),
            ({"revocation_id": 123}, None, None, False),
            ({"revocation_id": True}, None, None, False),
            ({"revocation_id": []}, None, None, False),
            ({"revocation_id": {}}, None, None, False),
        ],
        ids=[
            "omitted",
            "valid-float-and-rid",
            "valid-int-and-empty-rid",
            "null-iat",
            "bool-iat",
            "str-iat",
            "oversized-iat",
            "null-rid",
            "numeric-rid",
            "bool-rid",
            "list-rid",
            "dict-rid",
        ],
    )
    def test_wire_decoder_validates_iat_and_revocation_id(
        self,
        extra_claims: dict[str, JsonValue],
        expected_iat: float | None,
        expected_rid: str | None,
        accepted: bool,
    ) -> None:
        backend = HmacBackend("identity", project_secret="identity-secret")
        payload: dict[str, JsonValue] = {"token_id": _UUID4, "token_kind": "session", **extra_claims}
        raw = backend.sign(json_dumps(payload).encode()).serialize()
        restored = verify_token_string(raw, backend)
        assert (restored is not None) is accepted
        if restored is not None:
            assert restored.iat == expected_iat
            assert restored.revocation_id == expected_rid
