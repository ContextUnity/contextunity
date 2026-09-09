"""Brain Platform Tools — executors for compiled graph nodes.

Registers brain_search, brain_memory_read/write, brain_blackboard_read/write,
brain_traverse_cell_graph, brain_upsert, brain_synapse_query/record/update_q into
PlatformToolRegistry.

Each tool wraps BrainClient SDK calls with proper tenant isolation.
"""

from ..helpers.registration import PlatformRegistry, ToolRegistrationSpec, register_tool_specs
from .executors import (
    brain_blackboard_read_executor,
    brain_blackboard_write_executor,
    brain_get_engram_executor,
    brain_memory_read_executor,
    brain_memory_write_executor,
    brain_search_executor,
    brain_synapse_query_executor,
    brain_synapse_record_executor,
    brain_synapse_update_q_executor,
    brain_traverse_cell_graph_executor,
    brain_upsert_executor,
)
from .schemas import (
    BrainBlackboardReadConfig,
    BrainBlackboardWriteConfig,
    BrainGetEngramConfig,
    BrainMemoryReadConfig,
    BrainMemoryWriteConfig,
    BrainSearchConfig,
    BrainSynapseQueryConfig,
    BrainSynapseRecordConfig,
    BrainSynapseUpdateQConfig,
    BrainTraverseCellGraphConfig,
    BrainUpsertConfig,
)


def register_brain_tools(registry: PlatformRegistry) -> None:
    """Register all Brain tools into a PlatformToolRegistry."""
    register_tool_specs(
        registry,
        [
            ToolRegistrationSpec(
                binding="brain_search",
                executor=brain_search_executor,
                config_schema=BrainSearchConfig,
                required_scopes=["brain:read"],
            ),
            ToolRegistrationSpec(
                binding="brain_memory_read",
                executor=brain_memory_read_executor,
                config_schema=BrainMemoryReadConfig,
                required_scopes=["memory:read"],
            ),
            ToolRegistrationSpec(
                binding="brain_get_engram",
                executor=brain_get_engram_executor,
                config_schema=BrainGetEngramConfig,
                required_scopes=["brain:read"],
            ),
            ToolRegistrationSpec(
                binding="brain_memory_write",
                executor=brain_memory_write_executor,
                config_schema=BrainMemoryWriteConfig,
                required_scopes=["memory:write"],
            ),
            ToolRegistrationSpec(
                binding="brain_blackboard_write",
                executor=brain_blackboard_write_executor,
                config_schema=BrainBlackboardWriteConfig,
                # Must match Brain's BrainPermissionInterceptor.RPC_PERMISSION_MAP
                # for WriteBlackboard (memory:*, aligned 2026-07-03) — brain:write
                # and memory:write are separate permission families with no
                # inheritance link, so a memory:write-only token would otherwise
                # be rejected here before ever reaching Brain.
                required_scopes=["memory:write"],
            ),
            ToolRegistrationSpec(
                binding="brain_blackboard_read",
                executor=brain_blackboard_read_executor,
                config_schema=BrainBlackboardReadConfig,
                required_scopes=["memory:read"],
            ),
            ToolRegistrationSpec(
                binding="brain_traverse_cell_graph",
                executor=brain_traverse_cell_graph_executor,
                config_schema=BrainTraverseCellGraphConfig,
                required_scopes=["brain:read"],
            ),
            ToolRegistrationSpec(
                binding="brain_upsert",
                executor=brain_upsert_executor,
                config_schema=BrainUpsertConfig,
                required_scopes=["brain:write"],
            ),
            ToolRegistrationSpec(
                binding="brain_synapse_query",
                executor=brain_synapse_query_executor,
                config_schema=BrainSynapseQueryConfig,
                # Must match Brain's BrainPermissionInterceptor.RPC_PERMISSION_MAP
                # for QuerySynapses (memory:read).
                required_scopes=["memory:read"],
            ),
            ToolRegistrationSpec(
                binding="brain_synapse_record",
                executor=brain_synapse_record_executor,
                config_schema=BrainSynapseRecordConfig,
                # Must match RecordSynapse (memory:write).
                required_scopes=["memory:write"],
            ),
            ToolRegistrationSpec(
                binding="brain_synapse_update_q",
                executor=brain_synapse_update_q_executor,
                config_schema=BrainSynapseUpdateQConfig,
                # Must match UpdateSynapseQ (memory:write).
                required_scopes=["memory:write"],
            ),
        ],
    )


__all__ = [
    "register_brain_tools",
    "BrainSearchConfig",
    "BrainMemoryReadConfig",
    "BrainGetEngramConfig",
    "BrainMemoryWriteConfig",
    "BrainBlackboardWriteConfig",
    "BrainBlackboardReadConfig",
    "BrainTraverseCellGraphConfig",
    "BrainSynapseQueryConfig",
    "BrainSynapseRecordConfig",
    "BrainSynapseUpdateQConfig",
    "BrainUpsertConfig",
]
