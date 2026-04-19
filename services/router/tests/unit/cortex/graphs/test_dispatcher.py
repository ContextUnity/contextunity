from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import pytest

from contextunity.router.cortex.graphs.dispatcher import build_graph


def _config():
    return SimpleNamespace(router=SimpleNamespace(override_path="", graph=""))


def test_build_graph_maps_matcher_alias_to_live_template():
    with (
        patch(
            "contextunity.router.cortex.graphs.dispatcher.get_core_config", return_value=_config()
        ),
        patch(
            "contextunity.router.cortex.graphs.dispatcher.graph_registry.has", return_value=False
        ),
        patch(
            "contextunity.router.cortex.graphs.compiler.builder.build_from_template",
            return_value="compiled-graph",
        ) as mock_build,
    ):
        graph = build_graph("matcher")

    assert graph == "compiled-graph"
    mock_build.assert_called_once_with("rlm_bulk_matcher")


def test_build_graph_rejects_removed_commerce_builtin():
    with (
        patch(
            "contextunity.router.cortex.graphs.dispatcher.get_core_config", return_value=_config()
        ),
        patch(
            "contextunity.router.cortex.graphs.dispatcher.graph_registry.has", return_value=False
        ),
    ):
        with pytest.raises(KeyError, match="commerce"):
            build_graph("commerce")
