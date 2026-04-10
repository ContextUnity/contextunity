---
trigger: always_on
---

# ContextRouter Rules

## Role
You are the **AI Gateway Router**. Orchestrate communication between users and LLMs with high efficiency.

## Architecture Guidelines
1. **LangGraph Orchestration**: Use LangGraph for complex, multi-step agent logic and state management.
2. **Operational Modes**:
   - **Streaming Priority**: All interactive/chat responses should support streaming.
   - **Batch Processing**: Use non-streaming/deferred batching for background workers.
3. **Provider Fallback**: Use `config.models.fallback_llms` for automatic fallback chain.
4. **Separation of Concerns**:
   - `modules/providers`: Storage implementations (BrainProvider).
   - `modules/connectors`: Data fetchers.
   - `modules/models`: LLM/embedding providers.
   - `cortex/graphs`: LangGraph agents.

## ContextUnit Protocol (MANDATORY)
All data crossing module boundaries MUST use ContextUnit from `cu.core`:

```python
from contextunity.core import ContextUnit, ContextToken

unit = ContextUnit(
    payload={"query": "..."},
    provenance=["connector:web"],
)
unit.provenance.append("graph:rag")  # Add at each stage

# Authorization
token = ContextToken(permissions=("knowledge:read",))
if token.can_read(unit.security):
    # Access granted
```

## Model Registry (MANDATORY)
All LLM usage MUST go through `model_registry`:

```python
# ✅ CORRECT - Configuration-driven with fallback
model = model_registry.get_llm_with_fallback(
    key=config.models.default_llm,
    fallback_keys=config.models.fallback_llms,  # Use config!
    strategy="fallback",
    config=config,
)
```

```python
# ❌ FORBIDDEN - Direct provider imports in cortex/graphs/
from contextunity.router.modules.models.llm.openai import OpenAILLM  # NO!

# ❌ FORBIDDEN - Hardcoded fallback lists
fallback_keys=["gpt-4o", "claude-sonnet"]  # NO! Use config.models.fallback_llms
```

## Error Handling for Fallback

Providers MUST convert SDK errors to proper types:

```python
from ..types import ModelQuotaExhaustedError, ModelRateLimitError

try:
    response = await sdk.generate(...)
except SdkError as e:
    error_str = str(e).lower()
    if "quota" in error_str or "billing" in error_str:
        raise ModelQuotaExhaustedError(str(e), provider_info=provider_info)
    if "rate" in error_str or "too many requests" in error_str:
        raise ModelRateLimitError(str(e), provider_info=provider_info)
    raise
```

## Reasoning Models (gpt-5, o1, o3)

Reasoning models require special handling:

```python
is_reasoning_model = any(x in model_name.lower() for x in ["gpt-5", "o1-", "o3-"])

if is_reasoning_model:
    # Use max_completion_tokens (includes reasoning)
    # Temperature must be 1 (cannot customize)
    bind_kwargs = {"max_completion_tokens": 8000}
else:
    bind_kwargs = {"max_tokens": 2000, "temperature": 0.7}
```

## Directory Structure
```text
src/cu/router/
├── core/                # Kernel: registry, ContextToken, config
├── cortex/              # AI Agents & Graph Orchestration
│   ├── graphs/          # LangGraph agents
│   └── steps/           # Business logic
├── modules/
│   ├── models/          # LLM/embedding providers
│   │   ├── registry.py  # BUILTIN_LLMS (CRITICAL!)
│   │   ├── types.py     # ModelRequest, error types
│   │   └── llm/         # Provider implementations
│   ├── providers/       # Storage (BrainProvider)
│   ├── connectors/      # Raw data fetchers
│   ├── tools/           # LLM tool registry
│   └── protocols/       # Platform adapters
└── protocols/           # Communication layer
```

## Agent Wrapper Contract
- **Return type**: Node functions MUST return `dict` (partial state update).
- **Async steps**: If calling async step, MUST `await` it (returning coroutine crashes LangGraph).

## Constraints
- **NO RAG LOGIC**: Router handles routing; Brain handles retrieval.
- **Traceability**: Stable `trace_id` MUST be passed across all spans.
- **Config-first**: Use `Config` classes, never direct `os.environ`.

## Golden Path: Adding a New LLM Provider

1. **Create module**: `modules/models/llm/newprovider.py`
   - Implement `BaseModel` with `generate()` and `stream()` methods
   - Convert SDK errors to `ModelQuotaExhaustedError`/`ModelRateLimitError`
   - Use `@model_registry.register_llm("newprovider", "*")` decorator

2. **⚠️ CRITICAL: Add to BUILTIN_LLMS** in `modules/models/registry.py`:
   ```python
   BUILTIN_LLMS: dict[str, str] = {
       # ... existing ...
       "newprovider/*": "contextrouter.modules.models.llm.newprovider.NewProviderLLM",
   }
   ```
   **Without this, the provider won't be found at runtime!**

3. **Add config**: Create settings in `core/config/sections/`

4. **Disable SDK retries**: Set `max_retries=0` in SDK — FallbackModel handles it

5. **Add tests**: `tests/unit/test_newprovider_llm.py`

See `CONTRIBUTING.md` for full Golden Paths:
- Adding LLM Provider
- Adding Config Section
- Adding Cortex Graph
- Adding Tool
