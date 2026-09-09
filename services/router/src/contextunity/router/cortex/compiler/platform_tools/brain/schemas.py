"""Config schemas for Brain platform tools."""

from typing import ClassVar, Literal
from uuid import UUID

from contextunity.core.cell_edges import CELL_EDGE_MAX_TRAVERSAL_RESULTS, CellRelation
from contextunity.core.sdk.types import BrainReadDepth
from contextunity.core.search_cells import SearchScope
from contextunity.core.types import is_object_dict
from pydantic import BaseModel, ConfigDict, Field, model_validator

from contextunity.router.cortex.types import JsonMetadata


class BrainSearchConfig(BaseModel, frozen=True):
    """Config for brain_search tool."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    top_k: int = Field(default=10, ge=1, le=100)
    similarity_threshold: float = Field(default=0.7, ge=0.0, le=1.0)
    collection: str = "default"
    rerank: bool = False
    rerank_model: str | None = None
    filter_metadata: JsonMetadata | None = None
    scope_path: str = Field(default="system", min_length=1, max_length=512)
    scope_match: Literal["exact", "descendants"] = "descendants"
    max_depth: int | None = Field(default=8, ge=1, le=64)

    @model_validator(mode="before")
    @classmethod
    def _normalize_absent_exact_depth(cls, data: object) -> object:
        if not is_object_dict(data) or data.get("scope_match", "descendants") != "exact":
            return data
        if "max_depth" not in data:
            return {**data, "max_depth": None}
        if data.get("max_depth") is not None:
            raise ValueError("exact SearchScope forbids max_depth")
        return data

    @model_validator(mode="after")
    def _validate_canonical_scope(self) -> "BrainSearchConfig":
        self.to_search_scope()
        return self

    def to_search_scope(self) -> SearchScope:
        """Construct the one canonical Core scope at the Router input boundary."""
        return SearchScope(
            mode=self.scope_match,
            path=self.scope_path,
            max_depth=self.max_depth,
        )


class BrainMemoryReadConfig(BaseModel, frozen=True):
    """Config for ``brain_memory_read`` (``_memory_load`` tool_config).

    Phase 3 M04: must accept every field the compiler emits on
    ``_memory_load``:

    - ``include_facts`` / ``include_conversation_history`` / ``facts_limit`` / ``last_n``
    - ``search_depth`` (depth tier label for telemetry / cache)
    - ``scope_path`` (BrainCell/fact filter only)

    BrainSynapse reads stay on the separate ``brain_synapse_query`` tool —
    do **not** add ``include_synapses`` / ``synapses_limit`` here.
    """

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    last_n: int = Field(default=5, ge=1, le=50)
    facts_limit: int = Field(default=20, ge=1, le=100)
    memory_scope: str = "default"
    user_id: str | None = None
    include_facts: bool = True
    include_conversation_history: bool = True
    # Emitted by memory_injection._make_memory_load_node for all depth tiers.
    search_depth: BrainReadDepth | None = Field(
        default=None,
        description="Depth tier label from graph memory config (shallow/standard/deep/research).",
    )
    # BrainCell/fact scope only — never the synapse-only filter.
    scope_path: str | None = Field(
        default=None,
        description="Optional BrainCell/fact scope_path filter (not synapse_scope_path).",
    )


class BrainMemoryWriteConfig(BaseModel, frozen=True):
    """Config for brain_memory_write tool."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    memory_scope: str = "default"
    user_id: str | None = None
    ttl: int | None = None


class BrainGetEngramConfig(BaseModel, frozen=True):
    """Config for one authorized Engram read."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    engram_id: UUID
    scope: SearchScope | None = None


class BrainBlackboardWriteConfig(BaseModel, frozen=True):
    """Config for brain_blackboard_write tool."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    scope_path: str
    ttl_seconds: int | None = None
    created_by: str | None = None


class BrainBlackboardReadConfig(BaseModel, frozen=True):
    """Config for brain_blackboard_read tool."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    ids: list[str]


class BrainTraverseCellGraphConfig(BaseModel, frozen=True):
    """Config for a content-free CellEdge topology traversal."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    entrypoint_state_key: str = Field(default="cell_edge_entrypoint_ids", min_length=1)
    relations: tuple[CellRelation, ...] = ()
    scope_path: str = Field(default="system", min_length=1, max_length=512)
    scope_match: Literal["exact", "descendants"] = "descendants"
    max_depth: int | None = Field(default=8, ge=1, le=64)
    max_hops: int = Field(default=1, ge=1, le=5)
    limit: int = Field(default=100, ge=1, le=CELL_EDGE_MAX_TRAVERSAL_RESULTS)

    @model_validator(mode="before")
    @classmethod
    def _normalize_absent_exact_depth(cls, data: object) -> object:
        if not is_object_dict(data) or data.get("scope_match", "descendants") != "exact":
            return data
        if "max_depth" not in data:
            return {**data, "max_depth": None}
        if data.get("max_depth") is not None:
            raise ValueError("exact SearchScope forbids max_depth")
        return data

    @model_validator(mode="after")
    def _validate_scope(self) -> "BrainTraverseCellGraphConfig":
        self.to_search_scope()
        return self

    def to_search_scope(self) -> SearchScope:
        """Reuse the sole canonical scope model at the Router boundary."""
        return SearchScope(
            mode=self.scope_match,
            path=self.scope_path,
            max_depth=self.max_depth,
        )


class BrainUpsertConfig(BaseModel, frozen=True):
    """Config for brain_upsert tool."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    collection: str = "default"
    metadata_schema: JsonMetadata | None = None


class BrainSynapseQueryConfig(BaseModel, frozen=True):
    """Config for brain_synapse_query tool."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    action_type: str | None = None
    agent_id: str | None = None
    node_role: str | None = None
    status: str | None = None
    scope_path: str | None = None
    min_q: float = Field(default=0.7, ge=0.0, le=1.0)
    limit: int = Field(default=3, ge=1, le=50)


class BrainSynapseRecordConfig(BaseModel, frozen=True):
    """Config for brain_synapse_record tool.

    ``state_input_key`` names the state/dynamic key holding the action data
    to record; when omitted the executor falls back to ``tool_result`` /
    ``final_output``.
    """

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    action_type: str
    node_role: str = "worker"
    scope_path: str | None = None
    state_input_key: str | None = None
    fault_class: str | None = None
    status: str = "active"
    q_action: float = Field(default=0.5, ge=0.0, le=1.0)
    q_hypothesis: float = Field(default=0.5, ge=0.0, le=1.0)
    q_relevance: float = Field(default=0.5, ge=0.0, le=1.0)


class BrainSynapseUpdateQConfig(BaseModel, frozen=True):
    """Config for brain_synapse_update_q tool.

    ``state_input_key`` names the state/dynamic key holding the target
    Synapse's ID (produced by an earlier ``brain_synapse_record`` or
    ``brain_synapse_query`` node in the same run).
    """

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    state_input_key: str = "synapse_id"
    q_action: float | None = Field(default=None, ge=0.0, le=1.0)
    q_hypothesis: float | None = Field(default=None, ge=0.0, le=1.0)
    q_relevance: float | None = Field(default=None, ge=0.0, le=1.0)
    fault_class: str | None = None
    status: str | None = None
