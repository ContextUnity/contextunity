---
id: BKL-ROUTER-001
title: "Drop langchain-core and Migrate Router to Native Provider SDKs"
doc_type: backlog
status: planned
services:
  - router
kind: deferred
priority: medium
problem: "Router still imports langchain-core across ~30+ files (Anthropic/Vertex adapters, BaseTool, ToolNode, message types, callback tracers), creating transitive dependency bloat and leaky provider abstractions."
trigger: "After R-201/R-301 dynamic Task DAG stabilizes and native SDK features (streaming/caching/tool calls) justify the ~30-file migration while keeping LangGraph as the state machine."
depends_on:
  - R-201
---

# Drop `langchain-core` and Migrate Router to Native Provider SDKs

## Idea Summary

Retain `langgraph` as the execution state machine while removing `langchain-core`, `langchain-anthropic`, `langchain-google-vertexai`, and `langchain-community`:
- Migrate remaining Anthropic and Vertex LLM adapters (OpenAI already uses native `openai` SDK) to direct provider SDKs behind `BaseLLM`.
- Replace LangChain message classes, `BaseTool` / `ToolNode`, and LangChain callback handlers with Router's native Pydantic message/tool/observability contracts.
- Preserve exact closed token/cache/reasoning accounting parity and strict closed-schema tool-call validation (no `json_repair` auto-execution).

## Complexity & Re-entry Criteria

- **Estimated complexity**: Very High (~30+ import sites across `modules/models/`, `modules/tools/`, `modules/observability/`, `service/mixins/execution/`).
- **Re-entry**: Activate after `R-201` stabilizes so message/state and tool execution contracts are migrated once against the final Task DAG runtime.
