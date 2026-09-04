"""Removed-kwarg freeze and signing-factory architecture guards.

Static source scanners live under ``tests/contracts/test_architecture_*.py``.
HMAC roundtrip and malformed-token cases live in ``packages/core/tests/test_signing.py``.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.contract


class TestSigningModuleIntegrity:
    """Freeze removed signing/security surfaces and the no-Shield factory."""

    def test_get_signing_backend_requires_platform_secret_without_shield(self) -> None:
        """No-Shield factory raises when CU_PLATFORM_SECRET is empty."""
        from contextunity.core.exceptions import ConfigurationError
        from contextunity.core.signing import get_signing_backend, reset_signing_backend

        reset_signing_backend()
        with pytest.raises(ConfigurationError, match="CU_PLATFORM_SECRET"):
            get_signing_backend(project_id="test", project_secret="", platform_secret="")

    def test_get_signing_backend_requires_project_id(self) -> None:
        """Factory raises when no project_id and no cached backend."""
        from contextunity.core.exceptions import ConfigurationError
        from contextunity.core.signing import get_signing_backend, reset_signing_backend

        reset_signing_backend()
        with pytest.raises(ConfigurationError, match="signing backend"):
            get_signing_backend(project_id="", project_secret="secret")

    def test_get_signing_backend_hmac_mode(self) -> None:
        """Factory returns HmacBackend from the no-Shield platform root."""
        from contextunity.core.signing import HmacBackend, get_signing_backend, reset_signing_backend

        reset_signing_backend()
        backend = get_signing_backend(
            project_id="test",
            project_secret="",
            platform_secret="my-secret",
            shield_url="",
        )
        assert isinstance(backend, HmacBackend)
        reset_signing_backend()

    def test_get_signing_backend_caches(self) -> None:
        """Factory caches backend for subsequent calls."""
        from contextunity.core.signing import (
            HmacBackend,
            get_signing_backend,
            reset_signing_backend,
            set_signing_backend,
        )

        reset_signing_backend()
        backend = HmacBackend("cached-project", "cached-secret")
        set_signing_backend(backend)
        result = get_signing_backend()
        assert result is backend
        reset_signing_backend()

    def test_unsigned_backend_removed(self) -> None:
        """UnsignedBackend must NOT exist in signing module."""
        import contextunity.core.signing as signing_mod

        assert not hasattr(signing_mod, "UnsignedBackend"), (
            "UnsignedBackend is deprecated and must be removed. Security is always enforced."
        )

    def test_enforcement_mode_removed(self) -> None:
        """EnforcementMode must NOT exist in security module."""
        import contextunity.core.security.interceptors as interceptors_mod

        assert not hasattr(interceptors_mod, "EnforcementMode"), (
            "EnforcementMode is deprecated. Security is always enforced."
        )

    def test_signed_payload_serialize_format(self) -> None:
        """SignedPayload.serialize() produces kid.payload.signature format."""
        from contextunity.core.signing import SignedPayload

        signed = SignedPayload(payload="abc", signature="def", kid="key-1", algorithm="test")
        assert signed.serialize() == "key-1.abc.def"


class TestSharedSecurityConfig:
    """SharedSecurityConfig remains the single security config surface."""

    def test_shared_config_has_security(self) -> None:
        """SharedConfig.security is a SharedSecurityConfig."""
        from contextunity.core.config import SharedConfig, SharedSecurityConfig

        cfg = SharedConfig()
        assert isinstance(cfg.security, SharedSecurityConfig)

    def test_legacy_fields_removed(self) -> None:
        """SharedSecurityConfig must NOT have legacy fields."""
        from contextunity.core.config import SharedSecurityConfig

        cfg = SharedSecurityConfig()
        assert not hasattr(cfg, "enabled"), "enabled field is deprecated"
        assert not hasattr(cfg, "signing_backend"), "signing_backend field is deprecated"
        assert not hasattr(cfg, "shared_secret"), "shared_secret field is deprecated"
        assert not hasattr(cfg, "signing_key_id"), "signing_key_id field is deprecated"
        assert not hasattr(cfg, "private_key_path"), "private_key_path field is deprecated"
        assert not hasattr(cfg, "public_key_path"), "public_key_path field is deprecated"
        assert not hasattr(cfg, "kms_key_resource"), "kms_key_resource field is deprecated"
        assert not hasattr(cfg, "token_ttl_seconds"), "token_ttl_seconds field is deprecated"
        assert not hasattr(cfg, "token_issuer"), "token_issuer field is deprecated"
        retired_redis_key_field = "redis" + "_secret_key"
        assert not hasattr(cfg, retired_redis_key_field), "retired Redis project-secret field must stay removed"

    def test_signing_backend_type_removed(self) -> None:
        """SigningBackendType enum must NOT exist in config."""
        import contextunity.core.config as config_mod

        assert not hasattr(config_mod, "SigningBackendType"), (
            "SigningBackendType is deprecated. Security is driven by "
            "CU_PLATFORM_SECRET / CU_PROJECT_SECRET / CU_SHIELD_GRPC_URL environment variables."
        )
