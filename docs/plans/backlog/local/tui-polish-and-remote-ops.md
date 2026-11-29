---
id: BKL-LOCAL-001
title: "Local TUI polish and deferred privileged remote operations"
doc_type: backlog
status: planned
services:
  - cli
  - shield
  - forge
kind: idea
priority: low
problem: "Standalone local `contextunity tui` (CU-452) lacks bounded `/` journal filtering and `BufferedRichLog`, while remote non-loopback TUI attachment and privileged mutating actions remain deferred until Shield session/admin authority and Forge operator surfaces mature."
trigger: "Promote local polish when operator TUI ergonomics become a friction point; promote remote privileged TUI only after Shield admin/audit authority and Forge review queues prove terminal operations add distinct value."
depends_on:
  - P-101
  - S-102
  - F-201
owners:
  - packages/cli/src/contextunity/cli/tui/
  - packages/cli/src/contextunity/cli/local/
---

# Local TUI polish and deferred privileged remote operations

## Part 1: Local TUI residual polish (baseline CU-452 already shipped)

Delivered baseline covers standalone `contextunity tui`, loopback profile/target resolution, typed `ServiceHealthReader`, and `contextunity local start|status|stop` via `systemd --user`.

Remaining optional local polish:
- Add bounded `/` journal search/filter and `BufferedRichLog` over in-memory local buffers only (no durable log store).
- Add compositional `ServiceHealthReader` -> TUI integration proof and operator key-hint docs.

## Part 2: Deferred privileged and remote TUI operations

Capabilities intentionally kept out of local read-only TUI:
- Remote / non-loopback TUI attachment using Shield-issued short-lived operator tokens.
- Tenant-scoped and cross-tenant admin views backed by typed Security Audit query surfaces.
- Validated config reload, project re-index, and Worker job actions with explicit confirmation, idempotency, and Security Audit + UDB correlation.

## Non-negotiable boundaries

- Reuse the single Shield issuance and Security Audit authority; never cache raw project/bootstrap secrets or refresh tokens in TUI state.
- Never mutate service/project state via direct Redis, database, or process imports; never expose arbitrary shell commands or raw RPC names.
