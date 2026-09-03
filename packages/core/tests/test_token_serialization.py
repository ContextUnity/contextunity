"""serialize_token / verify_token_string / parse_token_string contracts."""

from __future__ import annotations

import pytest
from contextunity.core.signing import HmacBackend
from contextunity.core.token_utils.serialization import (
    parse_token_string,
    serialize_token,
    verify_token_string,
)
from contextunity.core.tokens import ContextToken

pytestmark = pytest.mark.unit

_EXP = 9_999_999_999.0


@pytest.fixture()
def backend() -> HmacBackend:
    return HmacBackend("test_proj", "test_secret_key_12345")


class TestSerializeVerifyRoundtrip:
    def test_all_fields_survive_roundtrip(self, backend: HmacBackend) -> None:
        original = ContextToken(
            token_id="rt-001",
            permissions=("brain:read", "memory:write", "trace:read"),
            allowed_tenants=("tenant_a", "tenant_b"),
            exp_unix=_EXP,
            iat=1700000000.123,
            revocation_id="rev-abc",
            user_id="dr_ivanov",
            agent_id="dispatcher",
            user_namespace="pro",
            provenance=("*dr_ivanov", ">rag_agent"),
        )
        restored = verify_token_string(serialize_token(original, backend=backend), backend)
        assert restored is not None
        assert restored.token_id == original.token_id
        assert restored.permissions == original.permissions
        assert restored.allowed_tenants == original.allowed_tenants
        assert restored.exp_unix == original.exp_unix
        assert restored.iat == original.iat
        assert restored.revocation_id == original.revocation_id
        assert restored.user_id == original.user_id
        assert restored.agent_id == original.agent_id
        assert restored.user_namespace == original.user_namespace
        assert restored.provenance == original.provenance

    def test_minimal_token_roundtrip(self, backend: HmacBackend) -> None:
        original = ContextToken(token_id="minimal", permissions=("brain:read",), exp_unix=_EXP)
        restored = verify_token_string(serialize_token(original, backend=backend), backend)
        assert restored is not None
        assert restored.token_id == "minimal"
        assert restored.user_id is None
        assert restored.agent_id is None
        assert restored.user_namespace == "default"
        assert restored.allowed_tenants == ()
        assert restored.revocation_id is None


class TestVerifyTokenStringRejections:
    def test_wrong_backend_rejects(self, backend: HmacBackend) -> None:
        other = HmacBackend("other_proj", "different_secret")
        token_str = serialize_token(
            ContextToken(token_id="cross-proj", permissions=("brain:read",), exp_unix=_EXP),
            backend=backend,
        )
        assert verify_token_string(token_str, other) is None

    def test_tampered_payload_rejected(self, backend: HmacBackend) -> None:
        token_str = serialize_token(
            ContextToken(token_id="tamper-test", permissions=("brain:read",), exp_unix=_EXP),
            backend=backend,
        )
        parts = token_str.split(".")
        assert len(parts) == 3
        sig = list(parts[2])
        sig[0] = "X" if sig[0] != "X" else "Y"
        tampered = f"{parts[0]}.{parts[1]}.{''.join(sig)}"
        assert verify_token_string(tampered, backend) is None
        parsed = parse_token_string(tampered)
        assert parsed is not None
        assert parsed.token_id == "tamper-test"

    @pytest.mark.parametrize("bad_input", ["", "   "], ids=["empty", "whitespace"])
    def test_empty_input_returns_none(self, backend: HmacBackend, bad_input: str) -> None:
        assert verify_token_string(bad_input, backend) is None

    def test_bearer_prefix_stripped(self, backend: HmacBackend) -> None:
        token_str = serialize_token(
            ContextToken(token_id="bearer-test", permissions=("brain:read",), exp_unix=_EXP),
            backend=backend,
        )
        restored = verify_token_string(f"Bearer {token_str}", backend)
        assert restored is not None
        assert restored.token_id == "bearer-test"


class TestParseTokenString:
    def test_parse_signed_token(self, backend: HmacBackend) -> None:
        token_str = serialize_token(
            ContextToken(
                token_id="parse-test",
                permissions=("brain:read",),
                user_id="alice",
                exp_unix=_EXP,
            ),
            backend=backend,
        )
        parsed = parse_token_string(f"Bearer {token_str}")
        assert parsed is not None
        assert parsed.token_id == "parse-test"
        assert parsed.user_id == "alice"

    @pytest.mark.parametrize("raw", ["just-a-random-string", "", "   "], ids=["plain", "empty", "whitespace"])
    def test_parse_plain_string_returns_none(self, raw: str) -> None:
        assert parse_token_string(raw) is None
