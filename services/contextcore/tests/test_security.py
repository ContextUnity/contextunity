"""Tests for contextcore.security module."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from contextcore.security import (
    GuardResult,
    SecurityConfig,
    SecurityGuard,
    get_security_guard,
    get_security_interceptors,
    reset_security_guard,
    shield_status,
)
from contextcore.tokens import ContextToken, TokenBuilder


class TestSecurityConfig:
    """SecurityConfig tests."""

    def test_defaults(self):
        config = SecurityConfig()
        assert config.security_enabled is False
        assert config.shield_enabled is True
        assert config.fail_open is False
        assert config.log_allowed is False
        assert "grpc.health.v1.Health" in config.skip_methods


class TestGuardResult:
    """GuardResult tests."""

    def test_allowed_by_default(self):
        result = GuardResult()
        assert result.allowed is True
        assert result.blocked is False
        assert result.reason == ""

    def test_blocked(self):
        result = GuardResult(allowed=False, reason="injection detected")
        assert result.blocked is True
        assert result.reason == "injection detected"


class TestSecurityGuard:
    """SecurityGuard tests."""

    def test_security_disabled_skips_validation(self):
        """When security_enabled=False, validate_token returns None."""
        guard = SecurityGuard(SecurityConfig(security_enabled=False))
        mock_context = MagicMock()
        token = guard.validate_token(mock_context)
        assert token is None
        mock_context.abort.assert_not_called()

    def test_validate_token_missing_required(self):
        """When token missing and require=True, abort is called."""
        guard = SecurityGuard(SecurityConfig(security_enabled=True))
        mock_context = MagicMock()
        # extract_token_from_grpc_metadata returns None
        with patch(
            "contextcore.security.extract_token_from_grpc_metadata",
            return_value=None,
        ):
            guard.validate_token(mock_context, require=True)
        mock_context.abort.assert_called_once()

    def test_validate_token_missing_optional(self):
        """When token missing and require=False, returns None without abort."""
        guard = SecurityGuard(SecurityConfig(security_enabled=True))
        mock_context = MagicMock()
        with patch(
            "contextcore.security.extract_token_from_grpc_metadata",
            return_value=None,
        ):
            result = guard.validate_token(mock_context, require=False)
        assert result is None
        mock_context.abort.assert_not_called()

    def test_validate_expired_token(self):
        """Expired token triggers abort."""
        guard = SecurityGuard(SecurityConfig(security_enabled=True))
        mock_context = MagicMock()
        expired_token = MagicMock(spec=ContextToken)
        expired_token.is_expired.return_value = True
        with patch(
            "contextcore.security.extract_token_from_grpc_metadata",
            return_value=expired_token,
        ):
            guard.validate_token(mock_context)
        mock_context.abort.assert_called_once()

    def test_validate_valid_token(self):
        """Valid token is returned without abort."""
        guard = SecurityGuard(SecurityConfig(security_enabled=True))
        mock_context = MagicMock()
        valid_token = MagicMock(spec=ContextToken)
        valid_token.is_expired.return_value = False
        with patch(
            "contextcore.security.extract_token_from_grpc_metadata",
            return_value=valid_token,
        ):
            result = guard.validate_token(mock_context)
        assert result is valid_token
        mock_context.abort.assert_not_called()

    def test_shield_not_active_without_package(self):
        """Shield is not active when contextshield is not installed."""
        with patch("contextcore.security._SHIELD_AVAILABLE", False):
            guard = SecurityGuard(SecurityConfig(shield_enabled=True))
            assert guard.shield_active is False

    @pytest.mark.asyncio
    async def test_check_input_no_shield(self):
        """check_input returns allowed when no Shield."""
        with patch("contextcore.security._SHIELD_AVAILABLE", False):
            guard = SecurityGuard(SecurityConfig(shield_enabled=True))
            result = await guard.check_input("test input")
            assert result.allowed is True
            assert result.shield_active is False


class TestSingleton:
    """Singleton factory tests."""

    def setup_method(self):
        reset_security_guard()

    def teardown_method(self):
        reset_security_guard()

    def test_singleton_created(self):
        guard = get_security_guard()
        guard2 = get_security_guard()
        assert guard is guard2

    def test_reset(self):
        g1 = get_security_guard()
        reset_security_guard()
        g2 = get_security_guard()
        assert g1 is not g2


class TestInterceptors:
    """Interceptor factory tests."""

    def test_no_interceptors_when_disabled(self):
        interceptors = get_security_interceptors(SecurityConfig(security_enabled=False))
        assert interceptors == []

    def test_interceptors_when_enabled(self):
        interceptors = get_security_interceptors(SecurityConfig(security_enabled=True))
        assert len(interceptors) == 1


class TestShieldStatus:
    """shield_status() tests."""

    def setup_method(self):
        reset_security_guard()

    def teardown_method(self):
        reset_security_guard()

    def test_status_dict(self):
        status = shield_status()
        assert "shield_installed" in status
        assert "shield_active" in status
        assert "security_enabled" in status
        assert "fail_open" in status
