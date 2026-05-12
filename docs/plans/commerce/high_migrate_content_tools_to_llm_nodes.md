# Migrate Content Platform Tools → LLM Nodes
**Initiative**: Commerce / Router Architecture
**Priority**: High
**Status**: 📋 Planning

## 1. Context & Goal

### What
6 content platform tools (`router_classify`, `router_generate_content`, `router_review_content`, `router_filter_content`, `router_plan_content`, `router_match_semantic`) currently embed LLM calls inside tool executors. They bypass the standard node architecture by calling `model_registry.create_llm()` and `llm.generate()` directly.

### Why
This violates the Cortex separation of concerns:
- **Nodes** = LLM invocations (planner, verifier, visualizer). Compiler manages model resolution, tracing, PII, token accounting.
- **Tools** = data operations (SQL exec, federated RPC, Brain search). Pure I/O, no LLM.

Content tools are hybrids — registered as tools but secretly calling LLMs. This causes:
1. **No PII protection** — `secure_node` wrapper only intercepts node executors, not tool internals.
2. **No token tracking** — LLM calls inside tools bypass `_token_usage` accumulation.
3. **No tracing** — LangChain callback manager not wired, calls invisible in Langfuse.
4. **Duplicate model resolution** — `require_model_key()` + `model_registry.create_llm()` duplicates what `make_llm_node` already does.
5. **Manifest confusion** — `type: tool` with `tool_binding: router_generate_content` hides that an LLM call happens.

### Target
Replace each `type: tool` + `tool_binding: router_*` manifest entry with `type: llm` + `prompt_ref` pointing to the relevant prompt. The LLM node executor already supports `state_input_key`, `state_output_key`, `output_format` — matching the content tools' current config.

## 2. Boundaries & Invariants

### Files Affected

#### Delete (content tool infrastructure)
- [ ] `services/router/src/.../platform_tools/helpers/content.py` — `require_model_key()`, `run_text_generation()`
- [ ] `services/router/src/.../platform_tools/content.py` — all 6 executor functions + 6 config schemas + `register_router_content_tools()`

#### Modify (registration)
- [ ] `services/router/src/.../platform_tools/__init__.py` — remove `register_router_content_tools` import and call (L168-170)

#### Migrate (manifests)
- [ ] `services/router/src/.../compiler/templates/enricher.yaml` — `enrich` node: `type: tool` → `type: llm`; `review` node: `type: tool` → `type: llm`
- [ ] `services/router/src/.../compiler/templates/gardener.yaml` — `classify` node: `type: tool` → `type: llm`
- [ ] `services/router/src/.../compiler/templates/news_pipeline.yaml` — `filter`, `plan`, `generate` nodes: `type: tool` → `type: llm`

#### Create (prompts — if not already externalized)
- [ ] Ensure each manifest node has a `prompt_ref` pointing to a prompt module, or inline `system_prompt` in node config. Currently the tools read `system_prompt` from state — this must move to the node's `prompt_ref`.

### Invariants
- `federated:*` tool bindings remain unchanged — these are real data tools.
- LLM node executor (`make_llm_node`) must not be modified — it already supports all needed features.
- `PlatformToolRegistry` must not break — just fewer tools registered.
- Commerce graph behavior must be identical post-migration (same prompts, same models, same I/O keys).

## 3. Execution Steps (Embedded ToDo)

### Phase 1: Audit & Prompt Extraction
- [ ] **Identify prompt sources**: For each content tool, trace where `system_prompt` comes from at runtime (state? hardcoded? project config?). Map prompt → graph node.
- [ ] **Create prompt modules** if needed: Each `type: llm` node requires either `prompt_ref: "module::VAR"` or inline `system_prompt` in config.

### Phase 2: Manifest Migration
- [ ] **enricher.yaml** — Convert `enrich` and `review` nodes:
  ```yaml
  # Before:
  - name: enrich
    type: tool
    tool_binding: router_generate_content
    config:
      tool_config:
        input_key: product_context
        output_key: enriched_content

  # After:
  - name: enrich
    type: llm
    prompt_ref: "contextunity.commerce.prompts.enricher::ENRICH_PROMPT"
    config:
      state_input_key: product_context
      state_output_key: enriched_content
      output_format: json
      temperature: 0.7
  ```
- [ ] **gardener.yaml** — Convert `classify` node similarly.
- [ ] **news_pipeline.yaml** — Convert `filter`, `plan`, `generate` nodes.

### Phase 3: Cleanup
- [ ] **Delete** `platform_tools/helpers/content.py` (entire file).
- [ ] **Delete** `platform_tools/content.py` (entire file).
- [ ] **Remove registration** from `platform_tools/__init__.py`:
  - Delete `from .content import register_router_content_tools` (L168)
  - Delete `register_router_content_tools(registry)` call (L170)
- [ ] **Remove from `__all__`** exports if present.

### Phase 4: Verification
- [ ] Run `uv run ruff check` across `services/router/` — no import errors.
- [ ] Run `uv run pytest tests/unit/cortex/` — no regressions.
- [ ] Run commerce graph tests (if any) — enricher, gardener, news_pipeline execute correctly.
- [ ] Verify Langfuse traces: LLM calls from migrated nodes now appear as proper trace spans with token usage.

### Phase 5: Documentation
- [ ] Update `AGENTS.md` if content tools are referenced.
- [ ] Add note to `.agents/lessons.md`: "Content tools migrated to LLM nodes — platform tools must never embed LLM calls."

## 4. Function-Level Refactoring Map

| Function / Class | File | Action | Reason |
|---|---|---|---|
| `require_model_key()` | `helpers/content.py:14` | **DELETE** | Model resolution handled by `make_llm_node` via manifest `model` field |
| `run_text_generation()` | `helpers/content.py:25` | **DELETE** | LLM invocation handled by `make_llm_node` |
| `ClassifyConfig` | `content.py:46` | **DELETE** | Replaced by `make_llm_node` config: `state_input_key`, `temperature`, etc. |
| `GenerateContentConfig` | `content.py:60` | **DELETE** | Same — standard LLM node config |
| `ReviewContentConfig` | `content.py:76` | **DELETE** | Same |
| `FilterContentConfig` | `content.py:89` | **DELETE** | Same |
| `PlanContentConfig` | `content.py:105` | **DELETE** | Same |
| `MatchSemanticConfig` | `content.py:118` | **DELETE** | Same |
| `_router_classify_executor()` | `content.py:134` | **DELETE** | Prompt composition moves to prompt module |
| `_router_generate_content_executor()` | `content.py:163` | **DELETE** | Same |
| `_router_review_content_executor()` | `content.py:195` | **DELETE** | Same |
| `_router_filter_content_executor()` | `content.py:231` | **DELETE** | Same |
| `_router_plan_content_executor()` | `content.py:265` | **DELETE** | Same |
| `_router_match_semantic_executor()` | `content.py:301` | **DELETE** | Same |
| `register_router_content_tools()` | `content.py:342` | **DELETE** | No tools to register |
| `register_router_content_tools` import | `__init__.py:168-170` | **DELETE** | Remove import + call |

## 5. User Review Required

> [!IMPORTANT]
> This migration:
> 1. **Deletes 2 files entirely** — `content.py` and `helpers/content.py` (450+ lines).
> 2. **Changes 3 manifest templates** — enricher, gardener, news_pipeline.
> 3. **Requires prompt extraction** — `system_prompt` currently comes from runtime state. Need to decide: inline in manifest config, or create prompt modules per commerce graph?
> 4. `router_match_semantic` is registered but has **no manifest user** — safe to delete without migration.
>
> **Requires explicit approval before execution.**
