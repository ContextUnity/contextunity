---
title: "Tenant policy test examples"
doc_type: contract
---

# Tenant policy test examples

These examples complement `../policy/tenant_policy.md`. Executable assertions
belong in core and service test suites.

## Authorization examples

| Case | Expected result |
|---|---|
| project tenant `tenant-a` reads its own record | allowed with valid token/scope |
| `tenant-a` reads `tenant-b` data | rejected or empty according to the RPC contract |
| project path receives `_doc`, `_test`, or `_system` | rejected unless that path explicitly opts into the reserved class |
| unknown `_audit` or `_workshop` identifier | rejected by current tenant validation |
| `_doc` read with `docs:read` | allowed for documentation record kinds |
| `_doc` read without documentation scope | rejected |
| `_doc` write with only `docs:read` | rejected |
| `_system` write with an unlisted record/source kind | rejected |
| `_test` enters production learning | excluded by the learning gate |

## Reserved metadata and authorization

Metadata `visibility` and `lifecycle` are stored with records. Cross-project
documentation access is enforced by the reserved tenant, documentation scopes,
and record kinds. Tests should exercise those controls.

## Isolation verification

Isolation is layered: token verification, shared tenant validation, service
filters, and Postgres RLS where configured. Avoid claims that isolation is
“physically impossible” in every runtime, because local SQLite parity uses
logical enforcement in a shared file.
