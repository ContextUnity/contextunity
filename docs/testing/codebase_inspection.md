# Codebase Inspection Checklist

**Context:** Phase 0 Preflight (CU-235)

## Instructions
Execute this checklist to verify physical codebase layout before commencing Phase 1 architectural changes. Check off items as they are audited.

## The Checklist

### 1. Service Paths
- [ ] Locate `Router` service and entrypoints.
- [ ] Locate `Brain` service and entrypoints.
- [ ] Locate `Worker` service and entrypoints.
- [ ] Locate `Shield` service and entrypoints.
- [ ] Locate `View` (Forge/Workshop) service and entrypoints.
- [ ] Check for presence of legacy `Zero` service.

### 2. Database & State
- [ ] Identify location of `Brain` Alembic migrations.
- [ ] Identify location of `View` Django migrations.
- [ ] Locate main database model definitions for each service.

### 3. Contracts & Interfaces
- [ ] Locate `.proto` definitions for gRPC boundaries.
- [ ] Confirm synchronization mechanism for protos (e.g., `build_protos.py`).

### 4. Tests & CI
- [ ] Locate unit and integration test anchors for each core service.
- [ ] Locate CI pipeline definitions (e.g., GitHub Actions or equivalent).

### 5. Manifest & Compiler
- [ ] Locate the `Cortex` manifest compiler implementation within the Router.
- [ ] Identify manifest validation rules and dependencies.

### 6. CLI & Local Bootstrap
- [ ] Locate local environment deployment definitions (e.g., `docker-compose.yml`, CLI entrypoints).

### 7. Security Boundaries
- [ ] Locate `Shield` interception and `ContextToken` verification boundaries.
- [ ] Note any security shortcuts (e.g., test modes, bypassed checks).
