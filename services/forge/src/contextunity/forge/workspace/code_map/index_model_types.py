"""Code Map source-inventory and extracted-fact value models."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from .index_types import JsonValue, empty_json_object


@dataclass(frozen=True)
class SourceInventory:
    """Deterministic source paths plus bounded discovery-quality counters."""

    paths: tuple[Path, ...]
    excluded_files: int
    pruned_directories: int


@dataclass(frozen=True)
class Node:
    id: str
    kind: str
    name: str
    qualname: str
    path: str
    line: int = 1
    is_test: bool = False
    language: str = "unknown"
    generated: bool = False
    details: Mapping[str, JsonValue] = field(default_factory=empty_json_object)
    end_line: int | None = None


@dataclass(frozen=True)
class Edge:
    src: str
    dst: str
    kind: str
    path: str
    line: int
    evidence: str
    confidence: str = "exact"
    occurrence_count: int = field(default=1, compare=False)


class Facts:
    def __init__(self) -> None:
        self.nodes: dict[str, Node] = {}
        # Storage collapses semantic relations later; retain every extracted occurrence
        # here so the persisted occurrence_count remains an honest source observation.
        self.edges: list[Edge] = []
        self.errors: list[tuple[str, int, str]] = []
        self.resolution_coverage: list[tuple[str, int, str, str, str]] = []
        self.search_content: dict[str, str] = {}

    def node(self, node: Node) -> None:
        self.nodes.setdefault(node.id, node)

    def edge(self, edge: Edge) -> None:
        if edge.src != edge.dst:
            self.edges.append(edge)

    def error(self, path: str, line: int, message: str) -> None:
        self.errors.append((path, line, message))

    def resolution(self, path: str, line: int, expression: str, status: str, evidence: str) -> None:
        self.resolution_coverage.append((path, line, expression, status, evidence))

    def searchable(self, node_id: str, content: str) -> None:
        self.search_content[node_id] = content


__all__ = ("Edge", "Facts", "Node", "SourceInventory")
