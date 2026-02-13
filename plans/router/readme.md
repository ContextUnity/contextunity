# contextrouter plans

## active

- `implementation_order.md` — canonical phase order
- `retrieval_architecture.md` — retrieval flow and brain integration
- `high_gardener_brain_grpc_migration.md` — remove direct db path
- `secure_dispatcher_analysis.md` — target security model and migration notes
- `high_observability_provenance_tracing.md` — tracing and provenance expansion
- `high_unified_memory_architecture.md` — memory model
- `high_pro_postgres_memory_suite.md` — postgres-based memory extensions
- `high_plugin_architecture.md` — plugin system
- `high_google_voice_personal_assistant.md` — voice assistant roadmap
- `high_rag_settings_evaluation_framework.md` — evaluation framework
- `mid_multi_instance_scaling.md` — multi-instance runtime
- `low_gcs_fuse_assets.md` — infra assets
- `cli_backends_integration.md` — cli/backend integration
- `gardener_architecture.md` — gardener architecture baseline
- `shield_zero_integration_gap.md` — integration gap and closure plan

## done

- `done/dispatcher_agent_implementation.md`
- `done/dispatcher_security_improvements.md`

## notes

- router security boundaries must stay aligned with runtime code in `services/contextrouter/`.
- if dispatcher changes invalidate analysis assumptions, update `secure_dispatcher_analysis.md`.