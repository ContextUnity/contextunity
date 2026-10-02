---
title: "Codebase inspection checklist"
doc_type: contract
---

# Codebase inspection checklist

Use this checklist for a current source rescan. Do not rely on the historical
Phase 0 audit for present paths.

## Services and entrypoints

- [ ] Router: `services/router/`, `contextrouter serve`.
- [ ] Brain: `services/brain/`, `contextbrain serve`.
- [ ] Worker: `services/worker/`, `contextworker serve|temporal`.
- [ ] Shield: `services/shield/`, `contextshield serve`.
- [ ] Forge: `services/forge/`, dashboard and operational CLI entrypoints.
- [ ] Confirm retired View/Workshop/Zero code is not a runtime dependency.

## Contracts and state

- [ ] Inspect protobufs in `packages/core/protos/` and regeneration through
  `packages/core/compile_protos.sh`.
- [ ] Inspect Brain migrations and Postgres/SQLite store parity.
- [ ] Verify config parse is pure and runtime endpoint resolution is explicit.
- [ ] Trace tenant/token validation from gRPC boundary to each store call.

## Compiler and execution

- [ ] Inspect Router manifest validators and `cortex/compiler/`.
- [ ] Identify the production caller for every config/contract change.
- [ ] Verify gate-off, missing-evidence, and provider failure behavior.
- [ ] Trace each service boundary through current callers and tests.

## Tests and delivery

- [ ] Locate unit, integration, live-infra, and pre-push lanes.
- [ ] Compare documentation commands/paths with current entrypoints/source.
- [ ] Compare task claims with current source and the active work record.
- [ ] Regenerate the LLM-context artifact only after source and docs settle.
