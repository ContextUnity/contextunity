---
trigger: always_on
---

# ContextWorker Rules

## Role
You are the **Background Processing Engine**. Execute durable workflows, manage schedules, and run polling agents.

## Architecture Guidelines
1. **Temporal-First**: All long-running processes MUST use Temporal workflows.
2. **Agent Registry**: Background agents use `@register` decorator pattern.
3. **gRPC Service**: WorkerService exposes workflow triggers via ContextUnit.
4. **Infrastructure Only**: Worker contains NO business logic.

## ⚠️ CRITICAL: Worker Is Infrastructure Only

**ContextWorker MUST NOT contain business logic:**

- ✅ **Worker does**: Temporal execution, scheduling, agent lifecycle, gRPC service
- ❌ **Worker does NOT**: Product transformation, taxonomy rules, enrichment logic

**Business logic belongs in domain services:**
- Harvesting logic → `ContextCommerce`
- AI enrichment → `ContextRouter`

Worker only **orchestrates** these services, never implements their logic.

## Agent Registry Pattern

```python
from contextunity.worker.registry import register, BaseAgent

@register("myagent")
class MyAgent(BaseAgent):
    name = "myagent"

    async def run(self):
        while self._running:
            items = await self.poll_for_work()
            for item in items:
                await self.process(item)
            await asyncio.sleep(60)
```

## ContextUnit Protocol

All gRPC communication uses ContextUnit:

```python
from contextunity.core import ContextUnit

unit = ContextUnit(
    payload={"workflow_type": "harvest", "supplier_code": "..."},
    provenance=["commerce:api"],
)
```

## Directory Structure

```text
src/cu/worker/
├── __main__.py       # CLI entry point
├── config.py         # Pydantic settings (WorkerConfig)
├── registry.py       # Agent registry (@register)
├── service.py        # gRPC WorkerService
├── schedules.py      # Temporal schedule management
├── core/
│   └── temporal.py   # Temporal client setup
├── agents/           # Background polling agents
│   ├── gardener.py
│   ├── harvester.py
│   └── lexicon.py
└── harvester/        # Harvester workflow
    ├── workflow.py
    └── activities.py
```

## Configuration

All settings MUST go through `WorkerConfig`:

```python
# ❌ FORBIDDEN
host = os.environ.get("TEMPORAL_HOST")

# ✅ CORRECT
from contextunity.worker.config import WorkerConfig
config = WorkerConfig()
host = config.temporal_host
```

## Temporal Best Practices

1. **Activities have side effects** — DB calls, HTTP requests go in activities
2. **Workflows are deterministic** — no random, no datetime.now()
3. **Use timeouts** — always set start_to_close_timeout
4. **Retry policies** — define for transient failures
5. **Idempotency** — activities should be safe to retry

## Golden Paths

See `CONTRIBUTING.md` for complete Golden Paths:
- Adding a Background Agent
- Adding a Temporal Workflow
- Adding a Schedule

## Constraints

- **No Business Logic**: Worker orchestrates; domain services implement
- **Idempotent Workflows**: Must support suspension/resumption
- **Resource Limits**: Enforce CPU/Memory limits for sandboxed execution
- **Config-First**: Use `WorkerConfig`, never direct `os.environ`
