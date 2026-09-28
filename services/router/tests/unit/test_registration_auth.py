"""Behavioral tests for registration_auth token extraction and verification.

Tests cover:
  - Bearer token extraction from gRPC metadata
  - Missing/empty authorization header handling
  - Non-Bearer authorization header handling
  - Token structure validation (composite kid wire format)
  - Project ID mismatch detection
"""

from __future__ import annotations

import time
from collections.abc import Mapping

import pytest
from contextunity.core.exceptions import SecurityError
from fakeredis import FakeAsyncRedis
from grpc.aio import Metadata
from unit.runtime_evidence_server_support import RuntimeEvidenceContext

from contextunity.router.service.registration_auth import (
    build_registration_verifier,
    extract_registration_token_string,
    get_verified_registration_auth_context,
)

# ── Fake gRPC Context ────────────────────────────────────────────────────


def _make_grpc_context(metadata: Mapping[str, str] | None = None) -> RuntimeEvidenceContext:
    """Create the supported typed Router gRPC context."""
    return RuntimeEvidenceContext(Metadata(*(metadata or {}).items()))


# ── 1. Token Extraction ──────────────────────────────────────────────────


class TestExtractRegistrationToken:
    """Tests for extract_registration_token_string."""

    def test_extracts_bearer_token(self):
        """Standard 'Bearer <token>' header is extracted correctly."""
        ctx = _make_grpc_context({"authorization": "Bearer abc123.payload.sig"})
        result = extract_registration_token_string(ctx)
        assert result == "abc123.payload.sig"

    def test_missing_auth_header_returns_empty(self):
        """No authorization header returns empty string.

        Kills mutant: return "" → return "XXXX"
        """
        ctx = _make_grpc_context({})
        result = extract_registration_token_string(ctx)
        assert result == ""

    def test_bearer_case_sensitive(self):
        """'bearer' (lowercase) does NOT match — must be 'Bearer '."""
        ctx = _make_grpc_context({"authorization": "bearer lowercase-token"})
        result = extract_registration_token_string(ctx)
        assert result == ""


# ── 2. Token Structure Validation ─────────────────────────────────────────


class TestBuildRegistrationVerifier:
    """Tests for build_registration_verifier structure validation."""

    @pytest.mark.asyncio
    async def test_rejects_too_few_parts(self):
        """Token with <3 dot-separated parts raises SecurityError.

        Kills mutant: .rsplit(".", 2) → .rsplit(".")
        """
        with pytest.raises(SecurityError):
            await build_registration_verifier(
                token_str="only-two.parts",
                project_id="test-project",
                shield_enabled=False,
            )

    @pytest.mark.asyncio
    async def test_rejects_no_colon_in_kid(self):
        """KID without ':' separator raises SecurityError (not composite format)."""
        with pytest.raises(SecurityError):
            await build_registration_verifier(
                token_str="nokidcolon.payload.signature",
                project_id="test-project",
                shield_enabled=False,
            )

    @pytest.mark.asyncio
    async def test_rejects_project_mismatch(self):
        """Token with mismatched project_id raises SecurityError."""
        with pytest.raises(SecurityError, match="mismatch"):
            await build_registration_verifier(
                token_str="wrong-project:v1.payload.signature",
                project_id="expected-project",
                shield_enabled=False,
            )

    @pytest.mark.asyncio
    async def test_single_part_rejected(self):
        """Single token string without any dots raises SecurityError."""
        with pytest.raises(SecurityError):
            await build_registration_verifier(
                token_str="nodots",
                project_id="test-project",
                shield_enabled=False,
            )

    @pytest.mark.asyncio
    async def test_hmac_without_platform_secret_fails_closed(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """HMAC registration must fail closed when CU_PLATFORM_SECRET is unavailable."""
        from contextunity.core.config import get_core_config

        monkeypatch.setattr(get_core_config().security, "platform_secret", "")
        monkeypatch.setattr(get_core_config().security, "project_secret", "")

        with pytest.raises(SecurityError, match="platform HMAC secret"):
            await build_registration_verifier(
                token_str="test-project:hmac-001.payload.signature",
                project_id="test-project",
                shield_enabled=False,
            )

    @pytest.mark.asyncio
    async def test_hmac_rejected_when_manifest_enables_shield(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from contextunity.core.config import get_core_config

        monkeypatch.setattr(get_core_config().security, "project_secret", "bootstrap")
        with pytest.raises(SecurityError, match="not admitted"):
            await build_registration_verifier(
                token_str="test-project:hmac-001.payload.signature",
                project_id="test-project",
                shield_enabled=True,
            )

    @pytest.mark.asyncio
    async def test_session_rejected_when_manifest_disables_shield(self) -> None:
        with pytest.raises(SecurityError, match="disables Shield"):
            await build_registration_verifier(
                token_str="test-project:session-001.payload.signature",
                project_id="test-project",
                shield_enabled=False,
            )


class TestVerifiedRegistrationBinding:
    @pytest.mark.asyncio
    async def test_exact_signed_project_binding_reaches_auth_context(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from contextunity.core.config import get_core_config
        from contextunity.core.signing import HmacBackend
        from contextunity.core.token_utils import serialize_token
        from contextunity.core.tokens import ContextToken, ProjectBound

        secret = "registration-platform-secret"
        config = get_core_config()
        monkeypatch.setattr(config.security, "platform_secret", secret)
        monkeypatch.setattr(config.security, "project_secret", "")
        backend = HmacBackend("test-project", secret)
        raw = serialize_token(
            ContextToken(
                token_id="registration",
                project_binding=ProjectBound("test-project"),
                permissions=("tools:register:test-project",),
            ),
            backend=backend,
        )

        auth = await get_verified_registration_auth_context(
            _make_grpc_context({"authorization": f"Bearer {raw}"}),
            project_id="test-project",
            shield_enabled=False,
        )

        assert auth.project_binding == ProjectBound("test-project")
        assert auth.project_id == "test-project"

    @pytest.mark.asyncio
    async def test_platform_binding_rejects_project_registration_even_for_admin(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from contextunity.core.config import get_core_config
        from contextunity.core.signing import HmacBackend
        from contextunity.core.token_utils import serialize_token
        from contextunity.core.tokens import ContextToken, PlatformBound

        secret = "registration-platform-secret"
        config = get_core_config()
        monkeypatch.setattr(config.security, "platform_secret", secret)
        monkeypatch.setattr(config.security, "project_secret", "")
        raw = serialize_token(
            ContextToken(
                token_id="platform-admin",
                project_binding=PlatformBound(),
                permissions=("admin:all",),
            ),
            backend=HmacBackend("test-project", secret),
        )

        with pytest.raises(SecurityError, match="binding"):
            await get_verified_registration_auth_context(
                _make_grpc_context({"authorization": f"Bearer {raw}"}),
                project_id="test-project",
                shield_enabled=False,
            )

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("token_id", "revocation_id", "issued_at"),
        [
            pytest.param(
                "session:test-project:100",
                "session:test-project:revoked",
                time.time(),
                id="explicit-session-revocation",
            ),
            pytest.param(
                "session:test-project:100",
                None,
                time.time() - 60,
                id="project-epoch-revocation",
            ),
        ],
    )
    async def test_revocable_registration_session_is_denied_before_manifest_admission(
        self,
        monkeypatch: pytest.MonkeyPatch,
        token_id: str,
        revocation_id: str | None,
        issued_at: float,
    ) -> None:
        """Reject each shared-revocation denial after signature and project binding."""
        from contextunity.core.config import get_core_config
        from contextunity.core.signing import HmacBackend
        from contextunity.core.token_utils import serialize_token
        from contextunity.core.tokens import ContextToken, ProjectBound

        secret = "registration-platform-secret"
        config = get_core_config()
        monkeypatch.setattr(config.security, "platform_secret", secret)
        monkeypatch.setattr(config.security, "project_secret", "")

        redis_backend = FakeAsyncRedis(decode_responses=True)

        def fake_redis_from_url(*_args: object, **_kwargs: object) -> FakeAsyncRedis:
            return redis_backend

        monkeypatch.setattr("redis.asyncio.from_url", fake_redis_from_url)
        monkeypatch.setattr(config.redis, "enabled", True)
        monkeypatch.setattr(config.redis, "url", "redis://isolated-registration-test/0")
        if revocation_id is not None:
            await redis_backend.set(f"contextunity:revoked:{revocation_id}", "revoked")
        else:
            await redis_backend.set("contextunity:epoch:test-project", repr(issued_at + 1))
        raw = serialize_token(
            ContextToken(
                token_id=token_id,
                project_binding=ProjectBound("test-project"),
                permissions=("tools:register:test-project",),
                allowed_tenants=("test-project",),
                revocation_id=revocation_id,
                iat=issued_at,
            ),
            backend=HmacBackend("test-project", secret),
        )

        with pytest.raises(SecurityError, match="revoked"):
            await get_verified_registration_auth_context(
                _make_grpc_context({"authorization": f"Bearer {raw}"}),
                project_id="test-project",
                shield_enabled=False,
            )

    @pytest.mark.asyncio
    async def test_registration_denies_when_shared_revocation_backend_fails(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Fail closed when the shared revocation backend cannot be consulted."""
        from contextunity.core.config import get_core_config
        from contextunity.core.signing import HmacBackend
        from contextunity.core.token_utils import serialize_token
        from contextunity.core.tokens import ContextToken, ProjectBound

        secret = "registration-platform-secret"
        config = get_core_config()
        monkeypatch.setattr(config.security, "platform_secret", secret)
        monkeypatch.setattr(config.security, "project_secret", "")

        def fail_redis_construction(*_args: object, **_kwargs: object) -> FakeAsyncRedis:
            raise ConnectionError("isolated revocation backend unavailable")

        monkeypatch.setattr("redis.asyncio.from_url", fail_redis_construction)
        monkeypatch.setattr(config.redis, "enabled", True)
        monkeypatch.setattr(config.redis, "url", "redis://isolated-registration-test/0")
        raw = serialize_token(
            ContextToken(
                token_id="session:test-project:100",
                project_binding=ProjectBound("test-project"),
                permissions=("tools:register:test-project",),
                allowed_tenants=("test-project",),
                revocation_id="session:test-project:backend-failure",
                iat=time.time(),
            ),
            backend=HmacBackend("test-project", secret),
        )

        with pytest.raises(SecurityError, match="revocation"):
            await get_verified_registration_auth_context(
                _make_grpc_context({"authorization": f"Bearer {raw}"}),
                project_id="test-project",
                shield_enabled=False,
            )


pytestmark = pytest.mark.ordinary
