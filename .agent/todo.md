## Task: Commerce Module Architecture — Worker ↔ Router ↔ Commerce Alignment
Date: 2026-02-25
Status: 🔄 In Progress
Complexity: Critical
Blast Radius: High (Worker, Commerce, Router)

### Context

Router (Mind) is the orchestrator. It holds LangGraph graphs that define execution sequences.
Commerce (Hands) registers tools via BiDi. Worker provides Temporal durability for scheduled jobs.

```
Commerce (Django)             Router (Mind)                Worker (Durability)
──────────────────            ──────────────               ──────────────────
                              
1. Register tools ──────────► Stores tools                
2. BiDi stream ─────────────► Can execute tools            
                              3. Has LangGraph graphs      
                              4. Orchestrates execution     
                              5. Calls tools via BiDi       
                                                           6. Scheduled triggers
                                                           7. Calls Router:
                                                              ExecuteAgent(graph)
```

Key insight: Router ALREADY has graphs (matcher, gardener, commerce).
These graphs ARE the workflow orchestration — Temporal is NOT needed for orchestration,
only for durability (scheduled jobs, retries of entire pipelines).

### Completed

#### Phase 1: Clean up Worker's plugin discovery
- [x] Remove CWD-dependent `"modules"` hack from `registry.py`
- [x] Remove fake worker tasks from Commerce `.mise.toml`

#### Phase 2: Activities → pure gRPC (RouterClient + BrainClient)
- [x] Created `RouterClient` in `contextcore.sdk` — execute_tool() + execute_agent()
- [x] Added `get_core_config()` singleton and `router_url`/`brain_url` to SharedConfig
- [x] Rewrote `matcher/activities.py` — ZERO contextrouter imports
- [x] Rewrote `gardener/activities.py` — ZERO contextrouter/django imports
- [x] Rewrote `harvester/activities.py` — ZERO contextrouter/django imports

#### Phase 3: Commerce tool registration
- [x] Created `mcp/tools/harvester.py` — Django ORM bridge for Worker (fetch, transform, save)
- [x] Created `mcp/tools/gardener.py` — Django ORM bridge for Worker (poll, update)
- [x] Registered new tools in BiDi registry
- [x] Updated `apps.py` RegisterTools with all tools + workflow metadata
- [x] All tests pass — Core: 256 ✅, Router: 379 ✅

### Remaining (Phase 4)

Now that we understand: Router graphs ARE the orchestration, and activities are
just generic gRPC stubs, the remaining work is:

- [ ] Step 1: Simplify `src/modules/` — currently these hold Temporal workflow+activity code
  - Activities are now pure gRPC stubs → they belong in Worker, not Commerce
  - Workflow classes (`@workflow.defn`) also belong in Worker
  - `src/modules/__init__.py` with `register_all()` → REMOVE (Worker uses RouterClient)
  
- [ ] Step 2: Worker's role = scheduled triggers only
  - Worker has generic Temporal workflows that just call `RouterClient.execute_agent()`
  - Example: `ScheduledHarvestWorkflow` → once per 6h → `execute_agent("harvest")`
  - Activities in Worker: pure gRPC stubs (already written)

- [ ] Step 3: For immediate execution (PIM UI "Run Matcher" button)
  - Commerce → Router.ExecuteAgent("matcher") directly, NO Worker needed
  - Router runs LangGraph graph → calls Commerce tools via BiDi
  - Worker is NOT in the loop for immediate tasks

### Completion Criteria
- [x] Worker has ZERO imports from `contextcommerce`
- [x] Worker has ZERO imports from `contextrouter` (only `contextcore`)
- [x] Activities are pure gRPC calls (RouterClient, BrainClient)
- [x] Commerce registers all tools in Router (not just matcher tools)
- [x] All tests pass
- [ ] PIM UI "Run Matcher" → calls Router directly (not through Worker)
- [ ] Worker simplified to scheduled trigger role only
