# ContextWorker: Orchestration & Automation

## Overview

ContextWorker is the **Job Runner** of the system. It handles long-running processes, scheduled tasks, and event-driven workflows. It does *not* contain business logic (which lives in Router Agents or Commerce Services) but *orchestrates* them.

## 1. Components

### A. Harvester (Import Engine)
*   **Role**: Fetches data from external suppliers (Files, API).
*   **Flow**: Fetch -> Transform -> Brain (gRPC).
*   **Status**: Migration from Commerce in progress. Orchestrator and logic moving to `contextworker/harvester`.

### B. Scheduler (Cron)
*   **Role**: Triggers periodic tasks.
*   **Tasks**:
    *   `run_gardener`: Triggers Router's Gardener agent every X minutes.
    *   `sync_horoshop`: Triggers Site Sync.
*   **Implementation**: `APScheduler` (current), moving to Temporal (future).

### C. Agents (Runners)
*   **Role**: Wrappers to invoke Router Agents.
*   **`GardenerAgent`**: Polls DB/Queue, invokes Router, writes results.
*   **`HarvesterAgent`**: Wrapper around Harvester orchestrator.

## 2. Architecture

```mermaid
graph TD
    Scheduler -->|Trigger| HarvesterAgent
    Scheduler -->|Trigger| GardenerAgent
    
    HarvesterAgent -- Fetch/Transform --> BrainDB[(Brain DB)]
    
    GardenerAgent -- 1. Poll Pending --> BrainDB
    GardenerAgent -- 2. Classify --> Router[ContextRouter]
    GardenerAgent -- 3. Write Result --> BrainDB
```

## 3. Implementation Order

### Phase 1: Harvester Migration ✅ COMPLETED
- [x] **Orchestrator**: Logic in `contextworker/harvester/orchestrator.py`
- [x] **Scheduler**: `contextworker/harvester/scheduler.py` with APScheduler
- [x] **Suppliers**: Configs in `contextworker/harvester/suppliers/`
- [x] **CLI**: `mise tasks` for harvest, sync-images, etc.
- [x] **Image Sync**: `contextworker/harvester/sync_images.py`

### Phase 2: Gardener Automation ✅ COMPLETED
- [x] **Polling**: Scheduler triggers Gardener
- [x] **Router Call**: Invokes Router Gardener graph
- [x] **Write Back**: Updates `DealerProduct.enrichment` field

### Phase 3: Temporal Integration 📋 FUTURE
- [ ] Replace `APScheduler` with Temporal workflows for better reliability and retries.
