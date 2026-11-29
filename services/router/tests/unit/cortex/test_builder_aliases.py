"""Tests for Phase 6.8 template aliasing."""

import pytest

from contextunity.router.cortex.compiler.builder import build_from_template


def test_alias_sql_analytics_purged():
    """sql_analytics alias must be purged from build_from_template (INV-ROUTER-KERNEL-PURITY)."""
    from contextunity.core.exceptions import ConfigurationError

    with pytest.raises(ConfigurationError):
        build_from_template("sql_analytics")


def test_alias_rag_retrieval_purged():
    """rag_retrieval alias must be purged from build_from_template (INV-ROUTER-KERNEL-PURITY)."""
    from contextunity.core.exceptions import ConfigurationError

    with pytest.raises(ConfigurationError):
        build_from_template("rag_retrieval")


pytestmark = pytest.mark.ordinary
