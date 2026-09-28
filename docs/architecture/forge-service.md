---
title: ContextForge architecture
doc_type: architecture
---

# ContextForge architecture

ContextForge owns the operator dashboard and operational CLI. Its source is under
`services/forge/src/contextunity/forge/`.

| Surface | Entrypoint | Owner |
|---|---|---|
| Dashboard | `python -m contextunity.forge` | `app.py` and `dashboard/` |
| Operational CLI | `contextunity-forge status|traces|memory` | `cli/` |

## Boundaries and failures

The dashboard and operator CLI use Forge configuration and shared Core
security contracts. Forge accesses Brain through its authenticated gRPC client
and does not open Brain SQLite.

## Verification

Use [TESTS.md](../../TESTS.md) for the Forge owner suite and process tests.
Use [operator authentication](../reference/operator-auth.md) for dashboard
and CLI credentials.
