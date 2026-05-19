# pi-coding-agent SDK Adapter Boundary

## 1. Role and Evaluation Boundary
The `@mariozechner/pi-coding-agent` SDK is evaluated **strictly as a bounded adapter candidate**. It is NOT a replacement for the ContextUnity runtime contracts, Dispatcher rules, or ContextUnit execution pipelines.

Its primary purpose is to act as an external coding-agent adapter that can interface with ContextUnity components, provided it operates entirely within the constraints defined in `docs/boundaries/agent_boundaries.md`.

## 2. Capability Matrix

| Feature | Allowed | Forbidden | Notes |
|---------|---------|-----------|-------|
| Code Generation | Yes | No | Restricted to local workspace. |
| Host Execution | No | Yes | Cannot execute code directly on the host without a sandbox. |
| Token Scope Bypass | No | Yes | Must respect ContextToken. |
| Direct DB Write | No | Yes | Cannot connect to live DBs. |

## 3. Tool Exposure List

### Allowed Tools
* Workspace file reads (bounded).
* Workspace file writes (bounded).
* Isolated test runners (`pytest`, `npm test` inside the workspace).
* `git` commands restricted to local branches (no direct pushes to `main`).

### Forbidden Tools
* Shell tools capable of arbitrary network egress outside the workspace logic.
* Secrets and environment variable dumpers.
* Raw production database connection tools.

## 4. Evaluation Decision
**Decision: Deferred to Phase 5 (Testability & Infrastructure)**

The SDK adapter cannot be treated as an architectural dependency for Phase 1. Its integration will only be explored once the Shield policy gates, Worker queues, and TestMan sandboxes are fully operational (expected around Phase 5). Any future evaluation will require strict safety, tracing, and observability constraints.
