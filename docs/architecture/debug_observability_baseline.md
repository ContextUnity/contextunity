# Debug Observability Baseline

All future implementation phases must preserve this debug observability baseline to ensure system-wide traceability.

## Core Concepts

1. **UniversalDebugBus:** 
   - The centralized pub/sub system for routing structured traces, logs, and diagnostic events across the ecosystem.
2. **DLQ-0 (Dead Letter Queue Zero):**
   - The final resting place for completely un-routable, un-parsable, or critically failed events. Must never drop messages.
3. **Typed Error Metadata:**
   - All errors must inherit from `ContextUnityError` and attach strict, typed metadata (e.g., `tenant_id`, `request_id`, `resource_id`).
4. **Event Journal:**
   - Append-only log of critical state transitions (e.g., Token issuance, workflow completion).
5. **No-Change States:**
   - Systems must gracefully log when an operation is idempotent and skipped.
6. **Recovery States:**
   - Logs must emit distinct events when falling back to a secondary path or recovering from a transient failure.
7. **Fault Attribution:**
   - Every exception must clearly attribute fault to either the *Client* (e.g., 400 Bad Request) or the *Platform* (e.g., 500 Internal Error), avoiding ambiguous failure states.
