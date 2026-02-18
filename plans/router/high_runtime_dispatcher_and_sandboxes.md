# Runtime: Always-On Dispatcher & Ephemeral Sandboxes

> **Status**: 📋 Planning
> **Created**: 2026-02-18
> **Priority**: HIGH
> **Scope**: Router (Dispatcher, REST API, WebSocket), Worker (Sandboxes), Shield (HITL)
> **Blast Radius**: High (Router + Worker + Shield)
> **Depends on**: `router/cli_backends_integration.md`, `router/high_plugin_architecture.md`, `token-enforcement-plan.md`

---

## 0. Executive Summary

Transform ContextRouter's Dispatcher from a request-response agent into an **Always-On "Control Panel"** — a persistent intelligent process that:

1. **Maintains persistent state** via Redis (session envelope, preferences, context)
2. **Executes arbitrary tasks** through ephemeral sandboxes (Docker/Firecracker) managed by Worker+Temporal
3. **Guarantees execution** via Temporal durable execution (survives crashes, network outages)
4. **Enforces safety** via ContextShield HITL (Human-in-the-Loop) for destructive operations

This is the "Safe God-Mode" — combining the freedom of autonomous CLI agents with the reliability of enterprise orchestration.

---

## 1. Transport Layer: `contextrouter.net`

All dispatcher interactions flow through the unified transport domain:

| Endpoint | Protocol | Purpose |
|----------|----------|---------|
| `grpc.contextrouter.net:50051` | gRPC | Service-to-service dispatch (Brain, Worker, Shield, projects) |
| `api.contextrouter.net/v1` | REST/HTTP | External API, SaaS tenants, webhooks |
| `ws.contextrouter.net` | WebSocket | Real-time streaming (chat, voice sessions, live updates) |

### Service Auto-Discovery

All ContextUnity services discover Router via the transport domain:

```python
# In any service's config:
CONTEXTROUTER_GRPC_URL=grpc.contextrouter.net:50051
CONTEXTROUTER_API_URL=https://api.contextrouter.net/v1
CONTEXTROUTER_WS_URL=wss://ws.contextrouter.net
```

Projects (NSZU, Traverse, etc.) connect to the same endpoints with tenant-scoped tokens:

```python
# In project's .env:
CONTEXTROUTER_GRPC_URL=grpc.contextrouter.net:50051
CONTEXT_TENANT_ID=nszu
CONTEXT_API_KEY=ctx_nszu_...
```

---

## 2. Architecture

```
User ((You / Trigger)) ──► [Telegram / WebSocket / Web]
                                    │
                    ┌───────────────▼───────────────────────┐
                    │       ContextRouter: The Brain         │
                    │       grpc.contextrouter.net:50051     │
                    │       api.contextrouter.net/v1         │
                    │       ws.contextrouter.net              │
                    │                                        │
                    │  ┌────────────────────────────────┐   │
                    │  │  Alpha Dispatcher               │   │
                    │  │  LangGraph + Redis State         │   │
                    │  │                                  │   │
                    │  │  Tools:                          │   │
                    │  │  ├─ execute_in_sandbox()         │   │
                    │  │  ├─ deploy_infrastructure()      │   │
                    │  │  ├─ search_brain()               │   │
                    │  │  ├─ manage_pipelines()           │   │
                    │  │  └─ [dynamic tool registry]      │   │
                    │  └────────────────────────────────┘   │
                    └──────────────┬────────────────────────┘
                                   │
                    ┌──────────────▼────────────────────────┐
                    │     ContextShield: The Bouncer          │
                    │                                         │
                    │  ToolRisk Classification:                │
                    │  ├─ SAFE      → auto-execute            │
                    │  ├─ MODERATE  → log + execute            │
                    │  └─ CONFIRM   → pause + Telegram/UI ask  │
                    └──────────────┬────────────────────────┘
                                   │
                    ┌──────────────▼────────────────────────┐
                    │     ContextWorker: The Hands             │
                    │                                         │
                    │  Temporal Orchestrator                    │
                    │  ├─ RunSandboxWorkflow                   │
                    │  │   ├─ provision_sandbox()              │
                    │  │   ├─ execute_command()                │
                    │  │   ├─ collect_artifacts()              │
                    │  │   └─ destroy_sandbox()                │
                    │  │                                       │
                    │  ├─ DeployInfrastructureWorkflow          │
                    │  │   ├─ pulumi_preview()                 │
                    │  │   ├─ await_human_approval()           │
                    │  │   ├─ pulumi_up()                      │
                    │  │   └─ health_check()                   │
                    │  │                                       │
                    │  └─ LongRunningTaskWorkflow               │
                    │       ├─ scrape_urls()                   │
                    │       ├─ process_batch()                 │
                    │       └─ report_results()                │
                    └──────────────────────────────────────┘
```

---

## 3. Tool Risk Classification (ContextShield HITL)

### 3.1 Risk Levels

```python
# contextshield/tools/risk.py
from enum import Enum

class ToolRisk(str, Enum):
    """Risk classification for dispatcher tools."""

    SAFE = "safe"           # Auto-execute: search, read, query
    MODERATE = "moderate"   # Log + execute: file write, API call
    CONFIRM = "confirm"     # Pause + ask human: deploy, delete, financial

# Default risk mappings
TOOL_RISK_MAP: dict[str, ToolRisk] = {
    # SAFE — read-only, no side effects
    "search_brain": ToolRisk.SAFE,
    "recall_facts": ToolRisk.SAFE,
    "get_service_status": ToolRisk.SAFE,
    "list_services": ToolRisk.SAFE,
    "search_docs": ToolRisk.SAFE,

    # MODERATE — writes, but reversible
    "execute_in_sandbox": ToolRisk.MODERATE,
    "remember_fact": ToolRisk.MODERATE,
    "create_file": ToolRisk.MODERATE,
    "send_email": ToolRisk.MODERATE,

    # CONFIRM — destructive or costly
    "deploy_infrastructure": ToolRisk.CONFIRM,
    "pulumi_destroy": ToolRisk.CONFIRM,
    "delete_data": ToolRisk.CONFIRM,
    "rotate_secret": ToolRisk.CONFIRM,
    "execute_sql_write": ToolRisk.CONFIRM,
}
```

### 3.2 HITL Flow

```python
# contextshield/tools/hitl.py
"""Human-in-the-Loop approval for high-risk tool calls."""

import asyncio
from contextcore import ContextUnit

class HITLManager:
    """Manages approval requests for CONFIRM-level tools."""

    async def request_approval(
        self,
        tool_name: str,
        tool_args: dict,
        context: ContextUnit,
        timeout_seconds: int = 300,
    ) -> bool:
        """Request human approval via configured channel.

        Channels (in priority order):
        1. Telegram bot (if TELEGRAM_HITL_CHAT_ID configured)
        2. WebSocket push to ContextView via ws.contextrouter.net
        3. Redis pubsub (for CLI listeners)

        Returns True if approved, False if denied or timed out.
        """
        approval_id = str(uuid.uuid4())

        # Format message
        message = self._format_approval_request(tool_name, tool_args, context)

        # Send to all configured channels
        await self._send_telegram(approval_id, message)
        await self._send_websocket(approval_id, message)

        # Wait for response
        return await self._wait_for_response(approval_id, timeout_seconds)
```

### 3.3 Shield Guard Node Integration

The existing Shield guard node in ContextRouter already inspects tool calls.
Extend it with risk classification:

```python
# contextrouter/cortex/graphs/dispatcher_agent/nodes.py
async def shield_guard(state: DispatcherState) -> DispatcherState:
    """Guard node: classify tool risk and handle HITL if needed."""
    tool_call = state.pending_tool_call

    risk = TOOL_RISK_MAP.get(tool_call.name, ToolRisk.MODERATE)

    if risk == ToolRisk.SAFE:
        return state  # proceed immediately

    if risk == ToolRisk.MODERATE:
        logger.info("Tool %s classified as MODERATE — logging and proceeding", tool_call.name)
        # Log to audit trail
        await _audit_log(tool_call, risk)
        return state

    if risk == ToolRisk.CONFIRM:
        logger.warning("Tool %s requires HUMAN APPROVAL", tool_call.name)
        approved = await hitl_manager.request_approval(
            tool_name=tool_call.name,
            tool_args=tool_call.args,
            context=state.context_unit,
        )
        if not approved:
            state.messages.append(
                AIMessage(content=f"⛔ Tool '{tool_call.name}' was denied by human operator.")
            )
            return state  # skip execution

    return state  # proceed with execution
```

---

## 4. Ephemeral Sandboxes (Worker Activity)

### 4.1 Core Activity: `run_isolated_sandbox`

The single most important new Temporal activity. Everything else builds on this.

```python
# contextworker/activities/sandbox.py
"""Ephemeral sandbox execution — the secure bridge to CLI/code freedom."""

import asyncio
import docker
import tempfile
import logging
from temporalio import activity
from contextcore import ContextUnit

logger = logging.getLogger(__name__)

@activity.defn
async def run_isolated_sandbox(
    code: str,
    language: str = "python",
    timeout_seconds: int = 300,
    memory_limit: str = "512m",
    network_enabled: bool = False,
    env_vars: dict[str, str] | None = None,
    files: dict[str, str] | None = None,
    trace_id: str = "",
) -> dict:
    """Execute code in an ephemeral Docker container.

    The container:
    - Has NO access to host filesystem (bind mounts explicitly whitelisted)
    - Has NO access to host network (unless network_enabled=True)
    - Has memory and CPU limits
    - Is DESTROYED after execution (win or fail)
    - Returns stdout, stderr, exit_code, and any output files

    Args:
        code: Code to execute (python, bash, etc.)
        language: Language runtime (python, node, bash)
        timeout_seconds: Maximum execution time
        memory_limit: Docker memory limit (e.g., "512m", "1g")
        network_enabled: Allow outbound network access
        env_vars: Environment variables for the container
        files: Files to inject into container {path: content}
        trace_id: ContextUnit trace_id for provenance

    Returns:
        {"stdout": str, "stderr": str, "exit_code": int, "files": dict}
    """
    client = docker.from_env()

    # Image selection
    images = {
        "python": "python:3.13-slim",
        "node": "node:22-slim",
        "bash": "alpine:3.19",
    }
    image = images.get(language, "python:3.13-slim")

    # Write code to temp file
    with tempfile.NamedTemporaryFile(mode="w", suffix=_get_extension(language), delete=False) as f:
        f.write(code)
        code_path = f.name

    try:
        # Create and run container
        container = client.containers.run(
            image=image,
            command=_get_command(language, "/workspace/script" + _get_extension(language)),
            volumes={code_path: {"bind": f"/workspace/script{_get_extension(language)}", "mode": "ro"}},
            environment=env_vars or {},
            mem_limit=memory_limit,
            cpu_period=100000,
            cpu_quota=50000,  # 50% of one CPU
            network_mode="none" if not network_enabled else "bridge",
            detach=True,
            remove=False,  # We remove manually after collecting output
        )

        # Wait for completion with timeout
        result = container.wait(timeout=timeout_seconds)
        stdout = container.logs(stdout=True, stderr=False).decode()
        stderr = container.logs(stdout=False, stderr=True).decode()

        return {
            "stdout": stdout,
            "stderr": stderr,
            "exit_code": result.get("StatusCode", -1),
            "trace_id": trace_id,
            "language": language,
        }

    except docker.errors.ContainerError as e:
        return {
            "stdout": "",
            "stderr": str(e),
            "exit_code": -1,
            "trace_id": trace_id,
        }
    finally:
        # ALWAYS destroy container
        try:
            container.remove(force=True)
        except Exception:
            pass


def _get_extension(language: str) -> str:
    return {"python": ".py", "node": ".js", "bash": ".sh"}.get(language, ".py")


def _get_command(language: str, script_path: str) -> str:
    return {"python": f"python {script_path}", "node": f"node {script_path}", "bash": f"sh {script_path}"}.get(language, f"python {script_path}")
```

### 4.2 Temporal Workflow: `RunSandboxWorkflow`

```python
# contextworker/workflows/sandbox.py
"""Durable sandbox execution workflow."""

from temporalio import workflow
from datetime import timedelta

@workflow.defn
class RunSandboxWorkflow:
    """Execute code in sandbox with durable guarantees.

    If the Worker crashes mid-execution:
    - Temporal retries the activity
    - The container is re-created
    - The caller gets the result eventually (not lost)
    """

    @workflow.run
    async def run(
        self,
        code: str,
        language: str = "python",
        timeout_seconds: int = 300,
        network_enabled: bool = False,
        env_vars: dict | None = None,
    ) -> dict:
        result = await workflow.execute_activity(
            "run_isolated_sandbox",
            args=[code, language, timeout_seconds, "512m", network_enabled, env_vars],
            start_to_close_timeout=timedelta(seconds=timeout_seconds + 60),
            retry_policy=RetryPolicy(
                maximum_attempts=2,
                backoff_coefficient=2.0,
            ),
        )
        return result
```

### 4.3 Router Tool: `execute_in_sandbox`

```python
# contextrouter/modules/tools/sandbox_tools.py
"""Sandbox execution as a Dispatcher tool."""

from langchain_core.tools import tool
from contextcore import WorkerClient

@tool
async def execute_in_sandbox(
    code: str,
    language: str = "python",
    timeout: int = 60,
    network: bool = False,
) -> str:
    """Execute code in an isolated Docker sandbox via ContextWorker.

    The code runs in a disposable container with no access to host systems.
    Perfect for: data processing, web scraping, code generation testing,
    system diagnostics, and any untrusted code execution.

    Args:
        code: The code to execute
        language: python, node, or bash (default: python)
        timeout: Maximum execution time in seconds (default: 60)
        network: Allow network access (default: False for safety)

    Returns:
        Combined stdout/stderr output from the sandbox
    """
    worker = WorkerClient()
    result = await worker.execute_workflow(
        "RunSandboxWorkflow",
        args={
            "code": code,
            "language": language,
            "timeout_seconds": timeout,
            "network_enabled": network,
        },
    )

    output = result.get("stdout", "")
    errors = result.get("stderr", "")
    exit_code = result.get("exit_code", -1)

    if exit_code != 0:
        return f"[EXIT CODE: {exit_code}]\n\nSTDOUT:\n{output}\n\nSTDERR:\n{errors}"
    return output
```

---

## 5. Persistent Dispatcher State (Redis)

### 5.1 Alpha Dispatcher Session

The dispatcher maintains persistent state across conversations:

```python
# contextrouter/cortex/runners/session.py
class DispatcherSession:
    """Persistent dispatcher session stored in Redis.

    Survives service restarts. Provides continuous context for
    the always-on dispatcher.
    """

    def __init__(self, session_id: str, redis_url: str):
        self._session_id = session_id
        self._key = f"contextunity:dispatcher:{session_id}"

    async def get_state(self) -> dict:
        """Load session state (preferences, history summary, active tasks)."""
        ...

    async def save_state(self, state: dict) -> None:
        """Persist session state with TTL (default: 24h, extendable)."""
        ...

    async def get_active_tasks(self) -> list[dict]:
        """List Temporal workflow IDs started by this session."""
        ...

    async def register_task(self, workflow_id: str, description: str) -> None:
        """Track a running Temporal workflow."""
        ...
```

### 5.2 Triggering Mechanisms

| Trigger | Channel | Endpoint | Implementation |
|---------|---------|----------|----------------|
| **Telegram** | Bot webhook | — | Existing `dispatch()` via Telegram handler |
| **WebSocket** | Browser/CLI | `wss://ws.contextrouter.net` | Existing WebSocket in Router |
| **HTTP API** | REST clients | `POST api.contextrouter.net/v1/dispatch` | New REST endpoint |
| **gRPC** | Services | `grpc.contextrouter.net:50051` | Existing `DispatcherService.Dispatch` |
| **Temporal Signal** | Worker callback | — | Workflow completes → signal dispatcher |
| **Schedule** | Cron-like | — | Temporal Schedule triggers dispatcher with predefined prompt |

---

## 6. Implementation Roadmap

### Phase 1: Sandbox Activity (3 days)

- [ ] 1.1 Create `contextworker/activities/sandbox.py` — `run_isolated_sandbox` activity
- [ ] 1.2 Create `contextworker/workflows/sandbox.py` — `RunSandboxWorkflow`
- [ ] 1.3 Register workflow in Worker startup
- [ ] 1.4 Test: execute Python code in sandbox, verify isolation
- [ ] 1.5 Test: timeout enforcement
- [ ] 1.6 Test: network isolation (default off)
- Files: `contextworker/activities/sandbox.py`, `contextworker/workflows/sandbox.py`
- Risk: **Medium** — Docker-in-Docker may need DinD or socket forwarding in LXC

### Phase 2: Dispatcher Tool Integration (2 days)

- [ ] 2.1 Create `contextrouter/modules/tools/sandbox_tools.py`
- [ ] 2.2 Register `execute_in_sandbox` in `discover_all_tools()`
- [ ] 2.3 Add `WorkerClient.execute_workflow()` to ContextCore SDK
- [ ] 2.4 Test: Dispatcher can call sandbox via chat
- Depends on: Phase 1

### Phase 3: ToolRisk HITL (2 days)

- [ ] 3.1 Create `contextshield/tools/risk.py` — ToolRisk enum + registry
- [ ] 3.2 Create `contextshield/tools/hitl.py` — HITLManager (Telegram first)
- [ ] 3.3 Integrate risk classification into Shield guard node
- [ ] 3.4 Test: CONFIRM tool pauses execution, sends Telegram, resumes on approval
- Depends on: Phase 2

### Phase 4: Persistent Session (2 days)

- [ ] 4.1 Create `contextrouter/cortex/runners/session.py` — DispatcherSession
- [ ] 4.2 Wire session into dispatcher graph state checkpoint
- [ ] 4.3 Add task tracking (active Temporal workflows per session)
- [ ] 4.4 Add session restoration on Router restart
- Depends on: Phases 1–3

### Phase 5: Multi-Trigger (3 days)

- [ ] 5.1 REST API endpoint (`POST api.contextrouter.net/v1/dispatch`)
- [ ] 5.2 Temporal Signal trigger (workflow completion callback)
- [ ] 5.3 Scheduled dispatches via Temporal Schedules
- [ ] 5.4 End-to-end test: schedule → dispatch → sandbox → result → notification
- Depends on: Phase 4

---

## Risks & Mitigations

| Risk | Probability | Impact | Mitigation |
|------|------------|--------|------------|
| Docker socket unavailable in LXC | High | Critical | Use Firecracker microVM or DinD sidecar |
| Sandbox container escape | Low | Critical | Read-only rootfs, no capabilities, seccomp profile |
| HITL approval latency blocks dispatcher | Medium | Medium | Configurable timeout, fallback to deny |
| Redis session data loss | Low | High | Redis persistence (AOF), graceful degradation |
| Runaway sandbox (memory/CPU) | Medium | Medium | Docker resource limits enforced at container level |

## Success Criteria

- [ ] `execute_in_sandbox("print('hello')")` returns "hello" via Dispatcher chat
- [ ] Sandbox has no host filesystem access (verified by pentester)
- [ ] `pulumi_destroy` tool triggers Telegram approval before execution
- [ ] Dispatcher session survives Router restart (state in Redis)
- [ ] Long-running sandbox task (10min+) completes reliably via Temporal
- [ ] Denied HITL request stops tool execution and informs the user
