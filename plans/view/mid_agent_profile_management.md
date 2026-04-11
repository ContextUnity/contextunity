# Admin Agent Profile Management (MCP & UI)

> **Status**: PLANNED (Extracted from Core Backlog)
> **Updated**: 2026-04-02
> **Scope**: View, Router, Core

---

## 1. The Problem

The Ecosystem adheres to the "Token as Single Point of Truth (SPOT)" principle.
When an Agent (e.g., `ContextRouter` chat bot) mints a token to execute a job, it calls `TokenBuilder.mint_root()` setting its `agent_id` and injecting the permissions it believes it needs.

Currently, this configuration is statically defined inside the Router/Agent bootstrapping process.
However, system administrators need the ability to revoke or expand a specific agent's permissions "on the fly" without a redeploy (e.g., giving the Pink Pony bot full access to the `harvester` graph, or revoking SQL permissions from a problematic RAG agent).

## 2. Architecture

**ContextView** serves as the administrative Control Panel for the ContextUnity ecosystem. It must take ownership of the Agent Profiles repository.

### 2.1 ContextView UI & Database
- Add an `AgentProfile` model to the ContextView Django database.
- Key fields: `agent_id` (String), `max_permissions` (JSON Array), `is_active` (Boolean).
- Build a standard Django Admin UI (or standalone dashboard view) to edit these profiles.

### 2.2 MCP Tool Integration
Instead of building a direct network API from Router to View, we will expose the Agent Permissions via the `contextunity.view` MCP server.
- Expose an MCP tool: `get_agent_permissions(agent_id: str) -> list[str]`
- Alternatively, expose an AdminService gRPC endpoint if high-throughput reads are expected during bootstrap. 

### 2.3 Runtime Invocation (Router-Side)
When the Router handles a connection targeting a specific `agent_id`:
1. It queries the `AgentProfile` to retrieve the agent's absolute maximum permission bounds.
2. The results are cached in memory (or Redis) with a TTL of ~5 minutes.
3. During execution, when `mint_root()` is called, the provided permissions are *intersected* with the Administrator's allowed list.

## 3. Implementation Steps

- [ ] **Django Model**: Create `AgentProfile` in the ContextView project.
- [ ] **Admin UI**: Build the interface for editing agent permissions natively.
- [ ] **AdminService gRPC / MCP Tool**: Create the endpoint that exposes this configuration securely.
- [ ] **Router Caching**: Update `dispatcher.py` to fetch and cache these permissions.
- [ ] **Mint Interceptor**: Modify `chat.py` / `mint_root()` mapping logic to strictly enforce the View-defined permission ceiling.
