---
id: PLAN-001
title: "Service Principal Execution Trace Artifact Identity and Authorization"
doc_type: plan
profile: in_place
status: planned
---

# Service Principal Execution Trace Artifact Identity and Authorization

Area: `core` (queued).

The planned [P-002 contract](../../milestones/P-002-service-principal-trace-artifacts.md)
owns the implementation scope, principal binding, authorization and proof obligations.

R-102 stores ordinary service traces with `user_id=None` and rejects both required
and best-effort protected capture without a user before provider execution. Core
artifact identity and Brain artifact authorization require a non-empty user.

P-002 adds protected service artifacts with a verified typed principal propagated
through Router, Brain, Shield and archive storage. Nullable user ID alone cannot
establish ownership. Existing tenant, signed project, capability, encryption,
idempotency and retention boundaries remain enforced under ADR-0017/0018.

[P-001 token identity unification](../../milestones/P-001-token-identity-unification.md)
owns token issuance and principal identifier syntax. It is a prerequisite, distinct
from service artifact authorization. This proposal does not claim implementation.
