# ContextRouter — Agent Instructions

AI Gateway and Agent Orchestration service.

## Entry & Execution
- **Workspace**: `services/router/`
- **Run**: `uv run python -m contextunity.router` (gRPC) or `contextunity.router serve` (API)
- **Tests**: `uv run --package contextunity-router pytest`
- **Lint**: `uv run ruff check .`

## Strict Boundaries & Invariants
1. **Model Registry ONLY**: All LLM calls MUST go through `model_registry`. Direct provider imports in `cortex/graphs/` or `cortex/steps/` are FORBIDDEN.
2. **ContextUnit Protocol**: All data crossing module boundaries must use the `ContextUnit` envelope from `contextunity.core`.
3. **Project Isolation**: No hardcoded project-specific logic. Use the plugin framework (`PluginContext`) or manifest-driven tool registrations.
4. **Config-First**: Use `RouterConfig` classes. Direct `os.getenv` or `os.environ` lookups are prohibited.
5. **No Retrieval Storage**: Router handles routing and orchestration; Brain handles retrieval storage.
6. **Factory + Strict Config**: All graphs MUST compile via node/graph factories injecting Pydantic configurations, never hardcoding models in nodes.
7. **No Domain Imports**: Platform tools (`content.py`, etc.) are pure LLM capabilities and MUST NOT import from `commerce/` or other domain packages.

## Graph Compiler Invariants
- **YAML Compilation**: Compile graphs using validated templates under `cortex/templates/`.
- **Node Types**: Valid types are `llm`, `embeddings`, `agent`, and `tool`.
- **Config Merge**: Configuration merges hierarchically: `node override` -> `graph default` -> `RouterConfig` default.
- **Model Resolution**: Models resolve: `per-node model` -> `graph defaults.model` -> `CU_ROUTER_DEFAULT_LLM`.
- **Worker Callbacks**: Remote node execution (`ExecuteNode`) is only allowed for nodes explicitly declared in the graph's `router_callbacks` manifest list.

## LLM Provider & Reasoning Models Rules
- **Subclass BaseLLM**: New providers must subclass `BaseLLM`, implement `_generate()`/`_stream()`, and register in `BUILTIN_LLMS`.
- **Disable SDK Retries**: Set `max_retries=0` in vendor SDKs; `BaseLLM.generate()` handles retries natively.
- **SDK Error Conversion**: Providers must convert SDK exceptions into typed errors (`ModelRateLimitError`, `ModelQuotaExhaustedError`, etc.).
- **Reasoning Models**: For `gpt-5`, `o1`, or `o3` models, temperature must be `1` (cannot customize) and `max_completion_tokens` must be used instead of `max_tokens`.

## Agent Wrapper Contract
- **Node Output**: LangGraph node functions MUST return a `dict` representing a partial state update.
- **Async Execution**: Async steps MUST be awaited; returning a coroutine object will crash the graph runner.

---

## Workflow Routing Table (Slash Commands)

- **Connect project to ContextRouter** → [/connect-project-to-router](file:///.agents/workflows/connect-project-to-router.md)
