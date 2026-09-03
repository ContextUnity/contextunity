"""Memory-injection configuration models and depth resolution."""

from __future__ import annotations

from collections.abc import Mapping
from typing import ClassVar

from contextunity.core.exceptions import ConfigurationError
from contextunity.core.sdk.types import BrainReadDepth
from contextunity.core.types import is_object_dict
from pydantic import BaseModel, ConfigDict, Field, field_validator

from contextunity.router.core.config.auto_extract import AutoExtractMemoryConfig
from contextunity.router.cortex.compiler.types import ProjectManifest

# ── Pydantic Config Models ───────────────────────────────────────

type RetrievalParamValue = bool | int
type RetrievalParams = dict[str, RetrievalParamValue]


class SynapseLookupConfig(BaseModel, frozen=True):
    """Per-graph override for BrainSynapse lookup rollout."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    enabled: bool | None = None


class SynapseLookupNodeConfig(BaseModel, frozen=True):
    """Bounded parameters controlling BrainSynapse lookup on LLM nodes."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    enabled: bool = False
    min_q: float = Field(default=0.7, ge=0.0, le=1.0)
    limit: int = Field(default=3, ge=1, le=100)
    action_type: str | None = None
    agent_id: str | None = None
    node_role: str | None = None
    status: str | None = None
    scope_path: str | None = None


class GraphMemoryConfig(BaseModel):
    """Resolved ``config.memory`` settings for one graph (v1alpha8 public names).

    Build via :func:`resolve_graph_memory_settings`. Field names match the
    public manifest block: ``inject``, ``depth``, ``synapse_*``, …
    """

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    inject: bool = False
    depth: BrainReadDepth = "standard"
    synapse_min_q: float | None = Field(default=None, ge=0.0, le=1.0)
    synapse_node_role: str | None = None
    synapse_action_type: str | None = None
    synapse_scope_path: str | None = None
    scope_path: str | None = None
    synapse_lookup: SynapseLookupConfig | None = None
    auto_extract: AutoExtractMemoryConfig | None = None

    @field_validator("synapse_lookup", mode="before")
    @classmethod
    def _coerce_synapse_lookup(cls, value: object) -> object:
        if isinstance(value, bool):
            return {"enabled": value}
        return value


# ── Retrieval Depth Tiers ─────────────────────────────────────────

_DEPTH_TIERS: dict[str, RetrievalParams] = {
    "shallow": {
        "include_facts": True,
        "include_conversation_history": False,
        "include_synapses": False,
        "facts_limit": 10,
    },
    "standard": {
        "include_facts": True,
        "include_conversation_history": True,
        "include_synapses": False,
        "facts_limit": 20,
        "conversation_records_limit": 5,
    },
    "deep": {
        "include_facts": True,
        "include_conversation_history": True,
        "include_synapses": True,
        "facts_limit": 50,
        "conversation_records_limit": 10,
        "synapses_limit": 10,
        "multi_query_expansion": True,
    },
    "research": {
        "include_facts": True,
        "include_conversation_history": True,
        "include_synapses": True,
        "facts_limit": 100,
        "conversation_records_limit": 50,
        "synapses_limit": 25,
        "multi_query_expansion": True,
    },
}


def get_retrieval_params(depth: str | None) -> RetrievalParams:
    """Get retrieval parameters for a given depth tier.

    Args:
        depth: One of 'shallow', 'standard', 'deep', 'research'.
               None defaults to 'standard'.

    Returns:
        Dict of retrieval parameters for brain_memory_read / synapse injection.
        Canonical keys: ``include_synapses``, ``synapses_limit``.

    Raises:
        ConfigurationError: If depth is not a valid tier.
    """
    tier = depth or "standard"
    if tier not in _DEPTH_TIERS:
        raise ConfigurationError(
            message=(f"Invalid memory depth '{tier}'. Valid tiers: {sorted(_DEPTH_TIERS.keys())}"),
        )
    return dict(_DEPTH_TIERS[tier])


# ── Synapse Lookup Config (node-level) ─────────────────────────────


def build_synapse_lookup_config(config: Mapping[str, object]) -> dict[str, object]:
    """Build Synapse lookup parameters from node config.

    Canonical keys:
        synapse_lookup: bool (default: False)
        synapse_min_q: float (default: 0.7, range: [0.0, 1.0])
        synapse_limit: int (default: 3, range: [1, 100])
        action_type, agent_id, node_role, status, scope_path: optional
            BrainSynapse filters.


    Returns:
        Dict with 'enabled', 'min_q', 'limit'.
    """
    enabled_raw = config.get("synapse_lookup", False)
    enabled = enabled_raw if isinstance(enabled_raw, bool) else False
    if not enabled:
        return {"enabled": False}

    min_q_raw = config.get("synapse_min_q", 0.7)
    limit_raw = config.get("synapse_limit", 3)

    validated = SynapseLookupNodeConfig.model_validate(
        {
            "enabled": True,
            "min_q": min_q_raw if isinstance(min_q_raw, (int, float)) else 0.7,
            "limit": limit_raw if isinstance(limit_raw, int) else 3,
            "action_type": config.get("synapse_action_type"),
            "agent_id": config.get("synapse_agent_id"),
            "node_role": config.get("synapse_node_role"),
            "status": config.get("synapse_status"),
            "scope_path": config.get("synapse_scope_path"),
        }
    )
    return validated.model_dump(exclude_none=True)


# ── Memory Node Injection ────────────────────────────────────────


def _public_memory_block(graph_config: ProjectManifest) -> dict[str, object] | None:
    """Extract public ``config.memory`` block when present."""
    raw_config = graph_config.get("config", {})
    if not is_object_dict(raw_config):
        return None
    raw_memory = raw_config.get("memory")
    if is_object_dict(raw_memory):
        return dict(raw_memory)
    return None


def resolve_graph_memory_settings(graph_config: ProjectManifest) -> GraphMemoryConfig:
    """Resolve memory settings from public ``config.memory`` only (v1alpha8)."""
    from pydantic import ValidationError

    public = _public_memory_block(graph_config)
    if public is None:
        return GraphMemoryConfig()
    try:
        return GraphMemoryConfig.model_validate(public)
    except ValidationError as exc:
        depth_val = public.get("depth")
        if depth_val is not None and depth_val not in _DEPTH_TIERS:
            raise ConfigurationError(
                message=(
                    f"Invalid memory depth '{depth_val}'. "
                    f"Valid tiers: {sorted(_DEPTH_TIERS.keys())}"
                ),
            ) from exc
        raise ConfigurationError(message=f"Invalid memory config: {exc}") from exc
