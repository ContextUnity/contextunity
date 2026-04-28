from __future__ import annotations

from unittest.mock import patch

from contextunity.core.permissions import Permissions
from contextunity.core.signing import HmacBackend, SessionTokenBackend
from contextunity.core.token_utils import parse_token_string, serialize_token
from contextunity.core.tokens import ContextToken


class TestHmacBackend:
    def test_bootstrap_metadata_is_project_scoped(self):
        backend = HmacBackend("tenant_a", "secret-123")

        metadata = dict(backend.get_auth_metadata())
        token = parse_token_string(metadata["authorization"][7:])

        assert token is not None
        assert token.can_access_tenant("tenant_a")
        assert Permissions.SHIELD_SESSION_TOKEN_ISSUE in token.permissions
        assert Permissions.SHIELD_PROJECT_KEY_ROTATE in token.permissions
        assert token.agent_id == "project:tenant_a"

    def test_verify_rejects_unexpected_kid(self):
        signing_backend = HmacBackend("proj-a", "shared-secret")
        wrong_backend = HmacBackend("proj-b", "shared-secret")
        token = ContextToken(token_id="t1", permissions=("brain:read",))

        token_str = serialize_token(token, backend=signing_backend)

        assert wrong_backend.verify(token_str) is None


class TestSessionTokenBackend:
    def test_create_grpc_metadata_uses_only_shield_session_token(self):
        backend = SessionTokenBackend(
            project_id="nszu",
            session_token="shield-session-token",
            kid="nszu:session-001",
            expires_at=9999999999,
            shield_url="localhost:50054",
            hmac_backend=HmacBackend("nszu", "bootstrap-secret"),
        )
        token = ContextToken(
            token_id="nszu-client-dev",
            user_id="dev",
            allowed_tenants=("nszu",),
        )

        with patch(
            "contextunity.core.signing._request_session_token",
            return_value=("shield-request-token", "nszu:session-001", 9999999999),
        ) as request_session_token:
            metadata = backend.create_grpc_metadata(token)

        assert metadata == [("authorization", "Bearer shield-request-token")]
        request_session_token.assert_called_once()
        assert request_session_token.call_args.kwargs["requested_token"] is token

    def test_hmac_backend_still_signs_request_token_for_open_source_mode(self):
        backend = HmacBackend("nszu", "open-source-secret")
        token = ContextToken(
            token_id="nszu-client-dev",
            user_id="dev",
            allowed_tenants=("nszu",),
        )

        metadata = backend.create_grpc_metadata(token)

        assert len(metadata) == 1
        assert metadata[0][0] == "authorization"
        assert metadata[0][1].startswith("Bearer ")
        token_str = metadata[0][1][7:]
        verified = parse_token_string(token_str)
        assert verified is not None
        assert verified.token_id == "nszu-client-dev"
        assert backend.verify(token_str) is not None
