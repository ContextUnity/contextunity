# Commerce → Brain Direct Call Migration

**Initiative**: `extensions/commerce/`, `services/router/`, `services/worker/`
**Priority**: High
**Status**: 📋 Planning
**Date**: 2026-05-11
**Phase**: Post Phase 3

## 1. Context & Goal

Commerce extension currently calls `BrainClient` **directly** from the Django process — bypassing Router pipelines and Worker batch infrastructure. This is legacy from early Commerce development when Brain was tightly coupled to the harvester.

The platform already has the proper infrastructure:
- **Router graph pipelines** (Gardener, Enricher, Writer) for AI-orchestrated operations
- **Worker** (Temporal) for batch offloading heavy data operations
- **BiDi stream** for federated tool execution

All direct `BrainClient` usage in extensions violates the architectural boundary: **extensions call Router/Worker only; BrainClient stays platform-internal**.

See: `packages/core/src/contextunity/core/sdk/clients/brain/base.py` — `_get_metadata()` documents this as legacy that needs Phase 3 migration.

### Rationale & Impact

- **Security**: Direct calls bypass Router's token forwarding and Shield firewall. Commerce creates its own service tokens via `get_brain_service_token("commerce")` — a pattern that doesn't scale to multi-tenant isolation.
- **Observability**: Direct calls skip Router traces (Langfuse, BrainAutoTracer). Brain operations from Commerce are invisible to the platform observability stack.
- **Coupling**: Commerce has a hard dependency on Brain gRPC protos and `BrainClient` internals. Any Brain API change breaks Commerce directly instead of being absorbed by Router.
- **Consistency**: The same upsert/search operations are available through Router platform tools (`brain_search`, `brain_ingest`). Having two paths means two sets of bugs.

## 2. Boundaries & Invariants

### Must Preserve
- Product sync functionality (upsert on save/create)
- Taxonomy search/match for harvester normalization
- Matcher activities that query Brain for similarity
- Batch sync management commands

### Will Change
- Commerce → Brain direct calls become Commerce → Router/Worker calls
- `commerce/core/clients.py` stops re-exporting `BrainClient`
- `commerce/harvester/services/brain_client.py` (BrainTaxonomyClient) replaced with Router platform tool calls
- `commerce/tasks/brain_sync.py` migrates to Worker Temporal workflow

### Anti-Pattern Being Eliminated

```python
# LEGACY — extension calls Brain directly
from contextunity.core.sdk import BrainClient
from contextunity.core.tokens import get_brain_service_token

token = get_brain_service_token("commerce")
async with BrainClient(token=token) as client:
    await client.upsert(...)  # Bypasses Router, no observability
```

```python
# TARGET — extension calls Router/Worker
from contextunity.core.sdk import RouterClient
# or via Worker Temporal workflow for batch operations
```

## 3. Current Direct Call-Sites

| File | Operation | Frequency | Migration Target |
|------|-----------|-----------|------------------|
| `tasks/brain_sync.py` | `client.upsert()` — sync Product/DealerProduct | Per-save signal + batch | Worker Temporal workflow |
| `harvester/services/brain_client.py` | `BrainTaxonomyClient.search_taxonomy()` — vector/exact match | Per-product during normalization | Router `brain_search` platform tool via BiDi |
| `harvester/utils/normalizer.py` | Uses `BrainTaxonomyClient` | During harvester runs | Same as above |
| `modules/matcher/activities.py` | `client.search()` — similarity for matching | Temporal activity | Router platform tool or keep as Worker-internal |
| `core/management/commands/taxonomy.py` | `client.upsert()` — taxonomy bootstrapping | One-off CLI command | Worker Temporal workflow |
| `harvester/management/commands/taxonomy_sync.py` | `BrainClient` for taxonomy sync | One-off CLI command | Worker Temporal workflow |
| `core/clients.py` | Re-exports `BrainClient` | Import hub | Remove `BrainClient` re-export |

## 4. Execution Steps (Embedded ToDo)

### Phase 1: Worker Batch Workflows (brain_sync, taxonomy)

- [ ] **1.1** Create `worker/workflows/commerce_brain_sync.py` — Temporal workflow that accepts product IDs, calls Brain via Router platform tool
- [ ] **1.2** Migrate `tasks/brain_sync.py` to dispatch to Worker workflow instead of direct Brain call
- [ ] **1.3** Migrate `taxonomy.py` and `taxonomy_sync.py` management commands to dispatch to Worker
- [ ] **1.4** Verify signal-triggered per-product sync still works through Worker dispatch

**Why**: These are batch/background operations. Worker already handles Commerce batch jobs (harvester schedules). Brain sync is the same pattern.

### Phase 2: Harvester Taxonomy Search via Router

- [ ] **2.1** Ensure Router has a `brain_search` platform tool that supports taxonomy domain filtering
- [ ] **2.2** Replace `BrainTaxonomyClient` in `harvester/services/brain_client.py` with Router call via BiDi or RouterClient
- [ ] **2.3** Update `normalizer.py` to use the new taxonomy search path
- [ ] **2.4** Performance test: ensure Router hop doesn't degrade harvester throughput for bulk normalization runs

**Why**: Taxonomy search is the most latency-sensitive path. Needs validation that the extra Router hop is acceptable, or batch the requests.

### Phase 3: Matcher Activities

- [ ] **3.1** Evaluate: matcher activities run inside Temporal (Worker). Should they call Brain directly (Worker is a platform service) or go through Router?
- [ ] **3.2** If Worker-internal Brain calls are acceptable (Worker IS a platform service), document this as the exception pattern
- [ ] **3.3** If not, route through Router platform tools

**Why**: Worker is a platform service — it legitimately holds service tokens. The question is whether matcher should use Router's orchestration or Worker's direct Brain access.

### Phase 4: Cleanup

- [ ] **4.1** Remove `BrainClient` re-export from `commerce/core/clients.py`
- [ ] **4.2** Delete `commerce/harvester/services/brain_client.py` (BrainTaxonomyClient)
- [ ] **4.3** Update Commerce `modules/__init__.py` docstring — remove `BrainClient` from listed gRPC clients
- [ ] **4.4** Run Commerce test suite — fix any remaining direct Brain references

### Phase 5: Verification & Documentation

- [ ] **5.1** `grep -rn "BrainClient" extensions/commerce/` returns zero results (excluding tests that mock it)
- [ ] **5.2** End-to-end: product save → signal → Worker → Router/Brain upsert → verified in Brain
- [ ] **5.3** End-to-end: harvester run → taxonomy search via Router → normalization succeeds
- [ ] **5.4** Update Commerce AGENTS.md with the new boundary rule
- [ ] **5.5** MemPalace sync for changed files

## 5. User Review Required

> [!IMPORTANT]
> **Key decisions needed:**
> 1. **Matcher activities** (Phase 3): Worker is a platform service. Should its Temporal activities call Brain directly, or route through Router? Direct is simpler and lower-latency for internal batch jobs.
> 2. **Taxonomy search latency** (Phase 2.4): Harvester normalizes thousands of products. The extra Router hop may need batching or a dedicated fast-path platform tool.
> 3. **Signal-triggered sync**: Currently `post_save` → sync task. Should this become `post_save` → Worker dispatch (async), or is the current sync pattern acceptable with just the Brain call replaced?
