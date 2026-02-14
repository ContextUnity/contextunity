# contextbrain plans

## active

- `agent_memory_system.md` — master memory plan (5-layer architecture, retention, distillation)

## done

- all previous plans (implementation_order, grpc_integration_fixes, knowledge_architecture) superseded by `agent_memory_system.md`

## notes

- brain plans must match actual handler-level token enforcement in `services/contextbrain/`.
- memory retention pipeline implemented (Sprint 5.1) — daily cleanup + heuristic fact extraction.
- LLM-based fact distillation deferred to future sprint.