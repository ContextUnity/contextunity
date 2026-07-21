"""Prompt-integrity closure for secure nodes."""

from __future__ import annotations

from typing import Callable

from contextunity.router.cortex.secure_node_facade_dependencies import (
    active_graph_runtime_config,
    get_node_attr,
    metadata_graph_key,
    metadata_project_config,
)
from contextunity.router.cortex.types import ExecutionMetadata, GraphState

PromptIntegrityChecker = Callable[[GraphState], None]


def build_prompt_integrity_checker(
    *,
    node_name: str,
    prompt_signature: str | None,
) -> PromptIntegrityChecker:
    """Bind the original prompt-integrity closure to one node."""

    def _check_prompt_integrity(state: GraphState) -> None:
        """Verify OSS prompt content against its registered signature.

        Shield-backed prompts are fetched from Shield by the executor and checked
        against ``prompt_version`` there; this function only performs local OSS HMAC
        verification.

        Args:
            state: The current graph state containing the prompt text and signature.

        Raises:
            TamperDetectedError: If the computed signature does not match the expected signature.
        """
        project_config = metadata_project_config(state)
        metadata: ExecutionMetadata = state.get("metadata", {})
        graph_key = metadata_graph_key(state)

        # Resolve the actual prompt text first from the **active graph only**.
        # Cross-graph merge of ``{node}_prompt`` would verify the wrong signature
        # when two graphs share a node name.
        graph_runtime = active_graph_runtime_config(state)
        node_prompts = graph_runtime.get("node_prompts")
        prompt_text = node_prompts.get(node_name) if isinstance(node_prompts, dict) else None
        if not isinstance(prompt_text, str) or not prompt_text:
            return

        project_id_raw = project_config.get("project_id")
        project_id = (
            project_id_raw
            if isinstance(project_id_raw, str)
            else str(metadata.get("tenant_id", ""))
        )

        # Shield mode: the runtime prompt is loaded by the executor from Shield
        # using the attenuated node token and effective tenant. There is no local
        # prompt/HMAC comparison here, because Shield is the prompt source.
        from contextunity.router.cortex.prompt_source import project_uses_shield_prompts

        if project_uses_shield_prompts(project_config):
            return

        # Open-source mode (no Shield): verify the HMAC signature against the
        # shared ``CU_PLATFORM_SECRET``. Signature must come from the same graph
        # as the prompt text above.
        actual_signature = get_node_attr(
            project_config,
            node_name,
            "prompt_signature",
            prompt_signature,
            graph_key=graph_key,
        )
        # Fail closed (WS-9): a node that ships an LLM prompt MUST carry a
        # signature. Treat a missing/stripped signature on a prompted node as
        # tampering — never silently skip — so an attacker cannot bypass
        # integrity verification simply by removing the signature from config.
        if not actual_signature:
            from contextunity.core.exceptions import TamperDetectedError

            raise TamperDetectedError(
                message=(
                    f"Prompt integrity check failed on node '{node_name}': the node "
                    "defines an LLM prompt but carries no integrity signature. A "
                    "stripped or missing signature is treated as tampering (fail-closed)."
                ),
                node_name=node_name,
            )

        from contextunity.core.config import get_core_config

        config = get_core_config()
        from contextunity.core.auth_posture import (
            resolve_auth_runtime_posture,
            resolve_platform_hmac_secret,
        )

        posture = resolve_auth_runtime_posture(local_mode=config.local_mode, shield_enabled=False)
        try:
            platform_secret = resolve_platform_hmac_secret(
                posture,
                platform_secret=config.security.platform_secret,
                project_secret=config.security.project_secret,
            )
        except ValueError as exc:
            from contextunity.core.exceptions import TamperDetectedError

            raise TamperDetectedError(message=str(exc), node_name=node_name) from exc

        if not platform_secret:
            from contextunity.core.exceptions import TamperDetectedError

            raise TamperDetectedError(
                message=(
                    f"Prompt integrity cannot be verified on node '{node_name}': "
                    "CU_PLATFORM_SECRET is unavailable."
                ),
                node_name=node_name,
            )

        from contextunity.core.sdk.prompt_integrity import verify_prompt
        from contextunity.core.signing import HmacBackend

        backend = HmacBackend(project_id, platform_secret)
        if not verify_prompt(str(prompt_text), str(actual_signature), backend):
            from contextunity.core.exceptions import TamperDetectedError

            raise TamperDetectedError(
                message=(
                    f"Prompt integrity violation on node '{node_name}': "
                    "signature does not match stored prompt content. "
                    "Possible infrastructure-level prompt injection."
                ),
                node_name=node_name,
            )

    return _check_prompt_integrity


__all__ = ["PromptIntegrityChecker", "build_prompt_integrity_checker"]
