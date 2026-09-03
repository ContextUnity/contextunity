"""Public compiler and provenance contracts for bounded graph cycles."""

import pytest
from typing_extensions import TypedDict

from contextunity.router.core.exceptions import RouterGraphBuilderError
from contextunity.router.cortex.compiler.builder import build_local_graph
from contextunity.router.cortex.compiler.node_config import NodeConfig
from contextunity.router.cortex.compiler.provenance import (
    compute_provenance_hmac,
    verify_provenance_hmac,
)
from contextunity.router.cortex.compiler.types import (
    CompilerEdgeSpec,
    CompilerNodeSpec,
    ProjectManifest,
)


class ProvenanceInputs(TypedDict):
    graph_name: str
    node_names: list[str]
    tenant_id: str
    signing_key: str


def _cycle_nodes() -> list[CompilerNodeSpec]:
    return [
        {"name": "node_a", "type": "llm", "config": {}},
        {"name": "node_b", "type": "llm", "config": {}},
    ]


def _direct_cycle_edges() -> list[CompilerEdgeSpec]:
    return [
        {"from_node": "__start__", "to_node": "node_a"},
        {"from_node": "node_a", "to_node": "node_b"},
        {"from_node": "node_b", "to_node": "node_a"},
    ]


def _provenance_inputs() -> ProvenanceInputs:
    return {
        "graph_name": "project:test:graph",
        "node_names": ["node_a", "node_b"],
        "tenant_id": "tenant-a",
        "signing_key": "test-signing-key",
    }


def _provenance_signature(inputs: ProvenanceInputs) -> str:
    return compute_provenance_hmac(
        graph_name=inputs["graph_name"],
        node_names=inputs["node_names"],
        tenant_id=inputs["tenant_id"],
        signing_key=inputs["signing_key"],
    )


def _verify_provenance_signature(signature: str, inputs: ProvenanceInputs) -> bool:
    return verify_provenance_hmac(
        signature,
        graph_name=inputs["graph_name"],
        node_names=inputs["node_names"],
        tenant_id=inputs["tenant_id"],
        signing_key=inputs["signing_key"],
    )


def _manifest(max_retries: int) -> ProjectManifest:
    return {"max_retries": max_retries, "services": {}}


class TestCycleDetection:
    """The public compiler rejects only unbounded graph cycles."""

    def test_unbounded_cycle_is_rejected(self) -> None:
        with pytest.raises(RouterGraphBuilderError, match="cycle"):
            build_local_graph(
                _cycle_nodes(),
                _direct_cycle_edges(),
                {"services": {}},
                router_defaults=NodeConfig(),
            )

    @pytest.mark.parametrize(
        ("edges", "config"),
        [
            (
                [
                    {"from_node": "__start__", "to_node": "node_a"},
                    {"from_node": "node_a", "to_node": "node_b"},
                    {
                        "from_node": "node_b",
                        "condition_key": "needs_retry",
                        "condition_map": {"true": "node_a", "false": "__end__"},
                    },
                ],
                _manifest(2),
            ),
            (_direct_cycle_edges(), {"max_retries": 2.0, "services": {}}),
            (_direct_cycle_edges(), _manifest(0)),
        ],
        ids=["conditional", "whole-number-float", "zero"],
    )
    def test_bounded_cycles_are_accepted(
        self, edges: list[CompilerEdgeSpec], config: ProjectManifest
    ) -> None:
        build_local_graph(_cycle_nodes(), edges, config, router_defaults=NodeConfig())


class TestProvenanceHMAC:
    """Public provenance signatures bind canonical graph identity."""

    def test_provenance_hmac_is_deterministic(self) -> None:
        inputs = _provenance_inputs()
        signature = _provenance_signature(inputs)

        assert len(signature) == 64
        assert signature == signature.lower()
        assert all(character in "0123456789abcdef" for character in signature)
        assert signature == _provenance_signature(inputs)

    def test_provenance_hmac_includes_node_identity(self) -> None:
        inputs = _provenance_inputs()
        original = _provenance_signature(inputs)
        changed = _provenance_signature(
            {
                **inputs,
                "node_names": ["node_a", "node_c"],
            }
        )
        assert changed != original

    def test_provenance_hmac_canonicalizes_node_order(self) -> None:
        inputs = _provenance_inputs()
        reordered: ProvenanceInputs = {**inputs, "node_names": ["node_b", "node_a"]}
        assert _provenance_signature(inputs) == _provenance_signature(reordered)

    def test_provenance_hmac_verification_rejects_tampering(self) -> None:
        inputs = _provenance_inputs()
        signature = _provenance_signature(inputs)

        assert _verify_provenance_signature(signature, inputs)
        assert not _verify_provenance_signature(f"{signature}tampered", inputs)


pytestmark = pytest.mark.ordinary
