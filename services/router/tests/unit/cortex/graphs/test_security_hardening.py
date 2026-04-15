"""Security Hardening Tests — Phase 5 boundary enforcement.

Tests that verify:
- No str(e) leak in error messages (F3, F4)
- Pydantic Literal constraints on string configs (F6, F7)
- Language tool has proper scope enforcement (F10)
- Platform executor sanitizes error details (F3)
- ContextUnit logger used everywhere (F1, F2)
"""

from __future__ import annotations

import pytest
from pydantic import BaseModel, ValidationError

# ── F3: platform.py must NOT leak exception details ─────────────────


class TestPlatformExecutorErrorSanitization:
    """make_platform_node error messages must not contain raw exception text."""

    @pytest.mark.asyncio
    async def test_execution_error_does_not_leak_internals(self):
        """If underlying tool raises ValueError('SECRET_DB_URL=xxx'),
        the PlatformServiceError message must NOT contain that string."""

        from contextunity.core.exceptions import PlatformServiceError

        from contextunity.router.cortex.graphs.compiler.node_executors.platform import (
            make_platform_node,
        )
        from contextunity.router.cortex.graphs.compiler.platform_registry import (
            PlatformToolRegistry,
        )

        # Create a tool that leaks secrets via exception
        secret_msg = "connection failed: postgres://admin:s3cret@db:5432/prod"

        async def leaky_executor(state, config):
            raise ValueError(secret_msg)

        registry = PlatformToolRegistry()
        registry.register(
            binding="brain_test_leak",
            executor=leaky_executor,
            config_schema=_MinimalConfig,
            required_scopes=[],
        )

        node_spec = {
            "name": "test_node",
            "tool_binding": "brain_test_leak",
            "config": {},
        }
        node_fn = make_platform_node(node_spec, {})

        # Mock token with empty perms (no scopes required)
        state = {"__token__": _make_token([])}

        with pytest.raises(PlatformServiceError) as exc_info:
            # Patch registry lookup
            import contextunity.router.cortex.graphs.compiler.node_executors.platform as mod

            original = mod._get_platform_registry
            mod._get_platform_registry = lambda: registry
            try:
                await node_fn(state)
            finally:
                mod._get_platform_registry = original

        # The error message must NOT contain the secret
        assert secret_msg not in str(exc_info.value)
        assert "s3cret" not in str(exc_info.value)


# ── F4: registry validate_config must NOT leak Pydantic details ─────


class TestRegistryErrorSanitization:
    """validate_config error messages must sanitize Pydantic internals."""

    def test_config_validation_error_sanitized(self):
        """Pydantic field details should not appear in PlatformServiceError message."""
        from contextunity.core.exceptions import PlatformServiceError

        from contextunity.router.cortex.graphs.compiler.platform_registry import (
            PlatformToolRegistry,
        )

        registry = PlatformToolRegistry()
        registry.register(
            binding="brain_test_val",
            executor=_noop_executor,
            config_schema=_StrictConfig,
            required_scopes=[],
        )

        with pytest.raises(PlatformServiceError) as exc_info:
            registry.validate_config("brain_test_val", {"evil_field": "injected"})

        # Must NOT contain full Pydantic error dump with field names
        msg = str(exc_info.value)
        assert "evil_field" not in msg


# ── F6: SqlVisualizerConfig.default_format must use Literal ─────────


class TestSqlVisualizerConfigLiteral:
    """default_format must be constrained to known values."""

    def test_valid_formats_accepted(self):
        from contextunity.router.cortex.graphs.compiler.platform_tools.router_sql import (
            SqlVisualizerConfig,
        )

        for fmt in ("table", "chart", "markdown"):
            cfg = SqlVisualizerConfig(default_format=fmt)
            assert cfg.default_format == fmt

    def test_invalid_format_rejected(self):
        from contextunity.router.cortex.graphs.compiler.platform_tools.router_sql import (
            SqlVisualizerConfig,
        )

        with pytest.raises(ValidationError):
            SqlVisualizerConfig(default_format="executable_script")


# ── F7: LanguageToolConfig.language must use Literal ────────────────


class TestLanguageToolConfigLiteral:
    """language field must be constrained to supported languages."""

    def test_valid_languages_accepted(self):
        from contextunity.router.cortex.graphs.compiler.platform_tools.language import (
            LanguageToolConfig,
        )

        for lang in ("uk", "en", "de", "fr", "es"):
            cfg = LanguageToolConfig(language=lang)
            assert cfg.language == lang

    def test_invalid_language_rejected(self):
        from contextunity.router.cortex.graphs.compiler.platform_tools.language import (
            LanguageToolConfig,
        )

        with pytest.raises(ValidationError):
            LanguageToolConfig(language="../../etc/passwd")


# ── F10: language_tool must have router:execute scope ───────────────


class TestLanguageToolScopeEnforcement:
    """language_tool must enforce at least router:execute scope."""

    def test_language_tool_has_scope(self):
        from contextunity.router.cortex.graphs.compiler.platform_registry import (
            PlatformToolRegistry,
        )
        from contextunity.router.cortex.graphs.compiler.platform_tools.language import (
            register_language_tools,
        )

        registry = PlatformToolRegistry()
        register_language_tools(registry)

        reg = registry.get("language_tool")
        assert "router:execute" in reg.required_scopes, (
            "language_tool must require router:execute scope"
        )


# ── F1/F2: logger must be get_contextunit_logger ────────────────────


class TestLoggerCompliance:
    """All compiler modules must use get_contextunit_logger, not stdlib."""

    def test_platform_registry_uses_contextunit_logger(self):
        import contextunity.router.cortex.graphs.compiler.platform_registry as mod

        # Module-level logger must be ContextUnit logger (has trace_id support)
        assert hasattr(mod, "logger")
        # stdlib loggers are logging.Logger instances with no trace_id
        # ContextUnit loggers are wrapped — check the module import
        import inspect

        source = inspect.getsource(mod)
        assert "get_contextunit_logger" in source
        assert "import logging" not in source

    def test_platform_executor_uses_contextunit_logger(self):
        import inspect

        import contextunity.router.cortex.graphs.compiler.node_executors.platform as mod

        source = inspect.getsource(mod)
        assert "get_contextunit_logger" in source
        assert "import logging" not in source


# ── Helpers ─────────────────────────────────────────────────────────


class _MinimalConfig(BaseModel, frozen=True):
    model_config = {"extra": "forbid"}


class _StrictConfig(BaseModel, frozen=True):
    model_config = {"extra": "forbid"}
    value: int = 42


async def _noop_executor(state, config):
    return {}


class _FakeToken:
    def __init__(self, perms):
        self.permissions = perms


def _make_token(perms):
    return _FakeToken(perms)
