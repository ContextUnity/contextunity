---
title: "Access Control & Permissions Model"
description: "How ContextUnity enforces fine-grained capability-based security across all graphs, tools, and background processes using ContextTokens."
---

The **Unified Permission Model** is a 6-layer defense-in-depth architecture utilized across Core, Router, Brain, Shield, and View. It guarantees that any action—whether performed through a UI click or executed autonomously by an LLM Agent—is explicitly authorized through cryptographic ContextTokens.

## The Six Layers of Access Control

The architecture enforces security from the database up to the LLM context envelope:

### Layer 1: Multi-Tenant Data Isolation (Postgres RLS)
Every `ContextToken` carries an `allowed_tenants` array. This is strictly enforced in `ContextBrain` via PostgreSQL Row-Level Security (RLS). Cross-tenant queries are blocked natively at the database connection layer via `app.current_tenant` bindings.

### Layer 2: API Authentication (Host Application)
The surrounding Host Application (`apps/api` or Next.js) handles standard OAuth, Sessions, and JWTs. It translates user sessions into a root `ContextUnit` envelope, dropping raw web credentials natively at the Edge.

### Layer 3: Service-Level Control (gRPC Interceptors)
Every internal RPC endpoint requires an explicit namespace profile matches. For example:
- `ExecuteDispatcher` strictly requires the `router:invoke` permission.
- `UploadContext` strictly requires the `brain:write` permission.

### Layer 4: Token Signature Verification
The system validates the ed25519/KMS signature on the `ContextToken`, ensuring the payload (`user_id`, permissions, scopes) hasn't been tampered with or counterfeited by an attacker exploring a zero-day exploit.

### Layer 5: Fine-Grained Role Scopes
Tokens operate via nested capability schemas: `{domain}:{action}:{scope}`.
- Example: `brain:read`
- Example: `tool:sql:read`, `tool:sql:write`, `tool:sql:admin`

**Scope Inheritance**: Elevated actions imply lower actions implicitly. `brain:write` automatically grants `brain:read`. `tool:sql:admin` grants both read and write capabilities.

### Layer 6: Tool Execution Enforcement (`SecureTool`)
Before an executing Agent triggers a specific tool function (e.g. `query_database_table`), the `DispatcherAgent`'s `security_guard_node` explicitly intercepts the intended action and verifies if the currently executing `ContextToken` holds the necessary `tool:{name}` scope. If not, a `PERMISSION_DENIED` exception is raised back to the LLM agent directly.

## Profiles & Namespaces

By default, token scopes are bound to specific `NAMESPACE_PROFILES` maintained inside `contextcore/permissions.py`:

- **Admin Profile**: Absolute control within scoped tenants (granted to explicit project owners).
- **Pro Profile**: Access to read and write memory traces, invoke general intelligence agents, and access safe core tools.
- **System Profile**: Unbound backend worker access for crons and background processes (strictly fenced by network perimeters).
