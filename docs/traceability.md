# traceability and provenance

updated: 2026-02-13
status: active

## purpose

Define current trace/provenance expectations across router, brain, and worker.

## requirements

- propagate `trace_id` across gRPC calls
- preserve provenance chain in `ContextUnit`
- record trace/provenance metadata in episodic memory where applicable

## validation

- verify stored metadata includes `trace_id` and provenance for recorded events
- verify end-to-end flow keeps the same trace lineage for a single request

## references

- execution plan: `plans/execution_master_plan.md`
- docs alignment: `docs/documentation_alignment.md`
