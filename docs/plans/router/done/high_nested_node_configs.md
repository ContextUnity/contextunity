# Nested Node Configs — Router Compiler Type Restructure
**Initiative**: `services/router/cortex/compiler/`
**Priority**: High
**Status**: ✅ Complete (all phases)
**Completed**: 2026-05-10

## 1. Context & Goal
Replace flat `config: dict[str, Any]` in graph manifests with structured, nested configuration.

Previously, all node configuration (routing, LLM, memory, platform tools) lived in a single flat `config:` dict.
This made it impossible to distinguish executor-agnostic keys from tool-specific keys at the type level.

**Final structure** (YAML manifest):
```yaml
nodes:
  - name: search
    type: tool
    tool_binding: brain_search
    config:
      state_output_key: search_results    # executor-agnostic (NodeConfig)
      tool_config:                         # tool-specific (ToolBindingConfig)
        collection: my_collection
        top_k: 10
```

**Rationale**: Structural separation makes configs self-documenting, enables IDE autocomplete for
all 122+ platform tool keys, and eliminates `dict[str, Any]`/`dict[str, JsonWireValue]` from the
compiler pipeline. The ToolBindingConfig TypedDict serves as a living registry of all valid tool
configuration keys.

## 2. Boundaries & Invariants

### Files affected
- `cortex/compiler/types.py` — `ToolBindingConfig`, `NodeConfig`, `NodeMeta`, updated `CompilerNodeSpec`
- `cortex/compiler/config_resolver.py` — deep-merge `tool_config` during 3-level merge
- `cortex/compiler/node_executors/platform.py` — reads strictly from `tool_config`
- `cortex/compiler/memory_injection.py` — synthetic nodes populate `tool_config`
- `cortex/compiler/template_loader.py` — template Pydantic models (edge normalization)
- All 5 YAML graph templates (`retrieval_augmented`, `gardener`, `enricher`, `rlm_bulk_matcher`, `news_pipeline`)
- All project YAML manifests (nszu, traverse, pinkpony, tagrai, commerce, rag, golden example)

### Invariants (preserved)
- Platform tool Pydantic configs unchanged (they validate at bind time, unaware of manifest structure)
- Graph compilation + execution behavior unchanged
- Security wrapping via `make_secure_node()` unaffected
- `config_resolver.py` deep-merges `tool_config` across layers (graph-wide defaults survive node-level overrides)

### Key conflict resolution
13 field name conflicts across platform tools were analyzed. All share compatible types
except `out` (dict vs list) — requires rename in one tool. All Literal types widened to `str`
in ToolBindingConfig (Pydantic validates at bind time anyway).

## 3. Execution Steps (Embedded ToDo)

### Phase 0: Foundation Types ✅
- [x] Define `ToolBindingConfig(TypedDict, total=False)` — 82 fields covering platform + federated tools
- [x] Define `NodeConfig(TypedDict, total=False)` with executor-agnostic fields + `tool_config: ToolBindingConfig`
- [x] Define `NodeMeta(TypedDict, total=False)` for observability metadata
- [x] Update `CompilerNodeSpec` to use `config: NodeConfig` and `meta: NodeMeta`
- [x] Verify basedpyright passes on compiler layer

### Phase 1: Executor Migration ✅
- [x] Update `node_executors/platform.py` — reads strictly from `tool_config` (no flat fallback)
- [x] Update `memory_injection.py` — synthetic `_memory_load`/`_memory_save` nodes populate `tool_config`
- [x] Remove flatten bridge from `config_resolver.py`
- [x] Add deep-merge for `tool_config` in `config_resolver.py` (`_merge_layer()`)

### Phase 2: Manifest Migration ✅
- [x] Migrate all 5 YAML templates to nested `tool_config` format
- [x] Migrate all 5 YAML templates edges to `from_node`/`to_node`
- [x] Migrate project YAML manifests to `v1alpha6` + `from_node`/`to_node` edges
- [x] Migrate commerce `top_k` graph config to `tool_config` nesting
- [x] Update test fixtures (`test_registration_push`, `test_introspect_registrations`, `test_memory_injection`)
- [x] Verify 410+ tests pass (3 pre-existing failures unrelated to this plan)

### Phase 3: Documentation ✅
- [x] Update plan → move to `done/`
- [x] Update AGENTS.md compiler section

## 4. Design Decisions

- **No backward compatibility**: Flat tool keys are no longer accepted by `platform.py`. All tool-specific
  config must be nested under `tool_config`.
- **Edge format**: All manifests and templates migrated to `from_node`/`to_node` (Python-safe keys).
  `template_loader.py` retains `_normalize_edges()` for any remaining `from`/`to` in edge YAML.
- **Deep merge**: `config_resolver.py` deep-merges `tool_config` dicts across the 3-level hierarchy
  so graph-wide tool defaults survive per-node overrides.
