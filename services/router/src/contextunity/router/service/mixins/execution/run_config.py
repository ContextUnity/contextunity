"""Manifest and request graph-run configuration helpers."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from langchain_core.callbacks.base import BaseCallbackHandler
    from langchain_core.runnables import RunnableConfig

from contextunity.core.types import is_object_dict

from contextunity.router.cortex.types import RegisteredProjectConfig
from contextunity.router.service.mixins.execution.types import GraphRunConfigInput, RunnableGraph


def _entry_max_retries(entry: dict[str, object]) -> int | None:
    """Read ``max_retries`` from top level, nested ``config``, or alpha8 ``runtime``."""
    from contextunity.router.cortex.compiler.types import coerce_manifest_int

    top_level = coerce_manifest_int(entry.get("max_retries"))
    if top_level is not None:
        return top_level
    nested = entry.get("config")
    if is_object_dict(nested):
        nested_retries = coerce_manifest_int(nested.get("max_retries"))
        if nested_retries is not None:
            return nested_retries
    # Opaque alpha8 bag — ArtifactGenerator keeps max_retries out of typed config.
    runtime = entry.get("runtime")
    if is_object_dict(runtime):
        return coerce_manifest_int(runtime.get("max_retries"))
    return None


MAX_MANIFEST_RECURSION_LIMIT = 100


def resolve_recursion_limit(
    project_config: RegisteredProjectConfig | None,
    registry_graph_name: str,
    graph: RunnableGraph,
) -> int | None:
    """Derive a runtime ``recursion_limit`` from the manifest's ``config.max_retries``.

    A cyclic graph declares ``config.max_retries`` as its retry budget. LangGraph
    bounds cycles via ``recursion_limit`` (max super-steps) rather than a dedicated
    retry counter, so the declared budget must be projected onto the runtime limit.
    Without this, cyclic graphs run to LangGraph's default of 25 super-steps instead
    of terminating after ``max_retries + 1`` passes through the graph.

    The limit is ``(max_retries + 1) * node_count`` (plus a small buffer) so each
    node may execute up to ``max_retries + 1`` times. Returns ``None`` when no
    ``max_retries`` is declared, leaving LangGraph's default in force.
    """
    if not is_object_dict(project_config):
        return None
    graph_map = project_config.get("graph")
    if not is_object_dict(graph_map):
        return None
    # Registry names are ``project:<id>:<graph_key>``; entries key on ``<graph_key>``.
    graph_key = registry_graph_name.rsplit(":", 1)[-1]
    entry = graph_map.get(graph_key)
    if not is_object_dict(entry):
        candidates = [value for value in graph_map.values() if is_object_dict(value)]
        if len(candidates) != 1:
            return None
        entry = candidates[0]
    max_retries = _entry_max_retries(entry)
    if max_retries is None:
        return None
    raw_nodes = getattr(graph, "nodes", None)
    node_count = len(raw_nodes) if is_object_dict(raw_nodes) else 0
    node_count = max(node_count, 1)
    limit = (max_retries + 1) * node_count + 2
    return min(limit, MAX_MANIFEST_RECURSION_LIMIT)


def build_run_config(
    user_config: GraphRunConfigInput | None,
    callbacks: list[BaseCallbackHandler],
    *,
    default_recursion_limit: int | None = None,
) -> RunnableConfig:
    """Build a ``RunnableConfig`` from validated execution payload config and callbacks.

    ``default_recursion_limit`` (derived from the manifest's ``max_retries``) is
    the graph's upper bound. Caller-supplied ``recursion_limit`` may lower the
    limit for a request, but cannot raise it above the manifest budget.
    """
    cfg: RunnableConfig = {"callbacks": callbacks}
    if default_recursion_limit is not None:
        cfg["recursion_limit"] = default_recursion_limit
    if not user_config:
        return cfg
    if tags := user_config.get("tags"):
        cfg["tags"] = tags
    if run_name := user_config.get("run_name"):
        cfg["run_name"] = run_name
    if max_concurrency := user_config.get("max_concurrency"):
        cfg["max_concurrency"] = max_concurrency
    if recursion_limit := user_config.get("recursion_limit"):
        if default_recursion_limit is not None:
            cfg["recursion_limit"] = min(recursion_limit, default_recursion_limit)
        else:
            cfg["recursion_limit"] = recursion_limit
    if metadata := user_config.get("metadata"):
        cfg["metadata"] = dict(metadata)
    if configurable := user_config.get("configurable"):
        cfg["configurable"] = dict(configurable)
    return cfg


__all__ = ["MAX_MANIFEST_RECURSION_LIMIT", "build_run_config", "resolve_recursion_limit"]
