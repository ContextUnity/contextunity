"""ContextUnity Manifest — ArtifactGenerator.

Projection Layer Builder: transforms a validated ContextUnityProject
into runtime bundles for individual services (Router, Worker, etc.).

Lives in Core because:
  - Zero Router dependencies (only uses contextcore.manifest models)
  - Project needs to compile bundles locally (resolves env secrets)
  - Router receives ready bundles — doesn't need to compile
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

from .models import ContextUnityProject

logger = logging.getLogger(__name__)


class ArtifactGenerator:
    """Compiles a ContextUnityProject manifest into service-specific bundles."""

    def __init__(self, project_manifest: ContextUnityProject):
        self.manifest = project_manifest

    def generate_router_registration_bundle(self) -> dict[str, Any]:
        """Create the Router registration bundle.

        Compiles declarative per-node manifest data (model, model_secret_ref,
        prompt_ref, pii_masking) into the flat config dict that graph builders
        (e.g. build_sql_analytics_graph) expect.

        Secret values referenced by model_secret_ref are resolved from
        os.environ at generation time. The caller (SDK bootstrap) decides
        whether to send them to Shield or inline them in the bundle.

        Returns:
            dict with keys: project_id, tenant_id, graph, tools, policy, secrets
        """
        router = self.manifest.router
        if not router:
            return {}

        # Start with any explicit config from the manifest
        graph_config = dict(router.graph.config or {})

        # Compile per-node fields into the flat config dict
        # that build_sql_analytics_graph(config) expects
        secrets_to_sync: dict[str, str] = {}

        if router.graph.nodes:
            for node in router.graph.nodes:
                node_name = node.name

                # Model key: planner_model_key, verifier_model_key, etc.
                if node.model:
                    graph_config[f"{node_name}_model_key"] = node.model

                # Resolve secret from env — caller handles Shield/inline
                if node.model_secret_ref:
                    provider, secret_value = self._resolve_secret(node)
                    if secret_value:
                        secrets_to_sync[provider] = secret_value

                # PII masking — if ANY node enables it, graph gets pii_masking=True
                if node.pii_masking:
                    graph_config["pii_masking"] = True

                # Tool binding for tool nodes
                if node.tool_binding:
                    if "tool_bindings" not in graph_config:
                        graph_config["tool_bindings"] = []
                    if node.tool_binding not in graph_config["tool_bindings"]:
                        graph_config["tool_bindings"].append(node.tool_binding)

        # If no model_key set explicitly, use default from policy
        if "model_key" not in graph_config and router.policy and router.policy.ai_model_policy:
            graph_config["model_key"] = router.policy.ai_model_policy.default_ai_model
        if "fallback_keys" not in graph_config and router.policy and router.policy.ai_model_policy:
            graph_config["fallback_keys"] = router.policy.ai_model_policy.fallback_ai_models or []

        bundle: dict[str, Any] = {
            "project_id": self.manifest.project.id,
            "tenant_id": self.manifest.project.tenant,
            "graph": {
                "id": router.graph.id,
                "mode": router.graph.mode,
                "template": router.graph.template,
                "nodes": [n.model_dump(exclude_none=True) for n in router.graph.nodes] if router.graph.nodes else None,
                "edges": [e.model_dump(by_alias=True, exclude_none=True) for e in router.graph.edges]
                if router.graph.edges
                else None,
                "config_ref": router.graph.config_ref,
                "config": graph_config,
            },
            "tools": [],
            "policy": {
                "allowed_tools": router.policy.allowed_tools or [] if router.policy else [],
                "ai_model_policy_ref": router.policy.ai_model_policy_ref if router.policy else None,
                "prompts_ref": router.policy.prompts_ref if router.policy else None,
                "tracing_enabled": router.policy.tracing_enabled or False if router.policy else False,
            },
        }

        # Resolved secrets — caller decides Shield vs inline
        if secrets_to_sync:
            bundle["secrets"] = secrets_to_sync

        # Resolve AiModelPolicy if defined inline
        if router.policy and router.policy.ai_model_policy:
            bundle["policy"]["ai_model_policy"] = router.policy.ai_model_policy.model_dump(exclude_none=True)

        # Flatten tools
        if router.tools:
            for item in router.tools:
                # Group item
                if hasattr(item, "group"):
                    for subtool in item.tools:
                        bundle["tools"].append(self._dump_tool(subtool, group=item.group, source=item.source))
                # Individual tool
                else:
                    bundle["tools"].append(self._dump_tool(item))

        return bundle

    def generate_worker_bindings(self) -> dict[str, Any]:
        """Create Worker schedule/workflow bindings."""
        worker = self.manifest.worker
        if not worker or worker.mode == "disabled":
            return {}

        return {
            "mode": worker.mode,
            "workflows": [wf.model_dump(exclude_none=True) for wf in (worker.workflows or [])],
            "schedules": [sc.model_dump(exclude_none=True) for sc in (worker.schedules or [])],
            "execution_policy": worker.execution_policy.model_dump(exclude_none=True)
            if worker.execution_policy
            else None,
        }

    @staticmethod
    def _resolve_secret(node) -> tuple[str, str]:
        """Resolve a node's model_secret_ref from os.environ.

        Returns:
            (provider, api_key) tuple. provider is derived from node.model
            (e.g. "openai" from "openai/gpt-5-mini"). api_key may be empty
            if the env var is not set.

        Raises:
            ValueError if model_secret_ref is set but model has no provider prefix.
        """
        env_var = node.model_secret_ref
        secret_value = os.environ.get(env_var, "")

        # Derive provider from model identifier
        if node.model and "/" in node.model:
            provider = node.model.split("/")[0]
        else:
            raise ValueError(
                f"Node '{node.name}' has model_secret_ref='{env_var}' "
                f"but model='{node.model}' is not provider-qualified "
                f"(expected 'provider/model-name')"
            )

        if not secret_value:
            logger.warning(
                "model_secret_ref '%s' for node '%s' (provider=%s) not found in env",
                env_var,
                node.name,
                provider,
            )

        return provider, secret_value

    def _dump_tool(self, tool, group: str | None = None, source: str | None = None) -> dict[str, Any]:
        data = tool.model_dump(exclude_none=True)
        if group:
            data["group"] = group
        if source:
            data["source"] = source
        return data

    def dump_all(self, output_dir: Path) -> dict[str, Path]:
        """Write all generated artifacts to the specified directory."""
        output_dir.mkdir(parents=True, exist_ok=True)
        results = {}

        if self.manifest.services and self.manifest.services.router and self.manifest.services.router.enabled:
            router_path = output_dir / f"{self.manifest.project.id}_router_bundle.json"
            with router_path.open("w") as f:
                json.dump(self.generate_router_registration_bundle(), f, indent=2)
            results["router_registration"] = router_path

        if self.manifest.services and self.manifest.services.worker and self.manifest.services.worker.enabled:
            worker = self.generate_worker_bindings()
            if worker:
                worker_path = output_dir / f"{self.manifest.project.id}_worker_bindings.json"
                with worker_path.open("w") as f:
                    json.dump(worker, f, indent=2)
                results["worker_bindings"] = worker_path

        return results
