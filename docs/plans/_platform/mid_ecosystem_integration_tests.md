# Ecosystem Integration and E2E Testing

> **Status**: PLANNED (Extracted from Core Backlog)
> **Updated**: 2026-04-02
> **Scope**: Root Monorepo, ContextRouter, ContextBrain, ContextWorker

---

## 1. The ContextUnit Paradigm Test Debt

With the massive structural refactoring into the unified `ContextUnit` protocol and capability-based tokens (`ContextToken`), unit tests alone are insufficient. While individual components correctly implement token validation and protobuf serialization, we lack comprehensive end-to-end verification that the system survives across inter-process gRPC boundaries and dynamic manifest federation.

## 2. Testing Matrices

### 2.1 Router ↔ Brain Integration
**Objective**: Guarantee that Router agents read, write, and trace effectively while preserving identity isolation.
**Test Cases**:
1. `test_rag_pipeline_brain_sync`: Trigger a Router Dispatcher event that executes a Vector Search against the Brain node over an active channel. Validate that the token's permissions are accepted by `BrainPermissionInterceptor` and the RAG response builds correctly.
2. `test_episodic_memory_write`: Test that the Dispatcher successfully extracts facts from a conversation and commits them to the `AddEpisode` Brain RPC, ensuring the `user_namespace` identity propagates.

### 2.2 Worker ↔ Brain Integration
**Objective**: Ensure thin Temporal clients can write artifacts to Brain securely.
**Test Cases**:
1. `test_temporal_worker_brain_write`: Run a local Temporal orchestrator that kicks off a ContextWorker activity. Have the activity authenticate via its Root Token and store a result trace into ContextBrain seamlessly.

### 2.3 Local E2E Sandbox (The "Pink Pony" Test)
**Objective**: Validate the full stack (Project SDK -> Router -> Brain -> Worker(Harvester)) without external side effects.
**Implementation**:
1. A specialized `pytest` fixture that spins up in-memory instances (or isolated Testcontainers for Postgres/Redis) of Router, Brain, and Worker.
2. The exact project manifest for `Pink Pony News` is compiled and registered via `bootstrap_standalone`.
3. A mock incoming webhook mimics a user message requesting a news digest.
4. The test asserts that:
   - The Dispatcher invokes the right tool.
   - Provenance tracking correctly logs the operation.
   - The trace appears in ContextBrain.

## 3. Implementation Steps

- [ ] Combine local standalone servers into a robust `pytest` local testing environment (`tests/integration/conftest.py`).
- [ ] Implement the Router-Brain integration cases.
- [ ] Implement the Worker-Brain activity test case.
- [ ] Design and map out the Pink Pony full E2E traversal.
- [ ] Verify that provenance tracking creates a comprehensive, unbroken chain of events for all integration paths.
