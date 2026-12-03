---
id: BKL-CORE-011
title: "Protobuf and public API versioning and deprecation policy"
doc_type: backlog
status: planned
services:
  - core
  - sdk
  - router
  - brain
  - shield
  - worker
kind: question
priority: high
problem: "Milestones add and remove RPCs and messages in contextunit, brain, router, shield, and worker protos (for example R-104 and B-002 delete dead RPCs, S-101..S-302 extend shield.proto) without a written rule for field numbering, reserved fields, deprecation windows, or how SDK and extension clients detect an incompatible server."
trigger: "Before the first RPC removal ships (R-104 and B-002 in 0.6), or before any external consumer pins a released SDK."
depends_on:
  - R-104
  - B-002
  - P-205
owners:
  - docs/architecture/contextunit-protocol.md
---

# Protobuf and public API versioning

Decide and document:

- Field and RPC numbering rules: additive changes only within a release line;
  removed fields and RPCs become `reserved`.
- Deprecation window for RPCs, SDK functions, and manifest fields, and how the
  lockstep release notes announce removals.
- A server version handshake or capability call the SDK uses to fail fast on
  an incompatible service.
- Where `buf breaking` (or an equivalent check) runs in CI.
