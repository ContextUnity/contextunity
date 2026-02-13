# ContextWorker: Implementation Plan

## Overview

ContextWorker is the **Temporal Worker Infrastructure** for ContextUnity. It provides the core machinery for running workflows - module discovery, worker factory, and schedule management.

**Key design**: Worker is pure infrastructure. All business modules live in ContextCommerce.

## Architecture

```
┌──────────────────────────────────────────────────────────────┐
│                    ContextCommerce                            │
│                                                               │
│  dependencies:                                                │
│    - contextworker (infrastructure)                           │
│    - contextrouter (graphs)                                   │
│    - django (ORM)                                             │
│                                                               │
│  modules/                                                     │
│    harvester/   → Vendor data import                          │
│    gardener/    → Product enrichment                          │
│    sync/        → Channel sync                                │
│                                                               │
│  graphs/commerce/                                             │
│    gardener/    → AI classification (LangGraph)               │
│    lexicon/     → Content generation (LangGraph)              │
│    matcher/     → Deduplication (LangGraph)                   │
│                                                               │
└──────────────────────────────────────────────────────────────┘
                            │
                            │ depends on
                            ▼
┌──────────────────────────────────────────────────────────────┐
│                    ContextWorker                              │
│                                                               │
│  core/                                                        │
│    registry.py  → Module discovery                            │
│    worker.py    → Temporal worker factory                     │
│                                                               │
│  schedules.py   → Temporal schedule management CLI            │
│  __main__.py    → python -m contextworker                     │
│                                                               │
│  harvester/     → Legacy orchestrator (used by modules)       │
│                                                               │
└──────────────────────────────────────────────────────────────┘
```

## Module Discovery

Worker discovers modules from installed packages:

```python
# core/registry.py
KNOWN_PACKAGES = [
    "modules",                  # Running from Commerce dir
    "contextcommerce.modules",  # pip installed
]

def discover_plugins(self):
    for package in KNOWN_PACKAGES:
        try:
            mod = importlib.import_module(package)
            mod.register_all(self)
            return
        except ImportError:
            continue
```

## Running

### Docker Compose

```yaml
services:
  django:
    image: commerce:latest
    command: python manage.py runserver 0.0.0.0:8000
    
  worker:
    image: commerce:latest  # SAME IMAGE
    command: python -m contextworker
    deploy:
      replicas: 3
      
  temporal:
    image: temporalio/auto-setup:latest
```

### Local Development

```bash
# Install Commerce (includes Worker)
cd contextcommerce
uv sync

# Run Worker
python -m contextworker

# Or run specific modules
python -m contextworker --modules harvester gardener
```

### Schedules

```bash
# Create schedules
python -m contextworker.schedules create --tenant-id myproject

# List
python -m contextworker.schedules list

# Pause/unpause
python -m contextworker.schedules pause gardener-every-5min-myproject
```

## Implementation Status

### Phase 1: Harvester ✅
- [x] Orchestrator with fetch/transform/save
- [x] Supplier config loading
- [x] Image sync
- [x] Genericized (no project-specific code)

### Phase 2: Temporal Workflows ✅
- [x] HarvestWorkflow
- [x] GardenerWorkflow
- [x] SyncWorkflow
- [x] Module registry
- [x] Worker factory

### Phase 3: Schedules ✅
- [x] Temporal Schedules (replaced APScheduler)
- [x] CLI for schedule management
- [x] Default schedules (harvester-daily, gardener-every-5min)

### Phase 4: Commerce Modules ✅
- [x] Moved all modules to Commerce
- [x] Django ORM in activities
- [x] Direct graph imports
- [x] Removed [commerce] optional dependency

## Files Structure

### Worker (infrastructure only)

```
contextworker/src/contextworker/
├── __init__.py
├── __main__.py         # CLI entry point
├── schedules.py        # Schedule management CLI
│
├── core/
│   ├── __init__.py
│   ├── registry.py     # Module discovery
│   └── worker.py       # Temporal worker factory
│
├── harvester/          # Legacy (used by Commerce modules)
│   ├── orchestrator.py
│   ├── config.py
│   └── suppliers/
│
└── service.py          # gRPC service (optional)
```

### Commerce (modules)

```
contextcommerce/src/modules/
├── __init__.py         # register_all()
│
├── harvester/
│   ├── __init__.py     # register()
│   ├── workflow.py
│   └── activities.py   # Django ORM
│
├── gardener/
│   ├── __init__.py
│   ├── workflow.py
│   └── activities.py   # Django ORM + graph import
│
└── sync/
    ├── __init__.py
    ├── workflow.py
    ├── activities.py
    └── adapters/
        └── channel_adapter.py
```

## Environment Variables

| Variable | Description |
|----------|-------------|
| `TEMPORAL_HOST` | Temporal server (default: localhost:7233) |
| `DATABASE_URL` | PostgreSQL connection |
| `PROJECT_DIR` | Project config directory |
| `TENANT_ID` | Default tenant ID |
