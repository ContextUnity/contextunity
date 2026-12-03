---
id: BKL-CORE-013
title: "Platform observability: service metrics, health SLOs, and alerting beyond economics and audit export"
doc_type: backlog
status: planned
services:
  - core
  - router
  - brain
  - shield
  - worker
  - forge
kind: idea
priority: medium
problem: "R-401 exports Router token and cost metrics and S-102 exports Shield audit logs, but no milestone owns per-service request latency, error-rate, queue-depth, and dependency-health metrics, service-level objectives, or alert rules that an operator can deploy."
trigger: "When the first multi-node PATH T deployment runs (after P-302 infrastructure hardening and W-001 durable Worker state)."
depends_on:
  - P-302
  - R-401
  - S-102
owners:
  - docs/architecture/observability.md
---

# Platform observability and SLOs

Scope to settle before admission:

- A shared Core metrics helper so every service emits the same request,
  error, and latency instruments with bounded cardinality.
- Health and readiness semantics per service (W-002 makes Worker health
  honest; others need the same).
- SLO definitions and alert rules shipped with the Ansible deployment.
- Boundary with Execution Trace and UDB per [ADR-0014](../../../adr/0014-execution-trace-udb-observability-boundary.md).
