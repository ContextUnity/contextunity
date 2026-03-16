import json
from pathlib import Path
from typing import Any

from contextcore.manifest import ContextUnityProject


class ArtifactGenerator:
    """
    Projection Layer Builder for ContextUnity Project Manifests.
    Transforms a validated target schema into runtime JSON/YAML bundles for individual services.
    """

    def __init__(self, project_manifest: ContextUnityProject):
        self.manifest = project_manifest

    def generate_router_registration_bundle(self) -> dict[str, Any]:
        """
        Creates the 'router registration bundle'.

        Compiles declarative per-node manifest data (model, model_secret_ref,
        prompt_ref, pii_masking) into the flat config dict that graph builders
        (e.g. build_sql_analytics_graph) expect.

        Secret values referenced by model_secret_ref are resolved from
        os.environ at generation time and included in the bundle payload
        so the Router can forward them to Shield.
        """
        import os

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

                # Resolve secret from env → include in bundle for Shield sync
                if node.model_secret_ref:
                    secret_value = os.environ.get(node.model_secret_ref, "")
                    if secret_value:
                        secrets_to_sync[node.model_secret_ref] = secret_value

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
        if "model_key" not in graph_config and router.policy.ai_model_policy:
            graph_config["model_key"] = router.policy.ai_model_policy.default_ai_model
        if "fallback_keys" not in graph_config and router.policy.ai_model_policy:
            graph_config["fallback_keys"] = router.policy.ai_model_policy.fallback_ai_models or []

        bundle: dict[str, Any] = {
            "project_id": self.manifest.project.id,
            "tenant_id": self.manifest.project.tenant,
            "graph": {
                "id": router.graph.id,
                "mode": router.graph.mode,
                "template": router.graph.template,
                "nodes": [n.model_dump(exclude_none=True) for n in router.graph.nodes]
                if router.graph.nodes
                else None,
                "edges": [
                    e.model_dump(by_alias=True, exclude_none=True) for e in router.graph.edges
                ]
                if router.graph.edges
                else None,
                "config_ref": router.graph.config_ref,
                "config": graph_config,
            },
            "tools": [],
            "policy": {
                "allowed_tools": router.policy.allowed_tools or [],
                "ai_model_policy_ref": router.policy.ai_model_policy_ref,
                "prompts_ref": router.policy.prompts_ref,
                "tracing_enabled": router.policy.tracing_enabled or False,
            },
        }

        # Include resolved secrets for Shield sync
        if secrets_to_sync:
            bundle["secrets"] = secrets_to_sync

        # Resolve AiModelPolicy if defined inline
        if router.policy.ai_model_policy:
            bundle["policy"]["ai_model_policy"] = router.policy.ai_model_policy.model_dump(
                exclude_none=True
            )

        # Flatten tools
        if router.tools:
            for item in router.tools:
                # Group item
                if hasattr(item, "group"):
                    for subtool in item.tools:
                        bundle["tools"].append(
                            self._dump_tool(subtool, group=item.group, source=item.source)
                        )
                # Individual tool
                else:
                    bundle["tools"].append(self._dump_tool(item))

        return bundle

    def generate_bidi_executor_bootstrap(self) -> dict[str, Any]:
        """
        Creates the 'bidi executor bootstrap config'.
        Used by the project to boot up its Executor Stream back to Router.
        """
        router = self.manifest.router
        if not router or not router.federated_execution or not router.federated_execution.enabled:
            return {}

        bootstrap: dict[str, Any] = {
            "project_id": self.manifest.project.id,
            "auth_mode": router.federated_execution.stream.auth_mode,
            "executors": [],
        }

        for exc in router.federated_execution.executors:
            bootstrap["executors"].append(exc.model_dump())

        return bootstrap

    def generate_worker_bindings(self) -> dict[str, Any]:
        """
        Creates 'worker schedule/workflow bindings'.
        Used by ContextWorker to configure cron jobs, task queues.
        """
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

    def _dump_tool(
        self, tool, group: str | None = None, source: str | None = None
    ) -> dict[str, Any]:
        data = tool.model_dump(exclude_none=True)
        if group:
            data["group"] = group
        if source:
            data["source"] = source
        return data

    def dump_all(self, output_dir: Path) -> dict[str, Path]:
        """
        Writes all generated artifacts to the specified directory.
        Returns a mapping of artifact name to file path.
        """
        output_dir.mkdir(parents=True, exist_ok=True)
        results = {}

        if self.manifest.services.router.enabled:
            # 1. Router Bundle
            router_path = output_dir / f"{self.manifest.project.id}_router_bundle.json"
            with router_path.open("w") as f:
                json.dump(self.generate_router_registration_bundle(), f, indent=2)
            results["router_registration"] = router_path

            # 2. BiDi Bootstrap
            bidi = self.generate_bidi_executor_bootstrap()
            if bidi:
                bidi_path = output_dir / f"{self.manifest.project.id}_bidi_bootstrap.json"
                with bidi_path.open("w") as f:
                    json.dump(bidi, f, indent=2)
                results["bidi_bootstrap"] = bidi_path

        if self.manifest.services.worker.enabled:
            # 3. Worker Bindings
            worker = self.generate_worker_bindings()
            if worker:
                worker_path = output_dir / f"{self.manifest.project.id}_worker_bindings.json"
                with worker_path.open("w") as f:
                    json.dump(worker, f, indent=2)
                results["worker_bindings"] = worker_path

        return results
