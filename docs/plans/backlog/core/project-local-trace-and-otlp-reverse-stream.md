---
id: BKL-CORE-005
title: "On-prem reverse OTLP relay and project-local Execution Trace mirror"
doc_type: backlog
status: planned
services:
  - core
  - router
  - brain
kind: idea
priority: low
problem: "Standard Router -> OTLP export (ADR-0014) requires Router to reach the external Collector; firewalled on-prem or data-residency deployments where Router cannot initiate outbound connections to a customer's Collector need an inverted, authenticated delivery stream."
trigger: "Promote only when at least two concrete on-prem/data-residency deployments require private-network OTLP relay or project-local trace mirroring."
depends_on:
  - P-002
owners:
  - packages/core/src/contextunity/core/sdk/
  - services/router/src/contextunity/router/modules/observability/
---

# On-prem reverse OTLP relay and project-local Execution Trace mirror

## Distilled idea

- Standard direct OTLP export from Router (`otlp_profile.py` / `external_telemetry_runtime.py`) remains the primary 1.0 baseline; this idea covers ONLY firewalled reverse delivery.
- Add a separate closed protobuf stream (`ProjectObservabilityStream`, never overloading `ToolExecutorStream`) carrying two distinct frames:
  1. `OtlpTraceBatchDelivery` — live redacted OTel spans pushed to an optional project-local Collector adapter.
  2. `CompletedExecutionTraceDelivery` — post-commit replica of Brain's canonical Execution Trace (Brain remains authority; deduplicated by `(project_id, trace_id, schema_version, content_hash)`).
- Keep default `contextunity-core` / SDK light: optional runtime lives strictly behind an opt-in extra (`contextunity[project-observability]`), with fail-closed `project_id` binding, separate capabilities (`project:trace-sink:receive`, `project:otel-sink:receive`), and zero raw prompts/secrets crossing the stream.
