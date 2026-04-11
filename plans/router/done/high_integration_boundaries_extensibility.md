# Integration-ready Architecture: Clean Boundaries + Extensibility (Enterprise/Pro)

## Problem Statement

Enterprise adoption depends on predictable integration:
- the **brain** stays platform-agnostic (no HTTP/Telegram/Web assumptions),
- transports remain thin and replaceable,
- extensibility is explicit (plugins), not “random imports”.

## Target Architecture

### A. Boundary rules

- `contextunity.router` must not import from `apps/*`.
- Transport (API/Telegram/etc.) is responsible for:
  - authentication/session management
  - persistence of transport-specific concerns
  - mapping external events to internal envelopes
- Brain is responsible for:
  - orchestration (graph)
  - retrieval/formatting
  - tool policies / authorization checks
  - emitting events (protocol mapping happens in a module, not transport)

### B. Contracts

- Message-in: `BisquitEnvelope` (provenance + security context + payload)
- State: immutable partial updates (LangGraph node contract)
- UI events: AG-UI shaped events (typed, stable)
- Plugin contract:
  - signed in production
  - capability allowlisting (no ambient permissions)

### C. Extensibility (plugins)

- Plugins package:
  - graphs, agents, tools, connectors, providers
  - schema-driven capabilities and events
  - versioned compatibility

## Implementation Steps

### Phase 1 — Document and enforce boundary invariants

- Add architecture checks:
  - forbid `contextunity.router` → `apps/*` imports
  - ensure wrapper returns `dict[str, Any]` state updates (guardrail tests)

### Phase 2 — Standardize adapter points

- Define adapter interfaces for:
  - secrets access (Secret Manager)
  - signing backend (KMS/HSM)
  - observability export (Langfuse/OTEL)
- Ensure these are injected/configured, not imported from transport.

### Phase 3 — Plugin system (enterprise-ready)

- Implement YAML schema + validation, registry, mapping, and sandboxing.
- Enforce signed plugins and capability boundaries in production.

## Security Considerations

- Plugin execution increases attack surface:
  - require signature verification
  - sandbox
  - redact logs
  - attribute every action (plugin id/version + trace id)

## Testing Strategy

- Unit tests:
  - boundary rule checks
  - contract checks for wrappers (no coroutine returns)
- Integration tests:
  - load a minimal plugin, route an event, execute safely

## Success Criteria

- Transports can be swapped without changing brain logic
- Plugins provide extensibility without breaking security invariants
- Contracts are typed and stable (frontend/API parity)

## Related Plans

- `/home/oleksii/Projects/contextrouter-plan/pro/high-plugin-architecture.md`
- `/home/oleksii/Projects/contextrouter-plan/security/high-enterprise-security-controls.md`
- `contextrouter-plans/pro/high-observability-provenance-tracing.md`
