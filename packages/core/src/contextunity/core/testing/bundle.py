"""Registration bundle builder shared by platform and extension test suites."""

from __future__ import annotations

import copy
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from typing import Self

from contextunity.core.manifest.bundle_hash import compute_registration_bundle_hash
from contextunity.core.sdk.contextunit import ContextUnit
from contextunity.core.types import JsonDict, JsonValue, is_json_dict

DEFAULT_PROJECT_ID = "test-project"
DEFAULT_TENANT_ID = "tenant-1"
DEFAULT_GRAPH_KEY = "test_graph"


def _default_graphs(default_graph: JsonValue) -> JsonDict:
    graph_key = default_graph if isinstance(default_graph, str) else DEFAULT_GRAPH_KEY
    return {graph_key: {"builtin": "dispatcher", "router_callbacks": ["allowed_node"]}}


@dataclass(frozen=True)
class ManifestBundleBuilder:
    """Immutable fluent builder for valid Router registration bundles.

    Construction copies every input and ``build`` returns a copy, so later
    changes to caller-held values leave the builder and its content hash as built.
    """

    project_id: str = DEFAULT_PROJECT_ID
    allowed_tenants: tuple[str, ...] = (DEFAULT_TENANT_ID,)
    default_graph: JsonValue = DEFAULT_GRAPH_KEY
    include_default_graph: bool = True
    graphs: JsonDict | None = None
    policy: JsonDict = field(default_factory=dict)
    services: JsonDict | None = None
    extra_fields: JsonDict = field(default_factory=dict)

    def __post_init__(self) -> None:
        for name in ("allowed_tenants", "default_graph", "graphs", "policy", "services", "extra_fields"):
            object.__setattr__(self, name, copy.deepcopy(getattr(self, name)))

    def _graphs_copy(self) -> JsonDict:
        base = _default_graphs(self.default_graph) if self.graphs is None else self.graphs
        return copy.deepcopy(base)

    def with_project(self, project_id: str) -> Self:
        return replace(self, project_id=project_id)

    def with_tenants(self, *tenants: str) -> Self:
        return replace(self, allowed_tenants=tenants)

    def with_default_graph(self, default_graph: JsonValue) -> Self:
        return replace(self, default_graph=default_graph, include_default_graph=True)

    def without_default_graph(self) -> Self:
        return replace(self, include_default_graph=False)

    def with_graph(
        self,
        key: str,
        spec: JsonValue,
        *,
        set_default: bool = False,
        replace_graphs: bool = False,
    ) -> Self:
        graphs: JsonDict = {} if replace_graphs else self._graphs_copy()
        graphs[key] = spec
        if set_default:
            return replace(self, graphs=graphs, default_graph=key, include_default_graph=True)
        return replace(self, graphs=graphs)

    def with_graphs(self, graphs: JsonDict, *, default_graph: JsonValue | None = None) -> Self:
        if default_graph is not None:
            return replace(self, graphs=graphs, default_graph=default_graph, include_default_graph=True)
        return replace(self, graphs=graphs)

    def with_callbacks(self, graph_key: str, *callbacks: str) -> Self:
        graphs = self._graphs_copy()
        existing = graphs.get(graph_key)
        entry: JsonDict = dict(existing) if is_json_dict(existing) else {"builtin": "dispatcher"}
        entry["router_callbacks"] = list(callbacks)
        graphs[graph_key] = entry
        return replace(self, graphs=graphs)

    def with_federated_tools(
        self,
        graph_key: str,
        tools: Sequence[JsonDict],
        *,
        allowed_tools: Sequence[str] | None = None,
    ) -> Self:
        graphs = self._graphs_copy()
        existing = graphs.get(graph_key)
        entry: JsonDict = dict(existing) if is_json_dict(existing) else {"builtin": "dispatcher"}
        existing_config = entry.get("config")
        config: JsonDict = dict(existing_config) if is_json_dict(existing_config) else {}
        config["federated_tools"] = list(tools)
        entry["config"] = config
        graphs[graph_key] = entry
        policy = dict(self.policy)
        if allowed_tools is not None:
            policy["allowed_tools"] = list(allowed_tools)
        return replace(self, graphs=graphs, policy=policy)

    def with_services(self, services: JsonDict) -> Self:
        return replace(self, services=services)

    def with_extra_field(self, key: str, value: JsonValue) -> Self:
        return replace(self, extra_fields={**self.extra_fields, key: value})

    def build(self) -> JsonDict:
        bundle: JsonDict = {
            "project_id": self.project_id,
            "allowed_tenants": list(self.allowed_tenants),
            "graph": self._graphs_copy(),
            "policy": copy.deepcopy(self.policy),
        }
        if self.include_default_graph:
            bundle["default_graph"] = copy.deepcopy(self.default_graph)
        if self.services is not None:
            bundle["services"] = copy.deepcopy(self.services)
        for key, value in self.extra_fields.items():
            bundle[key] = copy.deepcopy(value)
        return bundle

    def content_hash(self) -> str:
        payload: dict[str, object] = dict(self.build())
        return compute_registration_bundle_hash(payload)

    def to_context_unit(self, *, provenance: Sequence[str] | None = None) -> ContextUnit:
        return ContextUnit(
            payload={"bundle": self.build()},
            provenance=list(provenance) if provenance is not None else ["inproc:register_manifest"],
        )
