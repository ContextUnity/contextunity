---
title: "ADR-0020: Embedded SDK Runtime, Single-Worker Election, and Host Framework Contract Boundaries"
doc_type: adr
status: accepted
date: 2026-10-13
---

# ADR-0020: Embedded SDK Runtime, Single-Worker Election, and Host Framework Contract Boundaries

## Context

ContextUnity serves heterogeneous client hosts: multi-worker web servers (Django via Gunicorn/Uvicorn),
background workers (Huey, Temporal), CLI commands, and standalone scripts.
Previous host integration suffered from two major architectural tensions:

1. **Procedural Bootstrap & Connection Churn**: Hosts relied on procedural startup scripts
   (`bootstrap_django()`), creating fresh gRPC channels and event loops per HTTP request or assistant turn.
   This caused connection exhaustion under load and high latency.

2. **Framework Coupling in Core**: Placing web-framework-specific code directly inside the foundational
   `packages/core` library creates unnecessary dependencies, type-checking conflicts, and pollutes a kernel
   that must remain usable in framework-less environments (CLI, autonomous services, micro-workers).

3. **Multi-Worker Race Conditions**: When multiple web workers boot simultaneously, each attempted to publish
   the manifest, sync secrets, and establish bidirectional `ToolExecutorStream` channels, leading to duplicate
   registrations and stream conflicts.

---

## Decision

### 1. Framework-Agnostic Core SDK Runtime (`packages/core`)

`packages/core` owns the embedded project runtime and maintains **zero dependencies on Django or any web framework**:

- **Single Process-Local Runtime**: Exactly one `ContextUnityClient` runtime per manifest identity per process.
- **Dedicated Event-Loop Thread**: A long-lived SDK event loop manages reusable gRPC channels for unary
  (`execute_agent`) and streaming (`stream_agent`) operations.
- **InProcessTransport & Channel Reuse**: Repeated agent executions borrow the existing long-lived channel;
  closing a turn never terminates the transport channel.
- **Abstract Request Context Protocol**: Core SDK defines a generic `RequestContextProtocol` for extracting
  caller identity, tenant context, and auth tokens without referencing Django's `HttpRequest`.

---

### 2. Single-Worker OS-Lock Election

In multi-process environments (Gunicorn, Uvicorn, Celery/Huey forks):

- **Election Lock**: The SDK establishes a deployment-scoped OS file lock in `.contextunity/runtime`
  (or explicit `CU_SDK_RUNTIME_DIR`).
- **Owner Responsibilities**: Exactly ONE worker process wins election and becomes the **Executor Owner**:
  - Registers and publishes the compiled manifest, secrets, and schedules.
  - Establishes and maintains the persistent BiDi `ToolExecutorStream` for platform-initiated tool callbacks.
- **Non-Owner Workers**: Non-owners run in **Client-Only Mode**:
  - Prepare local signing credentials and HMAC auth.
  - Execute outward agent calls via reusable gRPC channels.
  - Do not publish manifests, write schedules, or open duplicate executor streams.
- **Failover**: If the owner process dies, eligible non-owners contest the file lock, electing exactly one
  successor to resume executor stream duties without disrupting client traffic.

---

### 3. Decoupled Host Framework Integration (`contextunity.django`)

Django integration is explicitly separated from the platform core kernel:

- **Separate Integration Boundary**: `contextunity.django` is an optional host integration package
  (isolated workspace member or optional package surface), NOT an internal dependency of `contextunity-core`.
- **Public Entrypoint**:
  ```python
  from contextunity.django import contextunity_client

  client = contextunity_client(request=request)
  result = await client.execute_agent(graph_name="commerce_universal", payload=payload)
  ```
- **Lifecycle Integration**:
  - **ASGI Lifespan**: Integrates with standard ASGI lifespan handlers (`contextunity.django.asgi`)
    without overriding the host application's ASGI factory, and forwards lifespan events to a wrapped
    application that supports them.
  - **WSGI Post-Fork**: Hooks into Gunicorn `post_worker_init` and `worker_exit` without opening threads
    in the master pre-fork process.
  - **Django AppConfig**: `ContextUnityDjangoConfig` in `apps.py` starts the background runtime in
    `runserver` (with reloader check) and background runners (`run_huey`), while skipping administrative
    commands (`migrate`, `collectstatic`, `check`, `test`).
- **Request Adaptation**: Adapts incoming `HttpRequest` credentials to bind call-specific authentication
  to the borrower client without cross-request state leakage or channel re-instantiation.
- **Deprecation**: The procedural `bootstrap_django()` helper is deprecated in favor of `contextunity_client()`.

> [!IMPORTANT]
> - INV-DJANGO-ASYNC-SAFE-DISPATCH: Async dispatch in [`ToolDispatcher`](../../packages/django/src/contextunity/django/tools/dispatcher.py) runs synchronous tools through thread-sensitive `sync_to_async`, and lifespan hooks run blocking runtime work off the event loop.
> - INV-DJANGO-HONEST-LIFESPAN-AND-OUTCOMES: [`close_project_runtimes`](../../packages/django/src/contextunity/django/client.py) raises on an unfinished runtime close, which ASGI reports as `lifespan.shutdown.failed` and WSGI raises from `worker_exit`; `cu_tools` and MCP derive tool status from the strict boolean `ok` of one [`ToolOutcome`](../../packages/django/src/contextunity/django/tools/dispatcher.py).

---

## Consequences

### Positive
- `packages/core` remains a pure, lean kernel with zero Django dependencies.
- Eliminates connection exhaustion and per-request latency via persistent gRPC channel reuse.
- Solves multi-worker registration collisions and duplicate BiDi executor streams via OS file-lock election.
- Clean separation between core SDK contracts and host web framework glue.

### Neutral / Negative
- Django host projects must install `contextunity-django` (or declare `INSTALLED_APPS += ["contextunity.django"]`).
- Multi-process hosts require a writable local directory for `.contextunity/runtime`.
