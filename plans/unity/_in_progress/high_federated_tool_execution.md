# Federated Tool Execution (BiDi Binding)

> **Canonical Status (2026-03-16)**: Moved under `plans/unity/_in_progress` because this plan conflicts with the new manifest-first integration model.
> It is preserved as an active input, but it must now be reconciled with the unified `contextunity.project.yaml` contract before further implementation.


> **Status**: ⏳ Phase 1 Done
> **Created**: 2026-02-18
> **Priority**: HIGH
> **Scope**: Cross-cutting — Router, Core (proto), All Projects
> **Blast Radius**: High (affects all project integrations, SQL execution, future tool types)
> **Depends on**: `router/done/dispatcher_agent_implementation.md`, `shield/high_secrets_vault_and_encryption.md`

---

## 0. Executive Summary

**Federated Tool Execution** (also known as Inversion of Control / BiDi Binding) is the
architecture that transforms ContextRouter from a "does everything" monolith into a
**Cognition Provider** — Router decides _what_ to do, projects decide _how_ to do it.

Instead of sending database credentials (DSN) to Router for direct SQL execution, projects
open a **bidirectional gRPC stream** (`ToolExecutorStream`) and become remote executors.
Router pushes execution Intents, projects execute locally and return results.

**Key principle**: Zero-Knowledge execution. Router never sees credentials, never touches
the database, never holds sensitive data. The project's trust boundary is never crossed.

### Why This Matters (Enterprise)

| Old Pattern (Shield DSN) | New Pattern (BiDi Binding) |
|---|---|
| DSN leaves project boundary → Router holds DB password | DSN stays in project process. Router has zero DB access |
| Client must open **inbound** port to their DB | Client opens **outbound** gRPC stream (firewalls always allow) |
| Shield restart loses DSN → Router SQL breaks | No external dependency. Stream auto-reconnects |
| Prompt Injection → attacker controls SQL in Router's process | SQL validates + executes in project's process. Project controls blast radius |
| Legal liability: Router executes destructive queries | Legal liability: project validates and executes, Router only suggests |
| Scaling: Router holds connection pool per project DB | Scaling: each project manages its own connection pool |

---

## 1. Architecture

```
┌─────────────────────────────┐          ┌──────────────────────────────────┐
│  Project (NSZU / Traverse)  │          │     ContextRouter (:50050)       │
│  (client's network)         │          │     (ContextUnity cloud)         │
│                             │          │                                  │
│  1. RegisterTools ──────────────────►  │  Creates tool shell (no DSN)    │
│     {project_id, tools,               │  Graph registered                │
│      graph, NO credentials}           │                                  │
│                             │          │                                  │
│  2. ToolExecutorStream ◄────────────►  │  Bidi stream opens              │
│     ready: {project_id, tools}        │  StreamExecutorManager tracks    │
│                             │          │                                  │
│     ... user sends question ...       │                                  │
│                             │          │                                  │
│  ◄── execute: {tool, sql, id} ────────┤  Router sends Intent via stream  │
│                             │          │                                  │
│  ──► result: {columns, rows, id} ─────┤  Project executes locally        │
│                             │          │                                  │
│  DSN never leaves here ─────┤          │  Router never touches DB        │
└─────────────────────────────┘          └──────────────────────────────────┘
```

### Execution Modes (Smart Delegation)

`db_executor` closure checks on **every call**:

```
1. StreamExecutorManager.is_available(project_id, tool) → bidi stream (primary)
2. database_url from Shield → direct psycopg (fallback, via GetSecret)
3. Neither → return error
```

Projects can connect/disconnect dynamically — tools transparently switch modes.

| State | Who Executes SQL | DSN Location |
|-------|-----------------|--------------|
| Stream connected | **Project** (via bidi stream) | Project's process |
| Stream disconnected, Shield has DSN | **Router** (direct psycopg) | Shield → Router closure |
| Neither | Error returned | — |

---

## 2. Use Cases This Pattern Unlocks

### 2.1 Enterprise On-Premise (B2B Sales)

When a corporation says "we won't share DB access":
- Deploy a lightweight Docker container (BiDi client) in their network
- Container opens outbound gRPC stream to ContextRouter cloud
- Router sends Intents, container executes locally with local credentials
- **Removes 90% of CISO objections** — no inbound ports, no credential sharing

### 2.2 Bring Your Own Compute (BYOC)

For heavy processing (parsing 10GB price lists, image processing):
- Router pushes task via BiDi stream to project's infrastructure
- Project uses its own CPU/GPU to execute
- ContextUnity pays only for LLM tokens, not compute

### 2.3 Client-Side Human-in-the-Loop (HITL)

Since execution happens on the project side, the project can intercept:
- "LLM wants to execute `send_invoice`" → show approval button to human
- Human approves → project executes and returns result to Router
- **Natural HITL without Router changes**

### 2.4 Remote CLI / OpenClaw

Install `context-agent` CLI on local machine:
- Opens BiDi stream to cloud Router
- Registers tools: `run_bash_command`, `pulumi_deploy`, `file_read`
- From phone/Telegram: "Deploy new cluster on AWS"
- Cloud AI sends Intents, local machine executes bash commands
- **Cloud brain, local hands**

### 2.5 Temporal Worker Fallback (Durable Execution)

BiDi streams are ideal for fast, synchronous calls (1-2s response).
For long-running tasks (10GB parsing, model training):
- Router pushes task to Temporal instead of BiDi stream
- Client runs Temporal Worker in their network, listening on project-specific task queue
- Temporal guarantees delivery even if client restarts
- **BiDi for fast calls, Temporal for durable calls**

---

## 3. Stream Protocol

Messages are `ContextUnit` protobuf with `action` field in payload.

### Project → Router

| Action | Fields | Description |
|--------|--------|-------------|
| `ready` | `project_id`, `tools: [...]` | Announces project and its tools |
| `result` | `request_id`, `columns`, `rows`, `row_count` | Execution result |
| `error` | `request_id`, `error: "..."` | Execution failure |
| `heartbeat` | — | Keep-alive signal |

### Router → Project

| Action | Fields | Description |
|--------|--------|-------------|
| `execute` | `tool`, `request_id`, `args: {sql: "..."}` | Execution request (Intent) |
| `keepalive` | — | Keep-alive signal |

---

## 4. Security Model

| Concern | How It's Handled |
|---------|------------------|
| **DSN isolation** | `DATABASE_URL` never leaves the project process |
| **Registration auth** | `tools:register` write scope in ContextToken |
| **Stream auth** | `tools:execute` permission in ContextToken |
| **SQL validation** | Project validates SQL before execution (SELECT/WITH only) |
| **Timeouts** | Statement timeout + row limits per tool config |
| **Reconnection** | Exponential backoff (2s → 30s max) |
| **No new ports** | Stream runs on same gRPC port as RegisterTools |
| **TLS** | Uses existing gRPC TLS (mTLS when enabled) |

### Trust Boundaries

```
┌──────────────────────────────────────────────────────────────────┐
│                   ContextUnity Cloud                             │
│                                                                  │
│  Router: LLM → "What SQL to run?" → Intent                     │
│          ↕ gRPC (TLS)                                            │
│  Shield: Platform API keys (OpenAI, etc.) — NOT client DSNs     │
│                                                                  │
└──────────────────────────────────────────────────────────────────┘
                              ↕ outbound gRPC stream (TLS)
┌──────────────────────────────────────────────────────────────────┐
│                   Client Network                                 │
│                                                                  │
│  BiDi Client: validate_sql() → psycopg.execute() → result      │
│  DATABASE_URL: lives here, never crosses this boundary          │
│                                                                  │
└──────────────────────────────────────────────────────────────────┘
```

**Shield's role changes**: Shield stores **platform infrastructure secrets** (OpenAI API keys,
Redis passwords, Brain DB). Client business secrets (project DSNs) stay in client's process.

---

## 5. Implementation Status

### Phase 1 — BiDi Stream SQL Callback ✅ DONE (2026-02-18)

| File | Location | Status | Description |
|------|----------|--------|-------------|
| `protos/router.proto` | Core | ✅ Done | Added `ToolExecutorStream` RPC |
| `service/stream_executors.py` | Router | ✅ Done | `StreamExecutorManager` singleton |
| `service/tool_factory.py` | Router | ✅ Done | Smart delegation (stream → psycopg → error) |
| `service/mixins/stream.py` | Router | ✅ Done | `ToolExecutorStream` bidi handler |
| `service/dispatcher_service.py` | Router | ✅ Done | Integrated `StreamMixin` |
| `src/chat/stream_executor.py` | NSZU | ✅ Done | Bidi stream client (daemon thread, auto-reconnect) |
| `src/chat/apps.py` | NSZU | ✅ Done | Removed Shield PutSecret, added stream startup |
| Documentation | Router fulldoc, docs site | ✅ Done | Full protocol documentation |

### Phase 2 — Universal Tool Types (planned)

Extend BiDi binding beyond SQL to any tool type:

- [ ] 2.1 Generalize stream protocol: `execute` carries tool type + args (not just SQL)
- [ ] 2.2 Project-side tool registry: project declares execution capabilities
- [ ] 2.3 File access tools: `read_file`, `write_file` (project filesystem)
- [ ] 2.4 API proxy tools: project executes external API calls with its own credentials
- [ ] 2.5 Custom compute tools: project runs arbitrary Python functions

### Phase 3 — Temporal Worker Fallback (planned)

For long-running tasks, fall back to Temporal:

- [ ] 3.1 Detect task duration hint in tool config (sync vs durable)
- [ ] 3.2 Router pushes durable tasks to Temporal task queue
- [ ] 3.3 Client deploys Temporal Worker listening on `{project_id}-tasks` queue
- [ ] 3.4 Worker executes locally, reports result via Temporal
- [ ] 3.5 Router polls Temporal for result and returns to LLM

### Phase 4 — CLI Agent (OpenClaw) (planned)

Lightweight CLI that turns any machine into a BiDi executor:

- [ ] 4.1 `pip install context-agent` — installs CLI
- [ ] 4.2 `context-agent connect` — opens BiDi stream, registers system tools
- [ ] 4.3 System tools: `run_bash`, `read_file`, `write_file`, `http_request`
- [ ] 4.4 Sandboxing: configurable allowed commands, paths, hosts
- [ ] 4.5 HITL mode: CLI prompts user for approval before execution

### Phase 5 — Enterprise Docker Agent (planned)

Pre-built Docker image for enterprise customers:

- [ ] 5.1 `context-agent` Docker image with minimal footprint
- [ ] 5.2 Configuration via env vars: `CONTEXTROUTER_URL`, `DATABASE_URL`, `PROJECT_ID`
- [ ] 5.3 Auto-registration of tools based on config
- [ ] 5.4 Health checks, metrics endpoint, structured logging
- [ ] 5.5 Documentation: "Deploy in your network in 5 minutes"

---

## 6. Relationship to Other ContextUnity Patterns

### vs. MCP (Model Context Protocol)

Anthropic's MCP standardizes tool descriptions but uses **unidirectional** server→client calls.
BiDi Binding goes further:
- **Bidirectional**: Router pushes Intents, project pushes results
- **Cloud-native**: gRPC + TLS + ContextToken auth (not JSON-RPC)
- **Integrated**: works with LangGraph, Temporal, Brain, Shield stack
- **Durable**: Temporal fallback for long tasks (MCP has no durability story)

### vs. Federated Edge Deployment

[Federated Edge](../router/done/high_federated_edge_deployment.md) envisions full Router
replicas at edge nodes. BiDi Binding is **lighter and more practical**:
- No need to deploy Router at edge — just a thin BiDi client
- Works today, not a multi-month deployment effort
- Achieves same data sovereignty goal with 10x less infrastructure

BiDi Binding can be seen as **Phase 0** of Federated Edge — the minimal viable version
that delivers 80% of the value.

### vs. Plugin Architecture

[Plugin Architecture](../router/high_plugin_architecture.md) focuses on extending Router's
capabilities with code that runs **inside** Router. BiDi Binding is the complement:
plugins run inside Router, BiDi tools run **outside** Router on the project's infrastructure.

---

## 7. Metrics

- [ ] DSN never leaves project process boundary
- [ ] Stream auto-reconnects within 30 seconds
- [ ] SQL execution latency via stream < 3s (p99)
- [ ] Direct psycopg fallback works when stream is down
- [ ] No new ports required
- [ ] Works through corporate firewalls (outbound-only connection)
- [ ] Temporal fallback handles tasks > 30s duration

---

## Related Plans

- `../../router/done/high_federated_edge_deployment.md` — broader vision; BiDi is Phase 0
- `../high_plugin_architecture.md` — complement: internal vs external tool execution
- `../../router/high_runtime_dispatcher_and_sandboxes.md` — sandbox for untrusted code; BiDi for trusted project code
- `../shield/high_secrets_vault_and_encryption.md` — Shield stores platform secrets, not client DSNs
- `../../../cu-projects/nszu/plans/high_grpc_sql_callback_and_saved_queries.md` — first implementor (Phase 1)
- `../router/done/dispatcher_agent_implementation.md` — dispatcher that uses tools created by tool_factory
