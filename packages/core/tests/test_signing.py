"""HMAC and session signing backends."""

from __future__ import annotations

import base64

import pytest
from contextunity.core.config.models import SharedSecurityConfig
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.parsing import json_loads
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.types import GrpcMetadata
from contextunity.core.signing import HmacBackend
from contextunity.core.signing.service_auth import configure_service_signing_backend
from contextunity.core.token_utils import parse_token_string, serialize_token
from contextunity.core.tokens import ContextToken
from contextunity.core.types import is_json_dict, is_object_list

pytestmark = pytest.mark.unit

_AUTH = "authorization"
_PREFIX = "Bearer "
_SESSION_BEARER = "shield-session-token"
_ISSUED_BEARER = "shield-request-token"
_ISSUED_KID = "sample_project:session-001"
_ISSUED_EXPIRES = 9999999999.0


def _auth_header(metadata: GrpcMetadata) -> str:
    assert len(metadata) == 1
    entry = metadata[0]
    key = entry[0]
    value = entry[1]
    assert key == _AUTH
    assert isinstance(value, str)
    return value


def _json_object(raw: bytes) -> dict[str, object]:
    decoded = json_loads(raw)
    assert is_json_dict(decoded)
    return dict(decoded)


def _str_list(value: object) -> list[str]:
    assert is_object_list(value)
    items: list[str] = []
    index = 0
    while index < len(value):
        item: object = value[index]
        assert isinstance(item, str)
        items.append(item)
        index += 1
    return items


class TestHmacBackend:
    def test_verify_rejects_unexpected_kid(self) -> None:
        signing_backend = HmacBackend("proj-a", "shared-secret", kid="v2")
        assert signing_backend.active_kid == "proj-a:v2"
        wrong_backend = HmacBackend("proj-b", "shared-secret", kid="v2")
        token_str = serialize_token(ContextToken(token_id="t1", permissions=("brain:read",)), backend=signing_backend)
        assert wrong_backend.verify(token_str) is None


class TestSessionTokenBackend:
    def test_service_auth_shield_mode_rejects_missing_bootstrap_secret(self) -> None:
        with pytest.raises(ConfigurationError, match="CU_PROJECT_SECRET"):
            configure_service_signing_backend(
                SharedSecurityConfig(),
                project_id="sample_project",
                local_mode=False,
                shield_enabled=True,
                shield_url="shield:50054",
                service_name="worker",
                allowed_tenants=("sample_project",),
            )

    def test_hmac_backend_still_signs_request_token_for_open_source_mode(self) -> None:
        backend = HmacBackend("sample_project", "open-source-secret")
        token = ContextToken(
            token_id="sample_project-client-dev",
            user_id="dev",
            allowed_tenants=("sample_project",),
        )
        header = _auth_header(backend.create_grpc_metadata(token))
        assert header.startswith(_PREFIX)
        token_str = header[len(_PREFIX) :]
        parsed = parse_token_string(token_str)
        assert parsed is not None
        assert parsed.token_id == "sample_project-client-dev"
        assert backend.verify(token_str) is not None


class TestHmacGetAuthMetadata:
    def test_metadata_bootstrap_payload_complete(self) -> None:
        backend = HmacBackend("tenant_x", "secret-456")
        header = _auth_header(backend.get_auth_metadata())
        raw = backend.verify(header[len(_PREFIX) :])
        assert raw is not None
        data = _json_object(raw)
        assert data["user_id"] == "system"
        assert data["agent_id"] == "project:tenant_x"
        assert data.get("user_namespace", "default") == "default"
        assert "tenant_x" in _str_list(data["allowed_tenants"])
        permissions = _str_list(data["permissions"])
        assert Permissions.SHIELD_SESSION_TOKEN_ISSUE in permissions
        assert Permissions.SHIELD_PROJECT_KEY_ROTATE in permissions
        parsed = parse_token_string(header[len(_PREFIX) :])
        assert parsed is not None
        assert parsed.can_access_tenant("tenant_x")
        assert parsed.agent_id == "project:tenant_x"


class TestHmacCreateGrpcMetadata:
    @pytest.mark.parametrize(
        ("token", "expected_suffix"),
        [
            (_PREFIX + "already-prefixed", "already-prefixed"),
            ("raw_token_string", "raw_token_string"),
        ],
        ids=["passthrough", "prefix"],
    )
    def test_string_token_gets_bearer_prefix(self, token: str, expected_suffix: str) -> None:
        header = _auth_header(HmacBackend("proj", "secret").create_grpc_metadata(token))
        assert header == _PREFIX + expected_suffix

    def test_contexttoken_object_signed_and_serialized(self) -> None:
        backend = HmacBackend("proj", "secret")
        token = ContextToken(token_id="test_token", permissions=("brain:read",), allowed_tenants=("proj",))
        header = _auth_header(backend.create_grpc_metadata(token))
        parsed = parse_token_string(header[len(_PREFIX) :])
        assert parsed is not None
        assert parsed.token_id == "test_token"


class TestHmacVerifyEdgeCases:
    @pytest.mark.parametrize(
        "token_str",
        ["", "   ", "single_part", "two.parts", "kid.payload."],
        ids=["empty", "whitespace", "no-dots", "one-dot", "empty-sig"],
    )
    def test_malformed_input_returns_none(self, token_str: str) -> None:
        assert HmacBackend("proj", "secret").verify(token_str) is None

    def test_wrong_signature_returns_none(self) -> None:
        backend = HmacBackend("proj", "secret")
        token_str = serialize_token(ContextToken(token_id="test", permissions=("brain:read",)), backend=backend)
        parts = token_str.rsplit(".", 1)
        tampered = parts[0] + "." + base64.b64encode(b"fake_sig").decode()
        assert backend.verify(tampered) is None

    def test_constructor_rejects_empty_secret(self) -> None:
        with pytest.raises(ConfigurationError, match="project_secret"):
            HmacBackend("proj", "")

    def test_sign_verify_roundtrip(self) -> None:
        backend = HmacBackend("proj", "secret")
        payload = b'{"token_id": "test_roundtrip"}'
        result = backend.verify(backend.sign(payload).serialize())
        assert result == payload
