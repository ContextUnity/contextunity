# ContextUnity Tenant Policy

This document defines the strict tenant isolation policies enforced within the ContextUnity ecosystem. It serves as the baseline for Row-Level Security (RLS) implementation in Phase 1 and defines the operational boundaries for both system and project tenants.

## 1. Core Principles

1. **Token as Single Point of Truth (SPOT)**: Every gRPC request and database interaction must be accompanied by a cryptographically signed `ContextToken` containing the `tenant_id`.
2. **Default Deny**: Cross-tenant data access is strictly prohibited at the database level using Postgres RLS. There is no `admin` override that bypasses RLS in standard application queries.
3. **Data Residency**: Tenant data cannot leak into system metrics, global search indexes, or shared training loops without explicit cryptographic consent.

## 2. System Tenants

The platform reserves specific human-readable `tenant_id` strings for internal subsystems. These system tenants have hardcoded, immutable isolation rules.

### `_system`
- **Purpose**: Internal platform records, global telemetry, configuration, and infrastructure state.
- **Invariants**: 
  - Project tenants cannot read from `_system` directly.
  - Platform APIs may expose filtered, aggregated views of `_system` metrics to authorized users.
  - `_system` never contains user PII or project-specific payload data.

### `_doc`
- **Purpose**: Storage of canonical ContextUnity documentation as BrainCells in ContextBrain.
- **Invariants**:
  - `_doc` is globally readable by project tenants **only** for approved documentation retrieval (e.g., RAG for developers).
  - No blanket `USING true` RLS policy is allowed. Access must be managed via explicit visibility metadata.
  - Read-only for all agents except the designated Documentation Builder role.

### `_test`
- **Purpose**: Test fixtures, golden cases, and ACDD validation traces.
- **Invariants**:
  - Strictly isolated for test execution runs.
  - **Zero Training Exception**: Data within `_test` is explicitly excluded from all learning, distillation, and model training (Consolidation Cycles).
  - Cross-tenant queries between `_test` and project tenants are physically impossible by design to prevent test pollution in production logic.

### `_audit`
- **Purpose**: Derived audit artifacts — signed findings, audit run manifests, compliance indexes, anomaly summaries, auditor checkpoints, and redacted tenant-facing reports.
- **Invariants**:
  - `_audit` stores **derived audit artifacts only**. Raw tenant evidence remains under the original tenant in Event Journal / DLQ-0.
  - Every `_audit` artifact must carry: `subject_tenant_id`, evidence IDs/hashes, redaction status, and explicit visibility metadata.
  - Append-only. Readable only by the `shield` service (`WorkerAuditor`) and compliance administrators.
  - No blanket visibility or `USING true` RLS policies.

### `_workshop`
- **Purpose**: Transitional docs/tooling tenant. Used for ForgeLibrarian indexing during the View/Workshop → ContextForge migration. Also stores Visual Builder (IDE) state and workspace authoring metadata.
- **Invariants**: Isolated from production traffic. Will be consolidated under ContextForge once the merger is complete.

## 3. Project Tenants

Project tenants represent individual organizations or decoupled applications (e.g., `contextmed`, `pinkpony`).

- **Isolation**: Strictly compartmentalized. Project A can **never** query data belonging to Project B.
- **Cross-Tenant Sharing**: Permitted only via explicit Platform API boundaries (e.g., a shared `Provider` mode connected via ContextRouter), never via direct database reads.

## 4. Implementation Guidelines (Phase 1 Foundation)

### Expected RLS (Row-Level Security) Behavior
In Phase 1, Postgres RLS will be implemented on all operational tables.
- **Rule**: `tenant_id = current_setting('contextunity.current_tenant')`
- Every database transaction must set the local variable `contextunity.current_tenant` prior to execution.
- If the variable is not set, the query must fail or return zero rows.

### Application-Level Isolation
- **ContextRouter**: LangGraph states and agent memories are strictly partitioned by `tenant_id`. The router must validate the `ContextToken` before dispatching any workflow.
- **ContextBrain**: Vector storage and Knowledge Graph entities are physically or logically partitioned by tenant. Retrieval engines must append `tenant_id` to every underlying query filter.
