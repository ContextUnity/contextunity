"""Memory Injection for the Graph Compiler (Brain Phase C / Phase 3 M04).

Public contract is **only** ``config.memory.*`` (v1alpha8)::

    config:
      memory:
        inject: true
        depth: standard
        synapse_lookup: {enabled: true}
        auto_extract: { ... }

No ``pipeline.*`` keys. Templates emit ``config.memory`` via
``build_from_template``.

Injection rewires edges::

    __start__ → first_node  →  __start__ → _memory_load → first_node
    last_node → __end__     →  last_node → _memory_save → __end__

Compiler memory injection emits no PII-specific configuration and imposes no
PII policy.
Depth tiers: shallow / standard / deep / research.
"""

from contextunity.core.sdk.types import BrainReadDepth

from contextunity.router.core.config.auto_extract import (
    AutoExtractGraphCompletionConfig,
    AutoExtractMemoryConfig,
    AutoExtractUserMessageConfig,
)
from contextunity.router.cortex.compiler.memory_injection.config import (
    GraphMemoryConfig,
    SynapseLookupConfig,
    SynapseLookupNodeConfig,
    build_synapse_lookup_config,
    get_retrieval_params,
    resolve_graph_memory_settings,
)
from contextunity.router.cortex.compiler.memory_injection.config import (
    RetrievalParams as RetrievalParams,
)
from contextunity.router.cortex.compiler.memory_injection.config import (
    RetrievalParamValue as RetrievalParamValue,
)
from contextunity.router.cortex.compiler.memory_injection.graph import (
    graph_requires_synapse_lookup,
    inject_memory_nodes,
    inject_synapse_query_nodes,
    resolve_synapse_lookup_enabled,
)
from contextunity.router.cortex.compiler.memory_injection.prompt import (
    format_memory_context_for_prompt,
)

__all__ = [
    "resolve_synapse_lookup_enabled",
    "resolve_graph_memory_settings",
    "inject_memory_nodes",
    "inject_synapse_query_nodes",
    "graph_requires_synapse_lookup",
    "format_memory_context_for_prompt",
    "get_retrieval_params",
    "build_synapse_lookup_config",
    "AutoExtractGraphCompletionConfig",
    "AutoExtractMemoryConfig",
    "AutoExtractUserMessageConfig",
    "SynapseLookupConfig",
    "SynapseLookupNodeConfig",
    "GraphMemoryConfig",
    "BrainReadDepth",
]
