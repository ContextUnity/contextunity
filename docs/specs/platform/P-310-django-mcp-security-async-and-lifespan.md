---
id: P-310
title: "Django MCP Security, Async Tool Dispatch, and ASGI/WSGI Lifespan Hardening"
spec: contract
doc_type: contract
status: planned
services:
  - django
release: "0.6"
depends_on: []
guidance:
  hitl: pro
owners:
  - packages/django/README.md
  - packages/django/AGENTS.md
  - packages/django/src/contextunity/django/tools/auth.py
  - packages/django/src/contextunity/django/tools/cli.py
  - packages/django/src/contextunity/django/tools/mcp_server.py
  - packages/django/src/contextunity/django/tools/dispatcher.py
  - packages/django/src/contextunity/django/management/commands/cu_tools.py
  - packages/django/src/contextunity/django/asgi.py
  - packages/django/src/contextunity/django/wsgi.py
  - packages/django/src/contextunity/django/client.py
  - packages/django/tests/test_tools_mcp_server.py
  - packages/django/tests/test_lifecycle.py
  - packages/django/tests/test_mcp_security_and_contracts.py
  - packages/django/tests/test_dispatcher_async_and_lifespan.py
invariants:
  - "INV-DJANGO-MCP-EXPLICIT-AUTH: Django MCP HTTP endpoints require Content-Type: application/json on POST, reject unauthenticated non-loopback requests, never accept raw CU_PROJECT_SECRET as a static HTTP bearer (ADR-0017), and never authenticate state-changing MCP calls via ambient session cookies without CSRF/Origin/Host validation."
  - "INV-DJANGO-ASYNC-SAFE-DISPATCH: Synchronous Django tool handlers and ASGI/WSGI lifespan hooks never block the ASGI event loop or execute synchronous Django ORM operations directly on the loop."
  - "INV-DJANGO-HONEST-LIFESPAN-AND-OUTCOMES: ASGI/WSGI shutdown surfaces runtime teardown failure instead of acknowledging completion, lifespan forwards events to wrapped ASGI apps, and cu_tools CLI and MCP share one strict typed boolean outcome and JSON-RPC 2.0 request-id contract."
acceptance_criteria:
  - "AC-1: GIVEN a Django MCP HTTP POST carrying only an ambient sessionid cookie, missing/non-JSON Content-Type, a cross-origin Origin/Host header, raw CU_PROJECT_SECRET, or an unauthenticated non-loopback request WHEN handled by the MCP server THEN the request is rejected fail-closed with 401/403/415 and zero tool execution; packages/django/README.md documents the updated auth posture and unauthenticated GET /health accurately; test_tools_mcp_server.py is updated with zero type: ignore suppressions (AUD-001 DEF-019; AUD-002 U2-006, U2-007; 0 hits on AUDIT-SEC-NO-RAW-PROJECT-SECRET-ENV)."
  - "AC-2: GIVEN a synchronous Django tool callable (including one touching Django ORM) invoked through ToolDispatcher.invoke_async, ToolDispatcher.invoke_sync, or MCP handle_message_async WHEN executed THEN synchronous handlers run via thread-sensitive sync_to_async without raising SynchronousOnlyOperation and without blocking the ASGI event loop (AUD-002 U2-030)."
  - "AC-3: GIVEN a tool returning a missing ok key, ok='false' string, or a JSON-RPC 2.0 request with a non-scalar/boolean id WHEN dispatched via cu_tools or MCP THEN both transports agree on one strict typed outcome boolean and MCP rejects invalid JSON-RPC request ids with Invalid Request and null id (AUD-002 U2-075, U2-092; 0 hits on AUDIT-DJANGO-NO-UNTYPED-ENVELOPE-OK-BOOL)."
  - "AC-4: GIVEN ASGI/WSGI lifespan startup, shutdown, oversized HTTP/stdio/CLI request payloads, or callback errors WHEN processed THEN close_contextunity_runtimes()==False emits lifespan.shutdown.failed and surfaces WSGI teardown failure, lifespan events forward cleanly to the wrapped ASGI app, sync startup/client callbacks offload off the event loop with PreparedProject cached, callback errors map cleanly to JSON-RPC -32603, and oversized HTTP/stdio/CLI payloads fail closed (AUD-002 U2-043, U2-049; 0 hits on AUDIT-DJANGO-NO-DISCARDED-RUNTIME-SHUTDOWN)."
required_skills:
  - acdd
  - contract-planning
  - test-suite-rules
  - code-quality
---

# P-310: Django MCP Security, Async Tool Dispatch, and ASGI/WSGI Lifespan Hardening

## Outcome and Purpose

Close all seven Django `AUD-002` findings (`U2-006`, `U2-007`, `U2-030`, `U2-043`, `U2-049`,
`U2-075`, `U2-092`) plus `AUD-001` `DEF-019` (`packages/django/README.md` and
`packages/django/tests/test_tools_mcp_server.py`) in one strictly Django-owned, Wave-0-parallel
hardening milestone with zero overlap against `P-309`.

## Quantified Baseline and Target

- Live audit lint hits in `packages/django`: `AUDIT-SEC-NO-RAW-PROJECT-SECRET-ENV` (`1` -> `0`),
  `AUDIT-DJANGO-NO-UNTYPED-ENVELOPE-OK-BOOL` (`1` -> `0`), `AUDIT-DJANGO-NO-DISCARDED-RUNTIME-SHUTDOWN` (`2` -> `0`).
- Open findings closed: **7 `AUD-002` active findings** (`4 high`, `2 medium`, `1 low`) + **`AUD-001` `DEF-019`**.
- Parametrized security, dispatcher, and lifespan contract suites in `packages/django/tests/`
  kill mutations on every auth, Content-Type, origin, byte-cap, shutdown, and outcome guard.

## Governing Decisions

| Decision | Constraint for this specification |
| --- | --- |
| Owns `DEF-019` atomically | Removing raw `CU_PROJECT_SECRET` bearer breaks existing assertions in `test_tools_mcp_server.py` and invalidates `packages/django/README.md`; moving `DEF-019` from `P-309` to `P-310` keeps both specs Wave-0 parallel-safe with zero broken tests. |
| Dedicated MCP credential (ADR-0017) | Remove direct `CU_PROJECT_SECRET` reads from `django/tools/auth.py` and `cu_tools.py`; require an explicit dedicated MCP token/verifier, enforce `Content-Type: application/json`, and fail closed on non-loopback binds without auth. |
| Single typed outcome contract | Replace `envelope.get("ok") is False` vs `bool(envelope.get("ok"))` divergence with one validated typed outcome model shared by `ToolDispatcher`, `cu_tools`, and `mcp_server`. |

---

## Tasks in this specification

### task: django-mcp-auth-and-jsonrpc-hardening

```yaml
task_ref: django-mcp-auth-and-jsonrpc-hardening
target: "Harden Django MCP HTTP authentication (Content-Type: application/json, CSRF/Origin/Host confinement, non-loopback fail-closed, raw CU_PROJECT_SECRET removal), enforce strict JSON-RPC 2.0 request-id validation, and close DEF-019 in README.md and test_tools_mcp_server.py (AUD-001 DEF-019; AUD-002 U2-006, U2-007, U2-092)"
contract_revision: 1
max_net_loc: 420
depends_on: []
tags: [default]
scope:
  - packages/django/README.md
  - packages/django/src/contextunity/django/tools/auth.py
  - packages/django/src/contextunity/django/tools/mcp_server.py
  - packages/django/src/contextunity/django/management/commands/cu_tools.py
  - packages/django/tests/test_tools_mcp_server.py
  - packages/django/tests/test_mcp_security_and_contracts.py
status: planned
invariants:
  - "INV-DJANGO-MCP-EXPLICIT-AUTH"
  - "INV-DJANGO-HONEST-LIFESPAN-AND-OUTCOMES"
acceptance_criteria:
  - "GIVEN cookie-only auth, non-JSON Content-Type, invalid Origin/Host, raw CU_PROJECT_SECRET bearer, unauthenticated non-loopback host, or object/array/boolean JSON-RPC id WHEN dispatched to MCP HTTP endpoints THEN each case is rejected fail-closed with deterministic status/error codes, README.md and test_tools_mcp_server.py match the new auth contract with zero type: ignore suppressions, and AUDIT-SEC-NO-RAW-PROJECT-SECRET-ENV drops to 0 hits."
```

### task: django-async-dispatcher-and-outcome-contract

```yaml
task_ref: django-async-dispatcher-and-outcome-contract
target: "Dispatch synchronous Django tools through thread-sensitive sync_to_async in ToolDispatcher and enforce one strict typed outcome boolean shared across ToolDispatcher, cu_tools CLI, and MCP server (AUD-002 U2-030, U2-075)"
contract_revision: 1
max_net_loc: 320
depends_on:
  - django-mcp-auth-and-jsonrpc-hardening
tags: [default]
scope:
  - packages/django/src/contextunity/django/tools/dispatcher.py
  - packages/django/src/contextunity/django/management/commands/cu_tools.py
  - packages/django/src/contextunity/django/tools/mcp_server.py
  - packages/django/tests/test_dispatcher_async_and_lifespan.py
status: planned
invariants:
  - "INV-DJANGO-ASYNC-SAFE-DISPATCH"
  - "INV-DJANGO-HONEST-LIFESPAN-AND-OUTCOMES"
acceptance_criteria:
  - "GIVEN synchronous and asynchronous tools (including sync Django ORM access) and malformed/ambiguous ok payloads WHEN invoked via invoke_async, invoke_sync, cu_tools, and MCP THEN sync tools execute safely off the event loop and both transports agree on ok/error status with 0 hits on AUDIT-DJANGO-NO-UNTYPED-ENVELOPE-OK-BOOL."
```

### task: django-asgi-wsgi-lifespan-and-bounded-reads

```yaml
task_ref: django-asgi-wsgi-lifespan-and-bounded-reads
target: "Offload synchronous ASGI lifespan callbacks, forward lifespan events to wrapped ASGI apps, cache PreparedProject, enforce bounded HTTP/stdio/CLI request reads, map callback errors to JSON-RPC -32603, and propagate False from close_contextunity_runtimes() to ASGI lifespan.shutdown.failed and WSGI teardown (AUD-002 U2-043, U2-049)"
contract_revision: 1
max_net_loc: 360
depends_on:
  - django-async-dispatcher-and-outcome-contract
tags: [default]
scope:
  - packages/django/src/contextunity/django/asgi.py
  - packages/django/src/contextunity/django/wsgi.py
  - packages/django/src/contextunity/django/client.py
  - packages/django/src/contextunity/django/tools/cli.py
  - packages/django/src/contextunity/django/tools/mcp_server.py
  - packages/django/tests/test_lifecycle.py
  - packages/django/tests/test_dispatcher_async_and_lifespan.py
status: planned
invariants:
  - "INV-DJANGO-ASYNC-SAFE-DISPATCH"
  - "INV-DJANGO-HONEST-LIFESPAN-AND-OUTCOMES"
acceptance_criteria:
  - "GIVEN an ASGI/WSGI lifespan shutdown where close_contextunity_runtimes() returns False, a wrapped ASGI app handling lifespan, oversized HTTP/stdio/CLI payloads, or callback failures WHEN processed THEN ASGI emits lifespan.shutdown.failed, WSGI surfaces failure (updating test_lifecycle.py), lifespan forwards to wrapped apps, sync callbacks offload with PreparedProject cached, callback errors map to -32603, oversized payloads fail closed, and AUDIT-DJANGO-NO-DISCARDED-RUNTIME-SHUTDOWN drops to 0 hits."
```
