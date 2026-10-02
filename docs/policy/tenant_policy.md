---
title: "Tenant policy"
doc_type: contract
---

# Tenant policy

The runtime authority for tenant classification is
`packages/core/src/contextunity/core/tenant_policy.py`. Authentication and data
stores add service-specific checks, but they may not redefine tenant classes.

> [!IMPORTANT]
> Invariant: Verified token authority bounds every tenant access. A requested
> tenant cannot widen that authority, and reserved tenants require their
> owner-defined scope and record-kind checks.

## Current tenant classes

| Tenant | Class | Current purpose |
|---|---|---|
| `_doc` | documentation | Documentation cells and sources. Brain requires the `_doc` tenant plus `docs:read` or `docs:write` for documentation access. |
| `_test` | test | Fixtures and validation data. It is excluded from production learning. |
| `_system` | system | Narrow platform-owned records. Allowed record, cell, and source kinds are explicitly whitelisted in core. |
| any non-empty ID not starting with `_` | project | Normal tenant-owned data. No `project_` prefix is required. |

These are the only reserved identifiers currently accepted. Unknown underscore
identifiers, including `_audit` and `_workshop`, fail validation. If a future
contract introduces another reserved tenant, code, protobuf/API contracts,
authorization, storage policy, migrations, and tests must land before docs list
it as usable.

## Boundary rules

- `validate_tenant_id` rejects every reserved tenant when `allow_reserved` is false.
- A path accepting reserved tenants must opt in and still apply the policy for
  that tenant class.
- Project paths reject IDs beginning with `_`; they do not silently normalize
  them into project tenants.
- `_doc` writes accept documentation cell/source kinds only. A generic project
  token is not documentation authorization.
- `_system` accepts only the record/source/cell-kind allowlists defined in core.
- Worker production jobs reject reserved tenants. Documentation ingestion is a
  distinct path and does not make `_doc` a general Worker tenant.

Postgres stores enforce tenant isolation with transaction-scoped tenant context
and RLS where configured. SQLite local mode enforces the same logical tenant
filters in the store and service boundaries; it is not evidence of physical
database separation.

## Documentation visibility

Documentation metadata currently records `visibility` and `lifecycle`, but
those fields are not an authorization tier. Current access is enforced by
tenant and documentation scopes. Do not claim public/internal/restricted
filtering until a production caller and fail-path tests enforce it.

## Required tests for tenant-sensitive changes

- allowed tenant succeeds;
- a different project tenant is rejected or returns no data;
- missing tenant context fails closed;
- unknown underscore identifiers fail validation;
- reserved tenants are rejected on ordinary project paths;
- `_doc` read and write scopes are tested separately;
- `_test` remains excluded from production learning paths.

See `packages/core/tests/test_tenant_boundaries.py` and service-level security tests
for executable evidence.
