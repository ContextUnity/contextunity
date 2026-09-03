"""Test builder integration with template system (Phase 4.C).

RED phase: Tests for template-based graph compilation and _trace node injection.
"""

import pytest
from contextunity.core.exceptions import ConfigurationError

from contextunity.router.cortex.compiler.builder import build_from_template
from contextunity.router.cortex.compiler.template_overrides import TemplateBuildOverrideInputs
from contextunity.router.cortex.compiler.types import ProjectManifest


class TestTemplateBuilderIntegration:
    """build_local_graph() accepts template: key."""

    def _build_from_template(
        self,
        template_name: str,
        overrides: TemplateBuildOverrideInputs | None = None,
        config: ProjectManifest | None = None,
    ) -> object:
        return build_from_template(
            template_name=template_name,
            overrides=overrides or {},
            config=config or {},
        )

    def test_build_from_nonexistent_template_raises(self):
        """Missing template → ConfigurationError."""
        with pytest.raises(ConfigurationError, match="phantom_template"):
            self._build_from_template("phantom_template")

    def test_build_from_template_with_invalid_override_raises(self):
        """Override for nonexistent node → ConfigurationError."""
        with pytest.raises(ConfigurationError, match="phantom_node"):
            self._build_from_template(
                "retrieval_augmented",
                overrides={"phantom_node": {"model": "bad"}},
                config={"services": {"brain": {"enabled": True}}},
            )


pytestmark = pytest.mark.ordinary
