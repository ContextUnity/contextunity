---
title: "Runbooks index"
doc_type: guide
---

# Runbooks

Operational procedures for the current checkout. Run commands from the
repository root unless a runbook says otherwise. Environment variables are
listed in [the environment reference](../environment.md).

## Local development

- [Local TUI and user-service lifecycle](local-tui-lifecycle.md) — `contextunity tui` and the current-user `local start|status|stop` units.
- [Mutation testing](mutation-testing.md) — targeted mutation runs over changed services.
- [ACDD local execution](acdd.md) — ACDD validation, lint, and task workflow commands.

## Service operations

- [Router operations](router-operations.md) — starting `contextrouter serve` and Router startup checks.
- [Router FaultSpool](router-fault-spool.md) — inspecting the Router-local UDB delivery spool.
- [Brain diagnostics](brain-diagnostics.md) — starting Brain and diagnosing its storage and DebugCases.
- [Document graph enrichment operations](document-graph-enrichment.md) — diagnosing the private revision-bound document graph path.
- [Phase 5 golden retrieval](phase5-golden-retrieval.md) — tenant-scoped retrieval golden path.
- [Memory Synthesis observability](memory-synthesis-observability.md) — Worker-owned maintenance over Conversation History.
- [Worker operations](worker-operations.md) — Worker service modes, Temporal pollers, and one-shot jobs.
- [Shield policy management and sync](shield-policy-sync.md) — synchronizing Shield policy after manifest or permission changes.
- [ContextForge dashboard operations](view-operations.md) — starting and operating the Forge dashboard.

## Deployment

- [Ansible deployment](ansible-deployment.md) — deployment automation under `infrastructure/ansible/`.

## Extensions

- [Django template rendering](django-template-rendering.md) — template rendering for the optional Commerce extension.
