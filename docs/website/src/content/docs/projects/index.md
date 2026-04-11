---
title: Project Integration
description: Connect your application to ContextUnity via manifest-driven bootstrap.
---

## Overview

ContextUnity separates **shared services** (the platform) from **projects** (your applications).

- **Projects** live outside the monorepo (e.g. `~/Projects/cu-projects/`)
- **Integration** is via `contextunity.project.yaml` manifest + gRPC
- **Never** import service internals (`contextunity.router`, `contextunity.brain`) — use the SDK

## Quick Start

### 1. Create the Manifest

```yaml
# contextunity.project.yaml at project root
apiVersion: "contextunity/v1alpha1"
kind: "ContextUnityProject"

project:
  id: "my-project"
  name: "My Project"
  tenant: "my-project"

services:
  router: { enabled: true }
  brain: { enabled: true }

router:
  graph:
    id: "my-project"
    template: "sql_analytics"
  tools:
    - name: "my_sql_tool"
      type: "sql"
      execution: "federated"
```

### 2. Define Federated Tools

```python
# my_project/tools.py
from contextunity.core.sdk.tools import federated_tool
from contextunity.core.sdk import FederatedToolCallContext

@federated_tool("my_sql_tool")
async def execute_query(query: str, ctx: FederatedToolCallContext) -> dict:
    """All tools execute within your project process.
    The SDK automatically connects them to the Router via gRPC BiDi stream.
    """
    assert ctx.caller_tenant
    return {"status": "ok", "data": []}
```

### 3. Bootstrap in One Call

```python
import my_project.tools  # Evaluates the file, registering @federated_tool definitions
from contextunity.core.sdk.bootstrap import bootstrap_standalone

# Safe, idempotent bootstrap
bootstrap_standalone()
```

### 4. Environment Variables

```bash
REDIS_URL=redis://localhost:6379/0
REDIS_SECRET_KEY=your-encryption-key
CU_PROJECT_SECRET=<generate with: python -m contextunity.core.cli.mint hmac>
# Optional override for gRPC endpoints
# CU_ROUTER_GRPC_URL=localhost:50050
```

## Security

- **CU_PROJECT_SECRET** — Required for HMAC signing (Open Source mode)
- **CU_SHIELD_GRPC_URL** — Enterprise mode (Shield issues session tokens)
- Security is **always on** — no toggle

See [Security Integration](/core/security/) for details.

## Full Reference

- **Manifest schema** — `packages/core/src/contextunity.core/manifest/models.py`
- **Golden example** — `packages/core/src/contextunity.core/manifest/examples/`
- **Root docs** — `docs/projects.md` (in repo) — full integration guide
