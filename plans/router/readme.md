# contextrouter plans

## active

- `gardener_architecture.md` — gardener enrichment: hybrid LLM+deterministic taxonomy
- `high_plugin_architecture.md` — plugin system: YAML-described bundles
- `high_google_voice_personal_assistant.md` — voice assistant roadmap
- `high_rag_settings_evaluation_framework.md` — config sweep + LLM judging for RAG
- `mid_multi_instance_scaling.md` — horizontal scaling strategies
- `cli_backends_integration.md` — CLI agents as dispatcher tools

## done

- `done/dispatcher_agent_implementation.md`
- `done/dispatcher_security_improvements.md`
- `done/implementation_order.md` — phase tracker (all key phases complete)
- `done/secure_dispatcher_analysis.md` — security_guard_node + HITL implemented
- `done/trace_handling_architecture.md` — reflect nodes + security_flags in traces
- `done/retrieval_architecture.md` — RAG pipeline with Brain backend working
- `done/high_observability_provenance_tracing.md` — subsumed by trace_handling

## notes

- router security boundaries must stay aligned with runtime code in `services/contextrouter/`.