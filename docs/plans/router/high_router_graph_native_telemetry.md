# Router: graph-native telemetry & token accounting (post–LangChain)

**Initiative**: `services/router` — observability, execution mixins, cortex LLM/tool paths  
**Priority**: High  
**Status**: 📋 Planning  
**Related**: `docs/plans/router/high_drop_langchain.md` (parent initiative; this plan is the **telemetry / tracing / billing** slice)

## 1. Context & Goal

- **What**: Replace LangChain-centric tracing (`AsyncCallbackHandler`, `get_async_callback_manager_for_config`, `LLMResult` bridging in `model_telemetry`) with a **router-owned** telemetry layer driven by **(a)** graph/node lifecycle and **(b)** a single **LLM invocation wrapper** used by all providers (`generate` / `stream`).
- **Rationale & impact (mandatory)**:
  - **Correctness**: Today, totals for clients (`_token_usage`) and nested steps come from **two partially overlapping mechanisms** — reducer state (`acc_tokens`, SQL/visualizer) vs **callback-derived spans** (`BrainAutoTracer` + `merge_token_usage`). Manifest LLM nodes (`make_llm_node`) **do not write `_token_usage`** and rely on the tracer path; several platform tools call **`llm.generate` / `stream` without `model_telemetry`**, leaving holes for both state and spans.
  - **De-risking LangChain removal**: Dropping `langchain-core` without a replacement tracer breaks **View / Brain nested_steps**, Langfuse hooks that piggyback on the same callback list, and any consumer of `merge_token_usage`.
  - **Operational clarity**: One explicit contract — *where* usage is recorded, *how* it flows into `ExecuteAgent` / `StreamAgent` payloads and `log_execution_trace` — reduces regressions like stream-only zeroing of `_token_usage`.

## 2. Boundaries & Invariants

- **Must not break (until an explicit major version decision)**:
  - gRPC payloads: final graph dict still exposes **`_token_usage`** `{input_tokens, output_tokens, total_cost}` and **`wall_ms`** for project UIs (e.g. nszu `build_agent_steps`).
  - Brain trace contract: `log_execution_trace(..., token_usage=..., steps=...)` must remain populated at parity or better.
  - **Shield / token provenance**: `secure_node` and execution token attenuation paths that reference `_token_usage` must stay consistent (`services/router/src/contextunity/router/cortex/secure_node.py`).
- **Explicitly in scope**:
  - `BrainAutoTracer` and mixins under `services/router/src/contextunity/router/modules/observability/`
  - `model_telemetry` and `dispatch_custom_event("brain_event", ...)` call sites in cortex executors
  - `merge_token_usage` / `prepare_execution` callback wiring in `services/router/src/contextunity/router/service/mixins/execution/`
- **Out of scope (defer to parent plan)**:
  - Full removal of **LangGraph** as the state machine (this plan assumes graph **or** a compatible runtime that still exposes node-level lifecycle; parent `high_drop_langchain.md` may retain LangGraph initially).
  - Rewriting all provider SDK integrations — here we only require a **stable hook surface** from those clients.

## 3. Target architecture (contract)

1. **`TelemetryContext` (or equivalent)** — async context / explicit argument passed from `AgentExecutionMixin` into graph `config`, containing:
   - `record_node_start(node_name, input_preview=...)`
   - `record_node_end(node_name, status, output_preview=...)`
   - `record_llm_start(node_name, model_key, prompt_version, args_preview=...)`
   - `record_llm_end(node_name, usage, cost, latency_ms, text_preview=...)`
   - `record_tool_start/end` mirroring what `BrainAutoTracer` captures today for `BaseTool.ainvoke`.
2. **Single LLM entry** — all router code paths call **`router_llm_invoke(...)`** (name TBD) instead of raw `llm.generate` / `stream`; that function:
   - calls provider,
   - normalizes `ModelResponse.usage` into **both** `TelemetryContext` **and** optional **state reducer** `acc_tokens` when `state` is provided,
   - avoids any LangChain `LLMResult` construction.
3. **Graph-level events** — `StreamAgent` / future runner subscribes to **node start/end** from the runtime to drive progress SSE; nested detail comes from `TelemetryContext`, not from `astream_events` LangChain event shapes.
4. **`merge_token_usage` evolution** — once every LLM path writes cumulative `_token_usage` in state:
   - either **delete merge** and use **state only** for `token_usage` in traces + client,
   - or keep **max(state, telemetry_buffer)** for one release as a safety flag (`CU_ROUTER_TOKEN_USAGE_SOURCE=state|merge`).

## 4. Execution steps (embedded ToDo)

### Phase A — Inventory & contract freeze

- [ ] **A1**: Freeze the public shape of `_token_usage` and `steps` / `nested_steps` consumed by **view** and **project SDKs** (document in this plan’s appendix if anything diverges from code).
- [ ] **A2**: Extend the internal audit table (manifest LLM, `invoke_model`, `generate.py` stream, `synthesizer` / `intent` / `suggest` / `content` / `rlm`) into a checklist file under `docs/plans/router/` appendix section *or* a small `docs/plans/router/_appendix_token_paths.md` if the table grows — **keep the master checklist here**.
- [ ] **A3**: List every `dispatch_custom_event("brain_event", ...)` producer and map each to a future **`telemetry.emit(...)`** call (`services/router` grep for `dispatch_custom_event` and `brain_event`).

### Phase B — Introduce router telemetry API (no behavior change)

- [ ] **B1**: Add `TelemetryContext` interface + **no-op** implementation in `services/router/src/contextunity/router/modules/observability/` (new module, e.g. `graph_telemetry.py`).
- [ ] **B2**: Thread context through `prepare_execution` → `run_config` analogue (today `RunnableConfig["callbacks"]`; design the **non–LangChain** carrier: e.g. `metadata["_router_telemetry"]` or a `contextvars` token set in `AgentExecutionMixin` before `ainvoke` / `astream_events`).
- [ ] **B3**: Unit tests: context is visible inside a dummy node when set by mixin (no LangChain dependency in the test harness if possible).

### Phase C — Dual-write: LangChain callbacks + new telemetry

- [ ] **C1**: Implement `RouterTelemetryRecorder` that builds the **same span tree shape** as today’s `BrainAutoTracer.root_spans` (golden-file JSON tests from captured fixtures).
- [ ] **C2**: From `model_telemetry`, call **`record_llm_*`** on the context **in addition to** existing `on_llm_end` (feature flag `CU_ROUTER_TELEMETRY_DUAL_WRITE=1`).
- [ ] **C3**: Wire **node start/end** from LangGraph `astream_events` / compile wrapper into `record_node_*` (dual-write behind the same flag).
- [ ] **C4**: Compare `merge_token_usage` vs **state-only** on integration fixtures; document max delta.

### Phase D — State canonicalization (`_token_usage` everywhere)

- [ ] **D1**: Update **`make_llm_node`** (`node_executors/llm.py`) to merge `response.usage` into **`_token_usage`** via shared helper (same shape as `acc_tokens` / `TokenUsageDict`).
- [ ] **D2**: Migrate **raw** `llm.generate` / `stream` call sites (`generate.py`, `synthesizer.py`, `suggest.py`, `intent.py`, `helpers/content.py`, `rlm.py`, `modules/transformers/*`) to the single **`router_llm_invoke`** wrapper **or** explicitly attach usage into state / telemetry at each return site — **no path left untracked**.
- [ ] **D3**: Add regression tests: each migrated path asserts non-zero usage on a stub model when the stub returns fixed `usage`.

### Phase E — Cut over & remove LangChain dependency from tracer

- [ ] **E1**: Replace `BrainAutoTracer(LangchainCallbackMixin, BrainEventMixin, AsyncCallbackHandler)` with **`GraphTelemetryTracer`** that implements only the hooks **we** invoke (no `langchain_core.callbacks`).
- [ ] **E2**: Replace `dispatch_custom_event` brain events with **`telemetry.emit_brain_event(...)`** that feeds the same consumer as today’s `BrainEventMixin` (or fold brain events into the unified recorder).
- [ ] **E3**: Remove `model_telemetry`’s LangChain `LLMResult` / `ChatGeneration` construction; keep the same outward behavior for providers.
- [ ] **E4**: Simplify `merge_token_usage` per decision in §3.4; update `StreamAgent` / `ExecuteAgent` docstrings accordingly.
- [ ] **E5**: Run `uv run ruff check services/router/` and `uv run --package contextunity-router pytest services/router/tests/` (full router suite).

### Phase F — Documentation & closure

- [ ] **F1**: Update `services/router/AGENTS.md` (telemetry section) and cross-link from `docs/plans/router/high_drop_langchain.md` to this plan.
- [ ] **F2**: Astro / canonical docs: add a short architecture note under `docs/website/` if there is an existing Router observability page (follow site conventions).
- [ ] **F3**: On completion, move this file to `docs/plans/router/done/` per repo planning rules and run MemPalace sync.

## 5. User review required

> [!IMPORTANT]
> - **Dual-write phase (C)** may temporarily increase CPU and log volume; gate with an env flag defaulting off in production until validated.
> - **Single source for billing (`_token_usage` only)** is a **behavioral contract change** for any client that relied on tracer-only totals when state was zero — coordinate with **nszu** and any other `stream_agent` consumers before flipping `merge` off.
> - Confirm whether **LangGraph stays** for v1 of this plan; if LangGraph is also removed, Phase C must be retargeted to whatever **node lifecycle** API replaces `astream_events`.

---

**Approval**: Execution of Phases B–E should not start until this plan is explicitly approved for implementation (per `create-contextunity-plan` skill).
