---
name: Router Operations
description: Manage ContextRouter agents (LangGraph) and RAG pipeline.
---

# Router Operations Skill

Use this skill to manage Reasoning Agents and Retrieval logic.

## Model Registry (MANDATORY in cortex/graphs/)

All LLM usage in agents must go through `model_registry`:

```python
from contextrouter.modules.models import model_registry
from contextrouter.core import get_core_config

config = get_core_config()

# General LLM (configuration-driven)
model = model_registry.get_llm_with_fallback(
    key=config.models.default_llm,  # From CONTEXTROUTER_DEFAULT_LLM
    fallback_keys=[],
    strategy="fallback",
    config=config,
)

# Specific provider (when needed)
model = model_registry.create_llm("perplexity/sonar", config=config)
```

**FORBIDDEN in cortex/graphs/**:
- `from contextrouter.modules.models.llm.openai import OpenAILLM`
- `if not config.openai.api_key:` checks
- Direct model instantiation (e.g., `OpenAILLM(...)`)

**Enforcement**: `scripts/check_architecture.py` runs in pre-commit and CI.

## Tools
- `langgraph`: Inspect graph definitions in `contextrouter/cortex/graphs/`.

## Common Tasks

### 1. Execute Agent (CLI)
```bash
# Assuming a CLI wrapper exists or python script
python -m contextrouter.cli execute gardener --input "..."
```

### 2. Review Retrieval Config
Check `contextrouter/modules/retrieval/rag/settings.py` for RAG parameters.

### 3. Check Architecture Compliance
```bash
cd contextrouter && python scripts/check_architecture.py
```
