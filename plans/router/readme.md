# contextrouter plans

## active

- `high_secure_tool_enforcement.md` — SecureTool(BaseTool) with mandatory permission checks on every tool call
- `high_plugin_architecture.md` — plugin system: manifest, capability isolation (~60% implemented)
- `high_rag_settings_evaluation_framework.md` — config sweep + LLM judging for RAG
- `cli_backends_integration.md` — CLI agents as dispatcher tools (0% implemented, large spec)

## done

- `done/gardener_architecture.md` — gardener enrichment: hybrid LLM+deterministic taxonomy
- `done/dispatcher_agent_implementation.md`
- `done/dispatcher_security_improvements.md`
- `done/implementation_order.md` — phase tracker (all key phases complete)
- `done/secure_dispatcher_analysis.md` — security_guard_node + HITL implemented
- `done/trace_handling_architecture.md` — reflect nodes + security_flags in traces
- `done/retrieval_architecture.md` — RAG pipeline with Brain backend working
- `done/high_observability_provenance_tracing.md` — subsumed by trace_handling
- `done/high_google_voice_personal_assistant.md` → moved to `spatial/`
- `done/mid_multi_instance_scaling.md` — superseded (old HTTP API, now gRPC)
- `done/mid_multi_instance_safe_state.md` — superseded

## notes

- Router security boundaries must stay aligned with runtime code in `services/contextrouter/`.
- Voice/audio plans moved to `spatial/` (Spatial domain).
- Scaling concerns now covered by `unity/mid_health_checks_kubernetes.md`.