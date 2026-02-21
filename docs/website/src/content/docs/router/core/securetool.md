---
title: "SecureTool (Mandatory Enforcement)"
description: "How ContextRouter wraps external execution logic inside a strict, tenant-isolated security boundary."
---

**SecureTool** is the mandatory access control boundary for all tool executions across ContextUnity's Router architecture. It eliminates implicit cross-tenant privileges and closes prompt injection vulnerabilities by wrapping plain LangChain tools (`@tool` or `BaseTool`) with strict permission schemas.

## Overview & Architecture

Before SecureTool, a vulnerability existed where an LLM could generate arbitrary malicious API queries on behalf of an authenticated User, accessing data belonging to "Hospital B" while running as "Hospital A".

SecureTool introduces **Tenant Isolation** at the application execution layer (Layer 1 Defense), supplementing Postgres RLS (Layer 2) and gRPC boundary checks.

Every tool registered in Router *must* pass through:
```python
from contextrouter.cortex.tools import register_tool
```

```mermaid
graph TD
    A[External Tool / @tool] -->|Automatic Wrap| B[SecureTool Instance]
    B -->|Binds Caller Tenant| C[bound_tenant = 'tenant_a']
    B -->|Requires Permission| D[required_permission = 'tool:execute_sql']
    C --> E{LLM Triggers Tool}
    D --> E
    E --> F{_enforce_permission}
    F -->|Deny| G[PermissionError]
    F -->|Allow| H[Tool Execution]
```

## Security Mechanisms

### 1. Hard Tenant Binding
Every `SecureTool` instance is permanently bound to the `project_id` or `tenant_id` of the caller requesting the tool registration. 

When a tool executes, `_enforce_permission()` checks the executing `ContextToken`. If `token.allowed_tenants` does not strictly contain the tool's `bound_tenant`, a `PermissionError` is thrown, blocking execution immediately. 

An LLM generating cross-tenant parameters will fail because the tool itself is bound contextually to the tenant.

### 2. Required Permissions
`SecureTool` verifies that the `ContextToken` holds the specific `tool:{name}` capability.
1. The developer annotates a tool: `@tool("execute_sql")`.
2. `SecureTool` wraps it, requiring the permission string `tool:execute_sql`.
3. If the user payload or Agent lacks that specific permission in its token, execution stops.

### 3. Prompt Injection Defense
In multi-tenant schemas (like `RegisterTools` payload), a malicious project owner might try to register a graph with dangerous system prompts.

SecureTool mitigates this because dynamic graphs registered by external projects assume the tenant of that specific caller. An injected prompt calling a global tool will fail because the dynamic tools registered by the attacker are bound to the attacker's own tenant and cannot access sibling project data.

## Escaping Enforcement (Internal Tools Only)

For core platform functions that are inherently tenant-agnostic (e.g., retrieving the current time or math calculators), developers can decorate them with the `mark_infra` utility.

```python
from contextrouter.cortex.tools import mark_infra

@tool
@mark_infra
def get_server_status():
    """Returns global platform status."""
    return "ONLINE"
```

`mark_infra` signals to `register_tool()` that `skip_auth=True` should be applied, disabling Token/Tenant verification during execution. This should be used **sparingly** and never for functions accessing databases, APIs, or files.
