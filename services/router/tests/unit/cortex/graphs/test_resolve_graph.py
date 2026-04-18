from contextunity.router.service.mixins.execution.helpers import resolve_graph


def test_resolve_graph_multi_graph():
    """8.11: resolve_graph handles multi-graph structure (dict of dicts)."""
    project_graphs = {
        "multi_project": {
            "default": "project:multi_project:matcher",
            "matcher": "project:multi_project:matcher",
            "gardener": "project:multi_project:gardener",
        }
    }

    from unittest.mock import MagicMock, patch

    with patch("contextunity.router.service.mixins.execution.helpers.graph_registry") as mock_reg:
        mock_reg.has.side_effect = lambda n: n.startswith("project:")
        mock_reg.get.return_value = lambda: MagicMock()

        # Implicit default
        name, graph = resolve_graph("multi_project", "multi_project", project_graphs)
        assert name == "project:multi_project:matcher"

        # Explicit routing
        name, graph = resolve_graph("multi_project:gardener", "multi_project", project_graphs)
        assert name == "project:multi_project:gardener"
