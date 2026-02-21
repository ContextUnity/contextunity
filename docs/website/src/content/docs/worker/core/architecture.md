---
title: "ContextWorker Architecture"
description: "How Temporal runs background workflows, schedules, and reliable jobs using ContextWorker infrastructure."
---

**ContextWorker** is the core Temporal Worker Infrastructure inside ContextUnity. It abstracts away the complexity of background task scheduling, long-running agent workflows, and retry semantics.

Instead of writing business logic inside ContextWorker, it serves as a **Pure Infrastructure Execution Environment**. All domain-specific graph logic, integrations, and logic reside inside packages like `ContextCommerce` or `ContextRouter`.

## 1. Module Discovery Architecture

The Worker searches dynamically for plugins from installed packages and launches the appropriate workflows associated with those discovered packages. 

```python
# core/registry.py
KNOWN_PACKAGES = [
    "modules",                  # Running directly from a Commerce App Directory
    "contextcommerce.modules",  # Running from pip installed packages globally
]
```

### Decoupled Execution
For example, the Background "Gardener" agent (which classifies thousands of products) resides inside `contextcommerce/src/modules/gardener/`. The ContextWorker infrastructure simply imports `contextcommerce.modules.gardener` and runs its LangGraph agents, passing parameters to `contextrouter` through Django ORM connections.

## 2. Temporal Schedules

ContextWorker utilizes **Temporal Schedules** natively (replacing legacy background loopers like APScheduler).

Using the built-in CLI module `contextworker.schedules`, administrators can enforce background cron jobs across distributed containers with built-in deduplication:

```bash
# Create schedules dynamically bound to a specific Project ID
python -m contextworker.schedules create --tenant-id myproject_123

# List all active background cron patterns
python -m contextworker.schedules list

# Pause specific workflows during maintenance
python -m contextworker.schedules pause gardener-every-5min-myproject_123
```

### Common Schedules
ContextUnity runs default distributed background schedules out-of-the-box for:
- `harvester-daily`: Fetches raw API JSON payloads from global suppliers overnight.
- `gardener-every-5min`: A polling job running the Agentic and Deterministic Taxonomists continuously for recently processed vendor shipments.
- `sync-immediate`: Forces external channel integrations (like Shopify/Horoshop) when product states change.

## 3. High Availability

The Worker and Django API run on the exact same container base image during deployment. High availability is achieved by simply spinning up replica deployments scaling horizontally.

Because Temporal handles deduplication, executing identical copies of ContextWorker prevents duplicate background jobs from triggering at the same time across clusters.
