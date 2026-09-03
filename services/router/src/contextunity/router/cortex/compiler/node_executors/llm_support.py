"""Private typed support contracts for the LLM node executor."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from contextunity.core.manifest.router import RetryPolicy

    from contextunity.router.modules.models.base import BaseLLM
    from contextunity.router.modules.models.types import ModelRequest

    from ...compiler.node_config import NodeConfig
    from ...compiler.types import CompilerNodeSpec, ProjectManifest
    from .llm import LLMNodeRuntimePorts


@dataclass(frozen=True)
class LLMNodeRuntime:
    """Validated static values captured by one compiled LLM node."""

    node_spec: CompilerNodeSpec
    manifest_config: ProjectManifest
    node_name: str
    model_name: str
    node_config: NodeConfig
    state_input_key: str
    state_output_key: str
    retry_policy: RetryPolicy | None
    prompt_version: str | None
    ports: LLMNodeRuntimePorts


@dataclass(frozen=True)
class ModelSelection:
    """Effective model and optional conductor state update."""

    selected_model: str
    conductor_dynamic: dict[str, object] | None


@dataclass(frozen=True)
class PreparedRequest:
    """Provider instance and request material prepared for one invocation."""

    llm: BaseLLM
    model_request: ModelRequest
    input_data_obj: object


__all__ = [
    "LLMNodeRuntime",
    "ModelSelection",
    "PreparedRequest",
]
