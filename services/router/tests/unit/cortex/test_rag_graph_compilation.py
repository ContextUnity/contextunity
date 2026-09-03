"""End-to-end compilation tests for the retrieval_augmented template.

Verifies that the universal RAG graph compiles into a working
LangGraph StateGraph with expected topology.
"""

import pytest

from contextunity.router.core.registry import Registry
from contextunity.router.cortex.compiler.builder import build_from_template
from contextunity.router.cortex.types import RunnableGraphFactory
from contextunity.router.service import graph_registration
from contextunity.router.service.graph_registration_runtime import RegisteredGraphFactory
from contextunity.router.service.payloads import GraphEntry


@pytest.fixture
def graph_registry(monkeypatch: pytest.MonkeyPatch) -> Registry[RunnableGraphFactory]:
    """Install an isolated registry at the public graph-registration boundary."""
    from contextunity.router.core import registry

    isolated_registry: Registry[RunnableGraphFactory] = Registry(name="test-graphs")
    monkeypatch.setattr(registry, "graph_registry", isolated_registry)
    return isolated_registry


class TestRetrievalAugmentedCompilation:
    """E2E: retrieval_augmented template compiles to a valid graph."""

    def test_compiled_graph_has_expected_nodes(self):
        """Compiled graph contains exactly the declared retrieval template nodes."""
        graph = build_from_template("retrieval_augmented")
        assert set(graph.nodes) == {
            "extract_query",
            "detect_intent",
            "retrieve",
            "ground",
            "generate",
            "suggest",
            "plan",
            "execute_sql",
            "verify",
            "visualize",
            "reflect",
            "format_output",
            "web_search",
            "synthesizer",
            "no_results",
        }

    def test_compiled_graph_preserves_declared_conditional_routes(self):
        """Intent and SQL routers retain their declared conditional targets."""
        graph = build_from_template("retrieval_augmented")
        intent_branches = tuple(graph.branches["detect_intent"].values())
        plan_branches = tuple(graph.branches["plan"].values())
        execute_branches = tuple(graph.branches["execute_sql"].values())
        verify_branches = tuple(graph.branches["verify"].values())
        web_branches = tuple(graph.branches["web_search"].values())

        assert len(intent_branches) == 1
        assert intent_branches[0].ends == {
            "vector": "retrieve",
            "sql": "plan",
            "web": "web_search",
            "retrieve": "retrieve",
            "ground": "ground",
            "skip_retrieve": "generate",
            "no_results": "no_results",
            "sql_analytics": "plan",
        }
        assert len(plan_branches) == 1
        assert plan_branches[0].ends == {
            "execute": "execute_sql",
            "error": "reflect",
        }
        assert len(execute_branches) == 1
        assert execute_branches[0].ends == {
            "verify": "verify",
            "retry": "plan",
            "error": "reflect",
        }
        assert len(verify_branches) == 1
        assert verify_branches[0].ends == {
            "visualize": "visualize",
            "retry": "plan",
        }
        assert len(web_branches) == 1
        assert web_branches[0].ends == {
            "synthesize": "synthesizer",
            "reflect": "reflect",
            "format": "format_output",
            "generate": "generate",
        }

    def test_registers_vector_only_template_without_sql_tool(
        self,
        graph_registry: Registry[RunnableGraphFactory],
    ) -> None:
        """A vector-only manifest registers without the SQL federated tool."""
        graph = GraphEntry.model_validate(
            {
                "name": "vector_only",
                "template": "yaml:retrieval_augmented",
                "config": {
                    "data_sources": [
                        {"binding": "brain_knowledge", "type": "vector"},
                    ],
                },
            }
        )

        registered_name = graph_registration.register_graph_for_project(
            "test_project",
            graph,
            available_tools=set(),
        )

        factory = graph_registry.get(registered_name)
        assert isinstance(factory, RegisteredGraphFactory)
        assert factory.build() is not None


class TestRetrievalAugmentedRegistration:
    """Integration: template compiles through the registration path."""

    def test_build_from_template_returns_state_graph(self):
        """build_from_template returns an uncompiled StateGraph."""
        graph = build_from_template("retrieval_augmented")
        # StateGraph has .compile() method; compiled graph has .invoke()
        assert hasattr(graph, "compile")
        assert graph.nodes


pytestmark = pytest.mark.ordinary
