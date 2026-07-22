# Security implementation (ContextUnity)

**Leading word:** fail-closed.

Use for authz interceptors, token scopes, Shield policies, path/file catalogs,
and multi-tenant seams. Authority: `docs/architecture/security-model.md`.

## DoD for security seams

Per `planner/roadmap/TASK_DEFINITION_OF_DONE.md`, features that open files,
accept paths, or emit events are not done until fail-closed security is on the
**runtime path**.

Minimum for path/file/config catalogs:

- operator allowlist of roots; reject traversal / out-of-root
- size/budget caps before full read
- tenant/token fail-closed when multi-tenant
- logs/events: no free-form secrets/PII without redaction

## Steps

1. **Token & capability** — requests bound to verified `ContextToken`; scope
   checks at the service boundary; use `contextunity.core.token_utils` (no
   hand-rolled HMAC). Metadata normalization accepts any iterable of
   `(key, value)` pairs (`list` / `tuple` / `grpc.aio.Metadata`).
2. **Logging** — credentials via `safe_log_value` or full redaction.
3. **Shield** — preserve secret namespace contracts (API-key vs prompt read
   scopes; no ad-hoc per-prompt scopes).
4. **Contours inventory** — path/file, event/log, tenant/auth/token,
   payload/PII/secrets, external effects/egress named with tests or N/A rationale.

## Verify

```bash
uv run pytest packages/core/tests/test_security.py -q
uv run pytest services/shield/tests/ -q
uv run pytest tests/test_architecture_conformance.py -q
```

## Done

Runtime enforcement present; negative tests exist; no credential leakage in new logs.
