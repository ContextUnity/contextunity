# Docs-as-Memory Canonical Policy

This document defines the constraints and lifecycle rules for treating ContextUnity documentation as standardized memory within the platform. Documentation is not simply static text; it is stored as graph nodes (`BrainCells`) under the specific `_doc` system tenant.

## 1. Core Principle

**Docs are Memory**. All generated references, runbooks, architectural decision records (ADRs), phase notes, and operational blueprints must be treated as standard `BrainCell` records. This ensures that the documentation is queryable, versioned, and retrievable via the exact same RAG pipelines used by product tenants.

## 2. The `_doc` Tenant Visibility Rules

The `_doc` tenant is the authoritative owner of platform documentation. However, existing in the `_doc` tenant does **not** grant automatic public access.

- **No Blanket Read**: There is absolutely no `USING true` Row-Level Security (RLS) bypass for the `_doc` tenant.
- **Metadata-Driven Access**: Visibility is strictly controlled by documentation metadata. A project tenant requesting documentation must have a `ContextToken` that explicitly permits reading from the requested visibility tier.
- **Read-Only Constraint**: Project tenants and their agents may only *read* from `_doc`. Only authorized pipeline processes (e.g., the CI documentation builder) can write to `_doc`.

## 3. Documentation Metadata Fields

Every documentation `BrainCell` must contain the following specific metadata payload:

- `cell_type` / `source_type`: Must be set to `"documentation"` for all docs-as-memory records.
- `doc_type`: The category of the document. Canonical values: `api`, `config_ref`, `architecture`, `runbook`, `adr`, `phase_plan`, `tutorial`, `changelog`.
- `visibility`: Access tier controlling RLS visibility (e.g., `public`, `internal_platform`, `restricted`).
- `lifecycle_state`: Current operational state of the document (see Section 4).
- `version_bound`: Target software version or phase (e.g., `phase-1.0`, `v0.5.0`) to prevent RAG engines from fetching outdated context.

## 4. Lifecycle States

Documentation must traverse a strict state machine to ensure agents and users do not ingest stale or experimental context:

1. **Draft**: Work in progress. Invisible to standard RAG queries. Used during active development.
2. **Review**: Under editorial or PR review. Visible only to reviewers with explicit access.
3. **Published**: The current, canonical truth for the running platform. Visible according to `visibility` metadata.
4. **Deprecated**: Still readable for legacy support, but triggers a warning during agent retrieval indicating that the pattern is no longer recommended.
5. **Archived**: Soft-deleted. Removed from the primary vector search space, accessible only via explicit ID lookups for historical audits.

## 5. Ingestion Constraints

To maintain index integrity and ensure proper metadata enrichment, the following ingestion constraints apply:

- **Approved APIs Only**: Future documentation ingestion (e.g., CLI tools parsing markdown) **must** use the approved `ContextBrain` gRPC APIs (`StoreBrainCells`).
- **No Direct SQL**: Scripts or agents must never perform raw `INSERT` or `COPY` operations directly into the Postgres tables to bypass the memory pipeline.
- **Provenance Verification**: Ingestion clients must provide provenance data (e.g., source file path, commit hash) alongside the `BrainCell` payload to ensure auditability.

## 6. Code Comment Extraction Standard

Starting from Phase 3, code comments tagged with `[DOC:type]` are automatically extracted into documentation BrainCells. The required format is:

```python
# [DOC:api] POST /api/v1/tenants — Create a new tenant
# [DOC:config] brain.yml blackboard_ttl_seconds — TTL for Blackboard records
# [DOC:architecture] PassByRef — ContextUnit carries memory_ref UUID instead of full payload
# [DOC:runbook] Blackboard TTL Exceeded — Verify pg_cron prune job
# [DOC:adr] ADR-001: RLS over schema-per-tenant — Tenant isolation decision
```

Non-conforming comments are warnings and are excluded from ingestion until fixed.
