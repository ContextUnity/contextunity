---
id: P-201
title: "SDK bootstrap and Django client"
doc_type: contract
repository: contextunity
project: contextunity
status: planned
owners:
  - packages/core/src/contextunity/core/sdk/
  - packages/django/
invariants:
  - "INV-SDK-SINGLETON-RUNTIME: One process-local SDK runtime per manifest identity with a dedicated event-loop thread, shared channel reuse across requests, and bounded cleanup on close."
  - "INV-SDK-ELECTION: Exactly one worker process per deployment claims the OS election lock in .contextunity/runtime to publish manifest/secrets/schedules and run BiDi ToolExecutorStream. Non-owners run client-only mode."
  - "INV-SDK-DJANGO-INTEGRATION: contextunity.django lives in an isolated packages/django package, hooking into standard ASGI lifespan and WSGI post-fork without overriding the host ASGI factory, exposing contextunity_client() with request-scoped auth binding."
  - "INV-SDK-BOOTSTRAP-RETIREMENT: The legacy bootstrap_django() entrypoint delegates to contextunity_client() without breaking standalone caller tests."
depends_on: []
---

# SDK bootstrap and Django client

## Outcome and purpose

Admit the unified SDK architecture from `H-platform-unified-sdk-bootstrap-and-django-client`.
Core owns the embedded project runtime, process-level executor election, reusable gRPC
transport, while the isolated `packages/django` package exposes `contextunity.django` and `contextunity_client`.
Commerce and Traverse consume this client directly, eliminating custom bootstrap copies.

---

## Tasks in this milestone

### task: django-client-bootstrap

```yaml
task_ref: django-client-bootstrap
target: Expose isolated packages/django integration package, typed contextunity_client accessor binding ADR-0017 signed project posture, manifest resolution from CU_MANIFEST_PATH or BASE_DIR, and request-bound auth
proof_policy: seam-test-first
contract_revision: 3
scope:
  - packages/django/
  - packages/core/src/contextunity/core/sdk/client.py
  - packages/core/src/contextunity/core/sdk/bootstrap/preparation.py
  - packages/core/tests/sdk/test_bootstrap_client_auth.py
  - packages/django/tests/
```

### task: in-process-runtime

```yaml
task_ref: in-process-runtime
target: Run Router calls through long-lived SDK event-loop thread with reusable channels, bounded sync stream bridge, and InProcessTransport
proof_policy: seam-test-first
contract_revision: 2
depends_on:
  - django-client-bootstrap
scope:
  - packages/core/src/contextunity/core/sdk/bootstrap/loop.py
  - packages/core/src/contextunity/core/sdk/clients/
  - packages/core/src/contextunity/core/sdk/streaming/sync_bridge.py
  - packages/core/tests/sdk/test_inproc_runtime.py
```

### task: executor-election

```yaml
task_ref: executor-election
target: Enforce single-worker OS-lock election in .contextunity/runtime so only one worker registers the manifest and runs BiDi ToolExecutorStream, while non-owners operate client-only
proof_policy: seam-test-first
contract_revision: 2
depends_on:
  - in-process-runtime
scope:
  - packages/core/src/contextunity/core/sdk/bootstrap/election.py
  - packages/core/src/contextunity/core/sdk/bootstrap/api.py
  - packages/core/tests/sdk/test_election.py
```
