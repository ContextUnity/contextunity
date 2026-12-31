---
id: P-005
title: Per-Token Request Limit in the Shared gRPC Interceptor
doc_type: contract
status: planned
services:
- core
- brain
- router
- worker
- shield
release: '0.7'
depends_on:
- P-003
- P-104
guidance:
  hitl: pro
owners:
- packages/core/src/contextunity/core/security/interceptors.py
- packages/core/src/contextunity/core/security/request_limit.py
- packages/core/src/contextunity/core/security/interceptor_request_policy.py
- packages/core/src/contextunity/core/config/models.py
- packages/core/tests/test_token_request_limit.py
- docs/architecture/security-model.md
- docs/environment.md
- services/brain/src/contextunity/brain/service/interceptors.py
- services/router/src/contextunity/router/service/interceptors.py
- services/worker/src/contextunity/worker/interceptors.py
- services/shield/src/contextunity/shield/service/interceptors.py
- tests/test_service_mesh_auth.py
- tests/contracts/test_token_request_limit_coverage.py
invariants:
- 'INV-TOKEN-REQUEST-LIMIT: When the C0 request limit is enabled, every service counts accepted requests per verified token identity in the shared Core interceptor and rejects requests over the configured rate with RESOURCE_EXHAUSTED, without affecting other tokens; the limit is off by default and behaves the same in light and full run modes.'
---

# Per-Token Request Limit in the Shared gRPC Interceptor

## Outcome and Purpose

A valid token can send any number of requests today. Router runs are bounded
by the run budget and Brain has a read bulkhead, but nothing limits one token.
[ADR-0024](../../adr/0024-single-platform-command-targets-and-run-modes.md) names
this as the one risk that existing controls do not cover when a service on a
laptop uses a token for a production service. This milestone closes it for
every caller, not only laptops.

After this milestone an operator can set a request rate per token in C0
configuration. A token over its rate gets a clear error; everyone else is
unaffected.

Authority: [security model](../../architecture/security-model.md),
[ADR-0017](../../adr/0017-auth-runtime-postures-and-signed-project-binding.md).

### Current reality

- The shared Core interceptor verifies tokens and permissions and has no
  request counter.
- Router enforces a run-level budget; Brain bounds concurrent reads. Neither
  is keyed by token.

### Non-goals

- Cost or token-economics budgets
  ([R-401](../router/R-401-agent-token-economics-and-release-gates.md)).
- Limits by tenant, project, or network address.
- New token fields; the limit is deployment configuration, not a token claim.
- Forge HTTP routes.

---

## Tasks in this milestone

### task: core-per-token-request-limit

```yaml
task_ref: core-per-token-request-limit
target: "Add a default-off, C0-configured request rate per verified token identity to the shared Core interceptor, counted in the run mode's shared store"
contract_revision: 1
depends_on:
  - P-003:token-verification-and-session-caching
  - P-104:core-run-mode-host-store-and-local-up-switch
tags: [default]
scope:
  - packages/core/src/contextunity/core/security/request_limit.py
  - packages/core/src/contextunity/core/security/interceptors.py
  - packages/core/src/contextunity/core/security/interceptor_request_policy.py
  - packages/core/src/contextunity/core/config/models.py
  - packages/core/tests/test_token_request_limit.py
  - docs/architecture/security-model.md
  - docs/environment.md
status: planned
invariants:
  - "INV-TOKEN-REQUEST-LIMIT"
acceptance_criteria:
  - "GIVEN the limit disabled (the default) WHEN any request arrives THEN interceptor behaviour is unchanged."
  - "GIVEN the limit enabled with a rate and burst WHEN one token exceeds it THEN further requests from that token are rejected with RESOURCE_EXHAUSTED and a retry hint until the rate allows them, while requests from other tokens in the same interval are accepted."
  - "GIVEN a request whose token fails verification WHEN it arrives THEN it is rejected as before and consumes no allowance; the counter key is the verified token identity, never an unverified header value."
  - "GIVEN two copies of a service in full run mode WHEN one token calls both THEN the limit applies to their combined count; in light run mode the count is kept in the host store; an unavailable counter store fails closed for limited tokens and is reported in service health."
  - "GIVEN a streaming RPC WHEN it is opened THEN it counts as one request, and the number of concurrently open streams per token is bounded by its own configured value."
  - "GIVEN service principals configured as exempt WHEN they call THEN they are not limited, and the exemption list is explicit C0 configuration."
```

### task: services-adopt-request-limit

```yaml
task_ref: services-adopt-request-limit
target: "Enable the shared limit path in Brain, Router, Worker, and Shield interceptors and prove one behaviour across them"
contract_revision: 1
depends_on:
  - core-per-token-request-limit
tags: [default]
scope:
  - services/brain/src/contextunity/brain/service/interceptors.py
  - services/router/src/contextunity/router/service/interceptors.py
  - services/worker/src/contextunity/worker/interceptors.py
  - services/shield/src/contextunity/shield/service/interceptors.py
  - tests/test_service_mesh_auth.py
  - tests/contracts/test_token_request_limit_coverage.py
status: planned
invariants:
  - "INV-TOKEN-REQUEST-LIMIT"
acceptance_criteria:
  - "GIVEN each of the four gRPC services with the limit enabled WHEN one token exceeds its rate THEN each returns RESOURCE_EXHAUSTED with the same error shape (table-driven per service)."
  - "GIVEN every RPC of every gRPC service WHEN the coverage contract test runs THEN each RPC passes through the limited interceptor path or is listed as exempt with a reason; an unlisted RPC fails the test."
  - "GIVEN health-check RPCs WHEN they are called THEN they are exempt and keep working for a token that is over its rate."
```
