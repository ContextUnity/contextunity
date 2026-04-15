"""RED phase: Tests for Shield, Zero, Worker, and Language platform tools.

Tests verify that all service tools are registered with correct
scopes and config schemas.
"""

from __future__ import annotations

from contextunity.router.cortex.graphs.compiler.platform_registry import (
    PlatformToolRegistry,
)

# ── Shield Tools ────────────────────────────────────────────────────


class TestShieldToolRegistration:
    """Verify Shield tools are registered with correct scopes."""

    def _registry(self):
        from contextunity.router.cortex.graphs.compiler.platform_tools.shield import (
            register_shield_tools,
        )

        registry = PlatformToolRegistry()
        register_shield_tools(registry)
        return registry

    def test_shield_scan_registered(self):
        reg = self._registry()
        assert reg.has("shield_scan")
        tool = reg.get("shield_scan")
        assert "shield:scan" in tool.required_scopes

    def test_shield_evaluate_policy_registered(self):
        reg = self._registry()
        assert reg.has("shield_evaluate_policy")
        tool = reg.get("shield_evaluate_policy")
        assert "shield:policy" in tool.required_scopes

    def test_shield_check_compliance_registered(self):
        reg = self._registry()
        assert reg.has("shield_check_compliance")

    def test_shield_record_audit_registered(self):
        reg = self._registry()
        assert reg.has("shield_record_audit")

    def test_shield_encrypt_registered(self):
        reg = self._registry()
        assert reg.has("shield_encrypt")

    def test_shield_decrypt_registered(self):
        reg = self._registry()
        assert reg.has("shield_decrypt")


# ── Zero Tools ──────────────────────────────────────────────────────


class TestZeroToolRegistration:
    """Verify Zero tools are registered with correct scopes."""

    def _registry(self):
        from contextunity.router.cortex.graphs.compiler.platform_tools.zero import (
            register_zero_tools,
        )

        registry = PlatformToolRegistry()
        register_zero_tools(registry)
        return registry

    def test_zero_anonymize_registered(self):
        reg = self._registry()
        assert reg.has("zero_anonymize")
        tool = reg.get("zero_anonymize")
        assert "zero:anonymize" in tool.required_scopes

    def test_zero_deanonymize_registered(self):
        reg = self._registry()
        assert reg.has("zero_deanonymize")

    def test_zero_scan_pii_registered(self):
        reg = self._registry()
        assert reg.has("zero_scan_pii")

    def test_zero_process_prompt_registered(self):
        reg = self._registry()
        assert reg.has("zero_process_prompt")


# ── Worker Tools ────────────────────────────────────────────────────


class TestWorkerToolRegistration:
    """Verify Worker tools are registered with correct scopes."""

    def _registry(self):
        from contextunity.router.cortex.graphs.compiler.platform_tools.worker import (
            register_worker_tools,
        )

        registry = PlatformToolRegistry()
        register_worker_tools(registry)
        return registry

    def test_worker_start_workflow_registered(self):
        reg = self._registry()
        assert reg.has("worker_start_workflow")
        tool = reg.get("worker_start_workflow")
        assert "worker:execute" in tool.required_scopes

    def test_worker_get_status_registered(self):
        reg = self._registry()
        assert reg.has("worker_get_status")

    def test_worker_execute_code_registered(self):
        reg = self._registry()
        assert reg.has("worker_execute_code")

    def test_worker_register_schedules_registered(self):
        reg = self._registry()
        assert reg.has("worker_register_schedules")


# ── Language Tool ───────────────────────────────────────────────────


class TestLanguageToolRegistration:
    """Verify language_tool is registered with no token scope."""

    def _registry(self):
        from contextunity.router.cortex.graphs.compiler.platform_tools.language import (
            register_language_tools,
        )

        registry = PlatformToolRegistry()
        register_language_tools(registry)
        return registry

    def test_language_tool_registered(self):
        reg = self._registry()
        assert reg.has("language_tool")
        tool = reg.get("language_tool")
        # Language tool is local but still requires execution scope
        assert tool.required_scopes == ["router:execute"]


# ── Config Validation ───────────────────────────────────────────────


class TestServiceToolConfigs:
    """Test config schemas for service tools."""

    def test_shield_scan_config_defaults(self):
        from contextunity.router.cortex.graphs.compiler.platform_tools.shield import (
            ShieldScanConfig,
        )

        config = ShieldScanConfig()
        assert isinstance(config.categories, list)

    def test_zero_anonymize_config(self):
        from contextunity.router.cortex.graphs.compiler.platform_tools.zero import (
            ZeroAnonymizeConfig,
        )

        config = ZeroAnonymizeConfig(entity_types=["EMAIL", "PHONE"])
        assert "EMAIL" in config.entity_types

    def test_worker_start_workflow_config(self):
        from contextunity.router.cortex.graphs.compiler.platform_tools.worker import (
            WorkerStartWorkflowConfig,
        )

        config = WorkerStartWorkflowConfig(workflow_type="synthesis")
        assert config.workflow_type == "synthesis"

    def test_language_tool_config(self):
        from contextunity.router.cortex.graphs.compiler.platform_tools.language import (
            LanguageToolConfig,
        )

        config = LanguageToolConfig(language="uk")
        assert config.language == "uk"
