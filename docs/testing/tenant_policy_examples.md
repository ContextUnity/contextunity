# Tenant Policy — Verifiable Edge Cases

These examples define strict, testable boundaries for `_system`, `_doc`, `_test`, and project tenants.
Each scenario maps directly to the policies defined in `docs/tenant_policy.md` and serves as a Phase 1 RLS test derivation source.

## 1. Cross-Tenant Denial

| Scenario | Expected Result |
|---|---|
| A graph running under `contextmed` queries `cells` without `WHERE tenant_id = 'contextmed'` | RLS denies all rows; query returns empty set |
| Project A (`pinkpony`) attempts to read a BrainCell owned by Project B (`contextmed`) | Zero rows returned; no error leaks metadata about the target record |
| An agent running under `contextmed` issues `SELECT * FROM cells WHERE tenant_id = '_system'` | Zero rows returned |

## 2. System Tenant (`_system`)

| Scenario | Expected Result |
|---|---|
| Reading global configuration and emitting UniversalDebugBus metrics | Allowed |
| Reading or writing `project_*` data from `_system` | Forbidden — RLS denies cross-tenant access |
| Platform API exposing filtered, aggregated `_system` metrics to authorized users | Allowed through explicit platform API boundaries only |

## 3. Doc Tenant (`_doc`)

| Scenario | Expected Result |
|---|---|
| A project tenant queries `_doc` cells without explicit doc-read `ContextToken` permission | Zero rows returned |
| A project tenant queries `_doc` cells **with** valid `ContextToken` carrying doc-read permission and matching `visibility` tier | Rows returned for the matching visibility tier only |
| An agent attempts to `INSERT` into `_doc` without the Documentation Builder role | RLS or application-level check rejects the write |
| Applying a blanket `USING true` RLS policy to `_doc` | Forbidden — must use metadata-driven access |

## 4. Test Tenant (`_test`)

| Scenario | Expected Result |
|---|---|
| A project tenant queries `_test` golden fixtures directly | Zero rows returned; `_test` is invisible to project RLS policies |
| Consolidation Cycle consolidation sweep includes `_test` tenant records | `_test` records are filtered out; never appear in BrainEngram compilation input |
| LoRA distillation pipeline queries BrainSynapse Q-values from `_test` | Zero rows returned; `_test` is excluded from training data |
| Cross-tenant queries between `_test` and project tenants | Physically impossible by design |

## 5. Audit Tenant (`_audit`)

| Scenario | Expected Result |
|---|---|
| An agent attempts to `INSERT` directly into `_audit` tenant | Application-level check rejects; only `WorkerAuditor` pipeline may write |
| `_audit` artifact missing `subject_tenant_id` or evidence hash | Ingestion rejected by the pipeline validation |
| An `_audit` record references raw tenant evidence | Forbidden — `_audit` stores derived artifacts only; raw evidence remains under the original tenant |

## 6. Token and Session Variable Enforcement

| Scenario | Expected Result |
|---|---|
| A database transaction executes without `SET LOCAL contextunity.current_tenant = '...'` | Query fails or returns zero rows for all tenant-scoped tables |
| A `ContextToken` with `tenant_id = 'contextmed'` is used, but the DB session variable is set to `pinkpony` | Token validation fails before the query reaches the database |
| A `ContextToken` has expired (`TTL` exceeded) | gRPC interceptor rejects the request before any DB access |

## 7. Project Tenant (`project_*`)

| Scenario | Expected Result |
|---|---|
| `project_pinkpony` reads its own vectors, creates its own extensions | Allowed |
| `project_pinkpony` discovers or queries vectors belonging to `project_nszu` | Forbidden — zero rows returned |
| Cross-tenant sharing between two project tenants via direct DB reads | Forbidden; only via explicit Platform API boundaries (e.g., Provider mode via ContextRouter) |
