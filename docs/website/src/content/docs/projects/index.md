---
title: Project Integration
description: Connect your application to ContextUnity via manifest-driven bootstrap.
---

## Overview

ContextUnity separates **shared services** (the platform) from **projects** (your applications).

- **Projects** live outside the monorepo (e.g. `~/Projects/cu-projects/`)
- **Integration** is via `contextunity.project.yaml` manifest + gRPC
- **Never** import service internals (`contextrouter`, `contextbrain`) — use the SDK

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
    mode: "template"
    template: "sql_analytics"
  tools:
    - name: "my_sql_tool"
      type: "sql"
      execution: "federated"
      executor_id: "my-executor"
      entrypoint: "app.tools.handle"
```

### 2. Bootstrap in One Call

```python
from contextcore.sdk.bootstrap import register_and_start
from contextcore.sdk.config import ProjectBootstrapConfig

config = ProjectBootstrapConfig.from_env(
    manifest_path="contextunity.project.yaml",
)
register_and_start(
    config=config,
    prompt_map={"src/app/prompts.py::PROMPT": MY_PROMPT},
    tool_handler=my_tool_handler,
)
```

### 3. Environment Variables

```bash
CONTEXTROUTER_GRPC_URL=localhost:50050
CU_PROJECT_SECRET=<generate with: python -m contextcore.cli.mint hmac>
```

## Security

- **CU_PROJECT_SECRET** — Required for HMAC signing (Open Source mode)
- **CONTEXTSHIELD_GRPC_URL** — Enterprise mode (Shield issues session tokens)
- Security is **always on** — no toggle

See [Security Integration](/core/security/) for details.

## Full Reference

- **Manifest schema** — `services/contextcore/src/contextcore/manifest/models.py`
- **Golden example** — `services/contextcore/src/contextcore/manifest/examples/`
- **Root docs** — `docs/projects.md` (in repo) — full integration guide
