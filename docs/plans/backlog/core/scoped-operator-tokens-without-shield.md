---
id: BKL-CORE-015
title: "Scoped operator tokens for remote access to a deployment without Shield"
doc_type: backlog
status: planned
services:
  - core
  - shield
  - cli
kind: deferred
priority: medium
problem: "In a deployment without Shield every holder of CU_PLATFORM_SECRET can mint any token, so there is no supported way to hand an operator's laptop a narrowly scoped, revocable token for that deployment."
trigger: "When the planned operator authorization mechanism (BKL-CORE-007) is promoted, or when a no-Shield deployment must be reached from operator machines."
depends_on:
  - P-103
  - S-002
---

# Scoped operator tokens for remote access to a deployment without Shield

## Gap

[ADR-0024](../../../adr/0024-single-platform-command-targets-and-run-modes.md)
lets a service started on a laptop use a service on a VPS with an ordinary
token. With Shield enabled, Shield issues that token with the permissions and
tenants the operator chose, and it can be revoked.

Without Shield, tokens are signed with the shared `CU_PLATFORM_SECRET`
([ADR-0017](../../../adr/0017-auth-runtime-postures-and-signed-project-binding.md)).
Whoever holds the secret can mint any token, and there is no issuer that
narrows or revokes one operator's access.

## Rule until this is solved

Mint the token on the deployment host and copy the token to the laptop. Never
copy the platform secret.

## Deferred

A proper answer needs a separate operator authorization mechanism. That
mechanism is already planned as
[BKL-CORE-007](user-management-auth-service.md) (human accounts, roles, and
audited admin workflows) and builds on the platform-admin principal of
[S-002](../../../milestones/S-002-signer-cross-tenant-policy-and-recovery.md).
This item only records the gap and waits for it; it designs nothing.
