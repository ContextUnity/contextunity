# Router service

Read the Router [service instructions](../../../../AGENTS.md) and
[project registration](../../../../../../docs/architecture/project-tenant-registration.md).
`service/` is the gRPC ingress, registration, and runtime projection boundary.

- Adapt verified gRPC requests to Router execution; retain `ContextUnit` and
  Core boundary types.
- Resolve `project_id` separately from `allowed_tenants`, then attenuate scope
  at graph and tool execution.
- Persist registrations in Redis and restore in-memory graph/tool state from
  its hash-bound bundle.
- Import concrete service modules; keep `service/__init__.py` export-free.
- Add focused handler, registration, Redis-restore, interceptor, and stream
  tests under `services/router/tests`.
