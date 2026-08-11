"""Test retired compiler trace injection and prompt resolver.

Terminal evidence is owned by secured execution finalization, never a compiled
graph node. Prompt resolution retains the ctx_ prefix convention.
"""

import pytest
from contextunity.core.exceptions import ConfigurationError


class TestTraceInjection:
    """The compiler exposes no terminal trace writer."""

    def test_trace_injection_api_is_retired(self):
        from contextunity.router.cortex.compiler import trace_injection

        assert not hasattr(trace_injection, "inject_trace_node")

    def test_deprecated_trace_binding_is_not_a_second_persistence_owner(self):
        """Terminal trace persistence remains owned only by the runtime finalizer."""
        from contextunity.router.cortex.compiler.node_executors.platform import (
            _get_platform_registry,
        )

        assert not _get_platform_registry().has("brain_log_execution_trace")


# ── 4.18-4.20: Prompt Resolver ────────────────────────────────────


class TestPromptResolver:
    """resolve_prompt_ref() loads prompt text and applies ctx_ parameters."""

    def test_resolve_known_prompt_returns_string(self):
        """4.18: resolve_prompt_ref('rag_intent') → non-empty prompt string."""
        from contextunity.router.cortex.compiler.prompt_resolver import (
            resolve_prompt_ref,
        )

        result = resolve_prompt_ref("rag_intent")
        assert isinstance(result, str)
        assert len(result) > 0

    def test_resolve_missing_prompt_raises(self):
        """4.20a: Missing prompt_ref → ConfigurationError."""
        from contextunity.router.cortex.compiler.prompt_resolver import (
            resolve_prompt_ref,
        )

        with pytest.raises(ConfigurationError, match="not_a_real_prompt"):
            resolve_prompt_ref("not_a_real_prompt")

    def test_resolve_with_ctx_variables(self):
        """4.19: ctx_ variables are substituted in prompt text."""
        from contextunity.router.cortex.compiler.prompt_resolver import (
            register_prompt,
            resolve_prompt_ref,
        )

        register_prompt(
            "test_parametric",
            "Hello {ctx_user_name}, your query is: {ctx_query}",
        )
        result = resolve_prompt_ref(
            "test_parametric",
            ctx_vars={"ctx_user_name": "Alice", "ctx_query": "weather"},
        )
        assert "Alice" in result
        assert "weather" in result

    def test_resolve_rejects_non_ctx_variables(self):
        """4.20b: Variables without ctx_ prefix → ConfigurationError."""
        from contextunity.router.cortex.compiler.prompt_resolver import (
            register_prompt,
            resolve_prompt_ref,
        )

        register_prompt("test_unsafe_var", "Secret: {password}")
        with pytest.raises(ConfigurationError, match="password"):
            resolve_prompt_ref("test_unsafe_var")

    def test_resolve_missing_ctx_variable_raises(self):
        """Required ctx_ variable not provided → ConfigurationError."""
        from contextunity.router.cortex.compiler.prompt_resolver import (
            register_prompt,
            resolve_prompt_ref,
        )

        register_prompt("test_missing_ctx", "Hello {ctx_name}")
        with pytest.raises(ConfigurationError, match="ctx_name"):
            resolve_prompt_ref("test_missing_ctx", ctx_vars={})
