"""ContextUnity Manifest — ArtifactGenerator.
Projection Layer Builder: transforms a validated ContextUnityProject
into runtime bundles for individual services (Router, Worker, etc.).
Lives in Core because:
  - Zero Router dependencies (only uses contextunity.core.manifest models)
  - Project needs to compile bundles locally
  - Router receives ready bundles — doesn't need to compile
Secret resolution is NOT done here — use ProjectBootstrapConfig.resolve_secrets()
and pass the result via resolved_secrets parameter.
"""

from __future__ import annotations

from typing import Any

from contextunity.core.logging import get_contextunit_logger

from .helpers import parse_tool_ref
from .models import ContextUnityProject

logger = get_contextunit_logger(__name__)


def _iter_bindings(value: str | list[str] | None):
    """iter bindings.

    Args:
        value (str | list[str] | None): The value to store or update.
    """
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for item in value:
            if isinstance(item, str):
                yield item


class ArtifactGenerator:
    """Compiles a ContextUnityProject manifest into service-specific bundles."""

    def __init__(self, project_manifest: ContextUnityProject):
        """Initialize the ArtifactGenerator with a validated ContextUnityProject manifest.

        Args:
            project_manifest (ContextUnityProject): The project manifest parameter.
        """
        self.manifest = project_manifest

    def generate_router_registration_bundle(
        self,
        resolved_secrets: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """Create the Router registration bundle.

        Compiles declarative per-node manifest data (model, prompt_ref,
        pii_masking) into the flat config dict that graph builders expect.

        Args:
            resolved_secrets: Pre-resolved {provider: api_key} from
                ProjectBootstrapConfig.resolve_secrets(). If provided,
                included in the bundle under "secrets" key.

        Returns:
            dict with keys: project_id, tenant_id, graph, policy[, secrets]
        """
        router = self.manifest.router
        if not router:
            return {}

        graphs_dict: dict[str, Any] = {}
        federated_tool_names: set[str] = set()
        for graph_key, graph_model in router.graph.items():
            graph_config = dict(graph_model.config or {})
            if graph_model.goal is not None:
                graph_config["goal"] = graph_model.goal
            if graph_model.persona is not None:
                graph_config["persona"] = graph_model.persona

            if graph_model.nodes:
                for node in graph_model.nodes:
                    node_name = node.name

                    # PII masking — if ANY node enables it, graph gets pii_masking=True
                    if node.pii_masking:
                        graph_config["pii_masking"] = True

                    # Tool binding for tool nodes. Bare bindings normalize to platform.
                    # Only explicit federated:* bindings become project BiDi tools.
                    if node.tool_binding:
                        for binding in _iter_bindings(node.tool_binding):
                            kind, tool_name = parse_tool_ref(binding)
                            if kind == "federated" and tool_name:
                                if "node_tool_bindings" not in graph_config:
                                    graph_config["node_tool_bindings"] = {}
                                if node_name not in graph_config["node_tool_bindings"]:
                                    graph_config["node_tool_bindings"][node_name] = {}
                                graph_config["node_tool_bindings"][node_name][tool_name] = "execute"
                                federated_tool_names.add(tool_name)

                    if node.tools:
                        for binding in node.tools:
                            kind, tool_name = parse_tool_ref(binding)
                            if kind == "federated" and tool_name:
                                federated_tool_names.add(tool_name)

            resolved_tools = graph_config.get("federated_tool_map")
            if isinstance(resolved_tools, dict):
                for tool_name in resolved_tools.values():
                    if isinstance(tool_name, str) and tool_name:
                        federated_tool_names.add(tool_name)

            # If no model_key set explicitly, use default from policy
            if "model_key" not in graph_config and router.policy and router.policy.models:
                graph_config["model_key"] = router.policy.models.llm.default
            if "fallback_keys" not in graph_config and router.policy and router.policy.models:
                graph_config["fallback_keys"] = router.policy.models.llm.fallback or []

            # Serialize via Pydantic — strict, no None leaks
            entry = graph_model.model_dump(exclude_none=True, by_alias=True)
            # Replace raw config with the enriched version (model_key, fallback, PII, bindings)
            entry["config"] = graph_config

            graphs_dict[graph_key] = entry

        bundle: dict[str, Any] = {
            "project_id": self.manifest.project.id,
            "tenant_id": self.manifest.project.tenant,
            "default_graph": router.default_graph,
            "graph": graphs_dict,
            "tools": [
                {
                    "name": tool_name,
                    "type": "bidi",
                    "description": f"Federated project tool: {tool_name}",
                    "config": {"project_id": self.manifest.project.id},
                }
                for tool_name in sorted(federated_tool_names)
            ],
            "services": self.manifest.services.model_dump(exclude_none=True),
            "policy": {
                "allowed_tools": (router.policy.allowed_tools or [] if router.policy else []),
                "models_ref": (router.policy.models_ref if router.policy else None),
                "prompts_ref": (router.policy.prompts_ref if router.policy else None),
                "langfuse": (
                    router.policy.langfuse.model_dump(exclude_none=True)
                    if router.policy and router.policy.langfuse
                    else None
                ),
            },
        }

        # Pre-resolved secrets from config — caller decides Shield vs inline
        if resolved_secrets:
            bundle["secrets"] = dict(resolved_secrets)

        # Resolve ModelsPolicy if defined inline
        if router.policy and router.policy.models:
            bundle["policy"]["models"] = router.policy.models.model_dump(exclude_none=True)

        return bundle

    def generate_worker_bindings(self) -> dict[str, Any]:
        """Create Worker schedule/workflow bindings.

        Returns:
            dict[str, Any]: A dictionary containing the results.
        """
        worker = self.manifest.worker
        if not worker or worker.mode == "disabled":
            return {}

        return {
            "mode": worker.mode,
            "workflows": [wf.model_dump(exclude_none=True) for wf in (worker.workflows or [])],
            "schedules": [sc.model_dump(exclude_none=True) for sc in (worker.schedules or [])],
            "execution_policy": (
                worker.execution_policy.model_dump(exclude_none=True) if worker.execution_policy else None
            ),
        }
