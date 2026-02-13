---
name: New ContextUnity Project
description: How to create a new project that uses ContextUnity services correctly
---

# Creating a New ContextUnity Project

This skill guides you through creating a new project that correctly integrates with ContextUnity services.

## Prerequisites

Before starting, ensure you understand:
- ContextUnit protocol (the atomic data unit)
- Service roles: Router (AI), Brain (Data), Temporal (Orchestration)
- Proto-first development pattern

## Step-by-Step Process

### 1. Create Project Structure

```
projects/my_project/
├── src/my_project/
│   ├── __init__.py
│   ├── __main__.py          # CLI entry point
│   ├── config.py             # Pydantic settings
│   ├── core/
│   │   └── router.py         # Router client wrapper
│   └── workflows/
│       ├── __init__.py
│       ├── main.py           # Main Temporal workflow
│       └── activities/       # Temporal activities
│           ├── __init__.py
│           └── my_activity.py
├── pyproject.toml
├── .env.example
└── docker-compose.yml
```

### 2. Configure Dependencies (pyproject.toml)

```toml
[project]
name = "my_project"
version = "0.1.0"
requires-python = ">=3.13"
dependencies = [
    "temporalio>=1.10.0",
    "aiogram>=3.0.0",        # If using Telegram
    "pydantic>=2.0.0",
    "python-dotenv>=1.0.0",
    "contextcore",            # ContextUnity kernel
]

[tool.uv.sources]
contextcore = { path = "../../contextcore" }
```

### 3. Create Settings (config.py)

```python
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    # External APIs
    openai_api_key: str = ""
    
    # Embeddings
    embedder_type: str = "openai"
    openai_embedding_model: str = "text-embedding-3-small"
    
    # ContextUnity Services
    context_brain_url: str = "localhost:50051"
    context_router_url: str = "localhost:50053"
    temporal_host: str = "localhost:7233"
    
    # App-specific
    tenant_id: str = "my_project"
    
    class Config:
        env_file = ".env"
        extra = "ignore"

settings = Settings()
```

### 4. Create CLI Entry Point (__main__.py)

```python
import asyncio
import click
from temporalio.client import Client
from temporalio.worker import Worker

from .config import settings
from .workflows.main import MainWorkflow
from .workflows.activities import my_activity

TASK_QUEUE = "my-project-queue"

@click.group()
def cli():
    pass

@cli.command()
def worker():
    """Run the Temporal worker."""
    asyncio.run(run_worker())

@cli.command()
def schedule():
    """Create Temporal schedule."""
    asyncio.run(create_schedule())

@cli.command()
def run():
    """Trigger workflow manually."""
    asyncio.run(trigger_run())

async def run_worker():
    client = await Client.connect(settings.temporal_host)
    worker = Worker(
        client,
        task_queue=TASK_QUEUE,
        workflows=[MainWorkflow],
        activities=[my_activity],
    )
    await worker.run()

async def create_schedule():
    from temporalio.client import Schedule, ScheduleActionStartWorkflow, ScheduleSpec
    
    client = await Client.connect(settings.temporal_host)
    await client.create_schedule(
        "my-project-schedule",
        Schedule(
            action=ScheduleActionStartWorkflow(
                MainWorkflow.run,
                args=[settings.tenant_id],
                id="main-workflow",
                task_queue=TASK_QUEUE,
            ),
            spec=ScheduleSpec(cron_expressions=["0 9 * * *"]),
        ),
    )
    print("Schedule created!")

if __name__ == "__main__":
    cli()
```

### 5. Interact with Brain (core/brain.py)

#### Option A: SDK Client (Recommended)

The SDK handles connection management, provenance, and type conversion automatically.

**Location**: `contextcore/src/contextcore/sdk.py` → `BrainClient`

```python
from contextcore import BrainClient

from ..config import settings

# Initialize client (reuse across requests)
brain_client = BrainClient(host=settings.context_brain_url)


async def search_brain(tenant_id: str, query_text: str, limit: int = 10):
    """Search Brain using SDK (recommended)."""
    results = await brain_client.search(
        tenant_id=tenant_id,
        query_text=query_text,
        limit=limit,
        source_types=["news_fact", "document"],  # Optional filter
    )
    # Returns List[SearchResult] with id, content, score, source_type, metadata
    return results


async def upsert_to_brain(tenant_id: str, content: str, source_type: str):
    """Upsert content to Brain using SDK."""
    item_id = await brain_client.upsert(
        tenant_id=tenant_id,
        content=content,
        source_type=source_type,
        metadata={"source": "my_project"},
    )
    return item_id
```

**Benefits**:
- ✅ 3 lines vs 15+ lines
- ✅ Automatic provenance (`sdk:brain_client:search`)
- ✅ Connection reuse (no manual channel.close())
- ✅ Typed responses (`SearchResult` instead of `dict`)
- ✅ Mode switching (`grpc` ↔ `local`)

#### Option B: Direct gRPC (Advanced)

Use when you need full control or for operations not in SDK.

```python
from contextcore import ContextUnit, brain_pb2_grpc, context_unit_pb2
import grpc

from ..config import settings


async def search_brain_direct(tenant_id: str, query_text: str, limit: int = 10):
    """Search Brain using direct gRPC (advanced)."""
    channel = grpc.aio.insecure_channel(settings.context_brain_url)
    stub = brain_pb2_grpc.BrainServiceStub(channel)
    
    unit = ContextUnit(
        payload={
            "tenant_id": tenant_id,
            "query_text": query_text,
            "limit": limit,
            "source_types": [],
        },
        provenance=["my_project:search"],  # Manual provenance
    )
    
    results = []
    async for response_pb in stub.Search(unit.to_protobuf(context_unit_pb2)):
        result = ContextUnit.from_protobuf(response_pb)
        results.append(result.payload)
    
    await channel.close()  # Don't forget!
    return results
```

**When to use**:
- Custom streaming logic
- Operations not in SDK
- Debugging wire-level issues

### 6. Create Main Workflow

```python
from datetime import timedelta
from temporalio import workflow

with workflow.unsafe.imports_passed_through():
    from ..workflows.activities import my_activity

@workflow.defn
class MainWorkflow:
    @workflow.run
    async def run(self, tenant_id: str) -> dict:
        workflow.logger.info(f"[{tenant_id}] Starting workflow")
        
        # Step 1: Call activity
        result = await workflow.execute_activity(
            my_activity,
            args=[tenant_id],
            start_to_close_timeout=timedelta(minutes=5),
        )
        
        return {"status": "completed", "result": result}
```

### 7. Create .env.example

```bash
# External APIs
OPENAI_API_KEY=sk-xxx

# Embeddings (no GPU needed)
EMBEDDER_TYPE=openai
OPENAI_EMBEDDING_MODEL=text-embedding-3-small

# ContextUnity Services
CONTEXT_BRAIN_URL=localhost:50051
CONTEXT_ROUTER_URL=localhost:50053
TEMPORAL_HOST=localhost:7233

# App Settings
TENANT_ID=my_project
```

## Schema Setup

If your project needs custom tables in Brain:

### Option A: Use Existing Modules

```python
from contextbrain.storage.postgres.schema import build_schema_sql

# PinkPony style (news)
statements = build_schema_sql(
    vector_dim=1536,
    include_news_engine=True,
)

# Traverse style (commerce)
statements = build_schema_sql(
    vector_dim=1536,
    include_commerce=True,
)
```

### Option B: Extend Brain Schema

1. Add new schema function in `contextbrain/storage/postgres/schema.py`
2. Add new flag to `build_schema_sql(include_my_module=False)`
3. Create Alembic migration

## Common Mistakes to Avoid

| Mistake | Solution |
|---------|----------|
| Creating local `init.sql` | Use Brain schema modules |
| Using `unit.metadata` | Use `unit.payload` |
| Starting worker without schedule | Run both `worker` AND `schedule` commands |
| Assuming SDK methods exist | Check `.proto` files first |
| Hardcoding workflow delays | Use `workflow.sleep()` |
| Storing state locally | Use Temporal for workflow state, Brain for data |

## Testing Checklist

- [ ] Proto methods verified against `.proto` files
- [ ] `tenant_id` passed to all Brain operations
- [ ] Temporal worker starts without errors
- [ ] Temporal schedule appears in UI
- [ ] Manual run triggers workflow
- [ ] Data appears in Brain tables
