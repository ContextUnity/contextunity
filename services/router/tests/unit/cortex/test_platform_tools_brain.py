"""Public Brain platform-tool configuration contracts.

Runtime behavior is proven through the compiled Router node and grpc.aio Brain
service in ``tests/integration_inproc``.  This owner file keeps only schema
contracts that do not cross that boundary.
"""

from __future__ import annotations

import pytest

from contextunity.router.cortex.compiler.platform_tools.brain.schemas import (
    BrainBlackboardReadConfig,
    BrainBlackboardWriteConfig,
    BrainSearchConfig,
)


class TestBrainToolConfigs:
    """Brain platform-tool schemas reject malformed tool configuration."""

    def test_search_config_defaults(self) -> None:
        config = BrainSearchConfig()

        assert config.top_k == 10
        assert config.collection == "default"

    def test_blackboard_write_config_requires_scope(self) -> None:
        config = BrainBlackboardWriteConfig(scope_path="test.path")

        assert config.scope_path == "test.path"
        assert config.ttl_seconds is None

    def test_blackboard_read_config_requires_ids(self) -> None:
        with pytest.raises(ValueError):
            BrainBlackboardReadConfig.model_validate({})


def test_brain_search_exact_scope_uses_canonical_absent_depth() -> None:
    assert BrainSearchConfig(scope_match="exact").max_depth is None
    with pytest.raises(ValueError, match="exact SearchScope forbids max_depth"):
        BrainSearchConfig(scope_match="exact", max_depth=0)
    with pytest.raises(ValueError, match="exact SearchScope forbids max_depth"):
        BrainSearchConfig(scope_match="exact", max_depth=1)


pytestmark = pytest.mark.ordinary
