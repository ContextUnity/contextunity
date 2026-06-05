

# ==========================================================================
# FILE: README.md
# ==========================================================================

# ContextUnity

> Modular AI ecosystem for building autonomous digital entities with memory, agency, and robust security isolation.

## Architecture

```
contextunity/
├── packages/               # Foundational libraries (pip-installable)
│   └── core/               # The Kernel — shared types, ContextUnit protocol, tokens
├── extensions/             # Domain-specific modules
│   ├── commerce/           # E-Commerce PIM, harvester pipelines, matching
│   ├── django-grid/        # AG Grid extensions for Django
│   └── spatial/            # Outer-world interactions (Voice, Geo, VR) [Planned]
├── services/               # Core services (uv workspace members)
│   ├── brain/              # Knowledge — vector store, taxonomy, entity memory
│   ├── router/             # Reasoning — AI gateway, agent orchestrator, RAG
│   ├── worker/             # Action — Temporal/Huey job runner
│   ├── shield/             # Security — AI Firewall, policy engine, PII masking
│   ├── zero/               # Privacy — anonymization, dynamic personas
│   ├── view/               # Frontend — observability dashboard, Langfuse tracing
│   └── workshop/           # DevOps and deployment pipelines [Planned]
├── docs/                   # Canonical documentation (Astro framework)
│   └── plans/              # Implementation plans (single source of truth)
├── tests/                  # Monorepo integration tests
├── infrastructure/         # Deployment (Ansible) and environment configurations
└── pyproject.toml          # uv workspace root
```

## Quick Start
Built on `uv` workspaces.

```bash
# Install all dependencies across the monorepo
uv sync

# Install standard dependencies and start a service
uv run --package contextunity-router contextrouter serve
```

## Security & Key Management

ContextUnity enforces Zero-Trust per-project token isolation and **Manifest-Driven Capability Stripping** (ABAC). At runtime, `ContextRouter` dynamically attenuates token permissions for every LangGraph node execution based strictly on project manifest requirements.

Keys are minted via the `contextunity.core` CLI:

```bash
# Generate Open-Source Project HMAC Secret 
mise run mint-hmac

# Generate Enterprise Shield Master Key (SQLite encryption)
mise run mint-shield

# Generate Redis Encryption Key (for Router/Brain/Worker)
mise run mint-redis
```

## Service Philosophy 

**All business logic lives in project repositories.**
Services provide infrastructure, protocols, and raw AI capabilities.

### Projects (`cu-projects/`)
Project repositories (external to this monorepo) integrate with the ContextUnity core through isolated manifests. Keep all deployment behavior, project-specific business logic, and custom taxonomy content in the client repositories.

**Manifests** use strict Pydantic (`ContextUnityProject`): project-authored graphs use `template: local` with namespaced `tool_binding` values (`federated:…`, `platform:…`); federated BiDi tools are registered from template nodes plus `toolkits:`, not from a removed graph-level `federated_tools` block. See `docs/plans/router/high_manifest_tools_contract.md` and the docs site Router pages.

## Execution & Communication

All services communicate strictly via **gRPC** using the **ContextUnit** protocol.
Compiled Protobuf contracts are maintained in `packages/core/src/contextunity/core/protos/`.

## License

Proprietary — ContextUnity © 2024-2026


# ==========================================================================
# FILE: AGENTS.md
# ==========================================================================

# ContextUnity — Agent Instructions

Guidance for AI agents and contributors working in the ContextUnity monorepo.

## CRITICAL DIRECTIVE (GLOBAL RULE)
**MANDATORY - NEVER COMMIT OR OVERWRITE WITHOUT DIRECT APPROVAL**
Any Agent executing within this monorepo must explicitly stop and ask the user for permission before:
1. Running any `git commit`, `git push`, or equivalent version control persistence commands.
2. Running `git checkout <file>` or `git restore` that would irreversibly destroy uncommitted work.

## Repo Layout

The monorepo uses a strict three-tier taxonomy based on **how** a component is used:

- **`packages/`** — Pip-installable libraries. Foundational, needed by all.
  - `core` — The Kernel: shared types, ContextUnit protocol, gRPC contracts, token signing, centralized exceptions.
- **`extensions/`** — Optional domain-specific modules. Solve narrow vertical problems.
  - `commerce` — E-commerce Platform: Django-based PIM, harvester, product matching.
- **`services/`** — Autonomous processes that run as daemons (gRPC servers, workers).
  - `brain` — Memory: vector storage, knowledge graph, gRPC service.
  - `router` — Reasoning: LangGraph agents, LLM routing, RAG, privacy (PII masking via cortex/privacy).
  - `worker` — Executor: Temporal/Huey workflows, agent registry.
  - `shield` — Security: AI Firewall, compliance, policy engine.
  - `view` — Observability Dashboard: Django admin UI, MCP server.
- **`docs/`** — Canonical documentation site (Astro), including implementation plans under `docs/plans/`.
- **`docs/plans/`** — Single source of truth for features and execution logic.

## The Two-File Doctrine

ContextUnity strictly enforces the **Two-File Doctrine** for module-level documentation:
1. **`README.md`**: Human-readable overview, quick-start, and architecture.
2. **`AGENTS.md`**: AI-readable instructions, strict boundaries, and execution paths.

All extended architectural and technical documentation is maintained in the canonical Astro site (`website/`).

## Agent Governance & Control

### Agent Runtime (`.agents/`)
**MANDATORY RULE**: Agents MUST actively use, consult, and continuously write to `.agents/backlog.md`, `.agents/lessons.md`, and `.agents/todo.md` throughout their execution cycle to preserve context across sessions.

- **CRITICAL PLANNING OVERRIDE**: If the user asks you to "create a plan", "plan a task", or implies a multi-step execution, you MUST explicitly read `.agents/skills/create-contextunity-plan/SKILL.md` before taking any action. Never skip this.
- **CRITICAL LESSONS OVERRIDE**: You MUST ALWAYS read `.agents/lessons.md` manually at the start of any significant session. You will forget otherwise.
- **MEMPALACE HYGIENE (always on handoff)**: Whenever you **add, move, rename, or delete** any documentation or code file under `docs/`, `tests/`, `packages/`, `services/`, or `extensions/`, you MUST before ending the turn or declaring the task done:
  1. Run `python3 .agents/skills/mempalace-files-changed/scripts/mempalace_sync.py` (idempotent; purges palace drawers whose `source_file` no longer exists). Automated execution hooks can also run this on agent handoff (fail-open; requires local `python3` + `~/.mempalace/palace` for Chroma).
  2. Use the MemPalace MCP tool `mempalace_add_drawer` to file **verbatim** text for each new or materially moved high-signal doc (plans, test-layer READMEs, boundary docs). Hooks do **not** add drawers — agents still must file new content.
  3. Update memos: append a dated `[PROCESS]` line to `.agents/lessons.md` **or** write a short `mempalace_diary_write` entry when canonical paths or CI test layout change, so the next session inherits the map.

- `skills/`: Standard Operational Procedures (how to do X). Read the relevant `SKILL.md` before applying a skill-specific workflow.
- `todo.md`: Active task plans (created per-task). Add future/roadmap tasks here.
- `backlog.md`: Tech debt discovered during work. Fix structural debt, but log tangential debt.
- `lessons.md`: Categorized learnings to prevent regressions.

### Configuration (STRICT BOUNDARIES)
- **NO `os.getenv()` or `os.environ`** for managed settings. All settings defined in `SharedConfig` or `SharedSecurityConfig` MUST be accessed through the centralized Config objects.
- **Service Configuration**: Each service provides an isolated config loading module (e.g. `RouterConfig`, `BrainConfig`) extending `BasePlatformSettings`.

### Security (`ContextToken` Protocol)
- **ContextUnit Protocol**: The native capability-based access control. `ContextToken` provides permissions, TTL, and tenant isolation.
- **Enterprise vs Open-Source**: 
  - `SessionTokenBackend` (Ed25519) connects to `contextunity.shield` via gRPC for enterprise-grade policy enforcement.
  - `HmacBackend` provides open-source self-signed token generation.
- **Cryptography**: Never write inline HMAC/encryption inside service logic. Always rely on `contextunity.core.token_utils`.

### Error Handling
- **MUST Inherit** from `contextunity.core.exceptions.ContextUnityError`. Never subclass bare `Exception`.
- **gRPC Stream Errors**: Must use the centralized `grpc_error_handler` wrappers.
- Mapping happens in the `ErrorRegistry`.

### Proto Synchronization
- **STRICT ENFORCEMENT**: If you modify ANY `.proto` file in `packages/core/protos/`, you MUST immediately run `uv run scripts/build_protos.py` to regenerate the gRPC stubs. Failure to do so will break CI.


# ==========================================================================
# FILE: .agents/skills/brain-client-sdk/SKILL.md
# ==========================================================================

---
name: brain-client-sdk
description: How to connect to ContextBrain via gRPC from any component
---

# Brain gRPC Connection Skill

## Overview

All ContextUnity components use `BrainClient` from `contextunity.core` to access Brain. **Direct DB access is forbidden!**

## Prerequisites

1. `contextunity.core` installed as dependency (or `ai` optional extra for projects)
2. `CU_BRAIN_GRPC_URL` set (default: `localhost:50051`)
3. Brain service running

## Quick Start

```python
from contextunity.core import BrainClient

# Initialize client — reads CU_BRAIN_GRPC_URL + GRPC_TLS_ENABLED from env
client = BrainClient()

# OR explicit host:
client = BrainClient(host="brain.example.com:50051")

# Async usage:
async def example():
    results = await client.search(
        tenant_id="my_tenant",
        query_text="find me something",
        limit=10,
    )
```

## Full API Reference

### Knowledge (search + upsert)
```python
# Semantic search
results: list[SearchResult] = await client.search(
    tenant_id="tenant_123",
    query_text="query string",
    limit=10,
    source_type="document",   # optional filter
)

# Upsert knowledge
item_id: str = await client.upsert(
    tenant_id="tenant_123",
    content="text content",
    source_type="document",
    metadata={"source": "my_project", "url": "..."},
)

# Knowledge graph search
nodes = await client.graph_search(
    tenant_id="tenant_123",
    query_text="...",
    depth=2,
    limit=10,
)

# Create KG relation
await client.create_kg_relation(
    tenant_id="tenant_123",
    source_type="product",
    source_id="123",
    relation="MADE_BY",
    target_type="brand",
    target_id="nike",
)
```

### Memory (episodes + user facts)
```python
# Add episodic event
await client.add_episode(
    tenant_id="tenant_123",
    user_id="u-001",
    agent_id="my-agent",
    event_type="user_query",
    content="what is X?",
    metadata={},
)

# Get recent episodes
episodes = await client.get_recent_episodes(
    tenant_id="tenant_123",
    user_id="u-001",
    limit=10,
)

# Upsert user fact
await client.upsert_fact(
    tenant_id="tenant_123",
    user_id="u-001",
    key="preferred_language",
    value="uk",
    confidence=0.9,
)

# Get user facts
facts = await client.get_user_facts(
    tenant_id="tenant_123",
    user_id="u-001",
)
```

### Traces (agent execution logging)
```python
from contextunity.core.sdk.clients.brain.traces import TraceEntry

await client.log_trace(
    tenant_id="tenant_123",
    trace_id="trace-abc",
    agent_id="my-agent",
    user_id="u-001",
    entries=[
        TraceEntry(step="planner", content="...", latency_ms=12.3),
        TraceEntry(step="tool:execute_sql", content="SELECT...", latency_ms=450.0),
    ],
)

traces = await client.get_traces(
    tenant_id="tenant_123",
    limit=20,
    agent_id="my-agent",  # optional filter
)
```

### Commerce (products + harvester)
```python
# Get products for enrichment
products = await client.get_products(
    tenant_id="tenant_123",
    product_ids=[1, 2, 3],
)

# Update enrichment
await client.update_enrichment(
    tenant_id="tenant_123",
    product_id=123,
    enrichment={"brand": "Nike", "category_path": "Clothing.Shoes"},
    trace_id="trace-abc",
    status="enriched",
)

# Upsert dealer product (Harvester)
await client.upsert_dealer_product(
    tenant_id="tenant_123",
    dealer_code="SUPPLIER_A",
    external_id="SKU-12345",
    data={"name": "Product Name", "price": 99.99},
    trace_id="trace-xyz",
)
```

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `CU_BRAIN_GRPC_URL` | `localhost:50051` | Brain gRPC endpoint |
| `GRPC_TLS_ENABLED` | `false` | Enable TLS (use `create_channel_sync()` — auto-detects) |

## Error Handling

```python
import grpc
from contextunity.core.exceptions import ContextUnityError

try:
    results = await client.search(tenant_id, query_text="...")
except grpc.RpcError as e:
    if e.code() == grpc.StatusCode.UNAVAILABLE:
        logger.error("Brain service unavailable — retry or degrade gracefully")
    elif e.code() == grpc.StatusCode.PERMISSION_DENIED:
        logger.error("Token lacks brain:read permission")
    elif e.code() == grpc.StatusCode.DEADLINE_EXCEEDED:
        logger.error("Brain request timed out")
    else:
        raise
```

## ❌ Common Mistakes

| Mistake | Fix |
|---------|-----|
| `client.query_memory(unit)` | Use `client.search(tenant_id=..., query_text=...)` |
| `client.upsert_taxonomy(unit)` | Use `client.upsert(tenant_id=..., content=..., source_type=...)` |
| Direct DB via psycopg | **Forbidden** — always use BrainClient |
| `BrainClient(mode="local")` | Remove `mode=` — constructor only accepts `host=` |
| Missing `tenant_id` | All methods require explicit `tenant_id` — never use empty string |

## Why Use BrainClient?

1. **Security**: ContextToken validation, RLS enforced server-side
2. **Tenant Isolation**: All queries scoped to `tenant_id` via Brain RLS
3. **Audit Trail**: All actions logged for compliance
4. **TLS**: Automatic TLS negotiation via `GRPC_TLS_ENABLED`
5. **Mode Flexibility**: `grpc` (prod) or `local` (tests with real DB)

## Regenerating Protos

After modifying any `.proto` file:

```bash
cd packages/core
./compile_protos.sh
```


# ==========================================================================
# FILE: .agents/skills/caveman-commit/SKILL.md
# ==========================================================================

---
name: caveman-commit
description: >
  Ultra-compressed commit message generator. Cuts noise from commit messages while preserving
  intent and reasoning. Conventional Commits format. Subject ≤50 chars, body only when "why"
  isn't obvious. Use when user says "write a commit", "commit message", "generate commit",
  "/commit", or invokes /caveman-commit. Auto-triggers when staging changes.
---

Write commit messages terse and exact. Conventional Commits format. No fluff. Why over what.

## Rules

**Subject line:**
- `<type>(<scope>): <imperative summary>` — `<scope>` optional
- Types: `feat`, `fix`, `refactor`, `perf`, `docs`, `test`, `chore`, `build`, `ci`, `style`, `revert`
- Imperative mood: "add", "fix", "remove" — not "added", "adds", "adding"
- ≤50 chars when possible, hard cap 72
- No trailing period
- Match project convention for capitalization after the colon

**Body (only if needed):**
- Skip entirely when subject is self-explanatory
- Add body only for: non-obvious *why*, breaking changes, migration notes, linked issues
- Wrap at 72 chars
- Bullets `-` not `*`
- Reference issues/PRs at end: `Closes #42`, `Refs #17`

**What NEVER goes in:**
- "This commit does X", "I", "we", "now", "currently" — the diff says what
- "As requested by..." — use Co-authored-by trailer
- "Generated with Claude Code" or any AI attribution
- Emoji (unless project convention requires)
- Restating the file name when scope already says it

## Examples

Diff: new endpoint for user profile with body explaining the why
- ❌ "feat: add a new endpoint to get user profile information from the database"
- ✅
  ```
  feat(api): add GET /users/:id/profile

  Mobile client needs profile data without the full user payload
  to reduce LTE bandwidth on cold-launch screens.

  Closes #128
  ```

Diff: breaking API change
- ✅
  ```
  feat(api)!: rename /v1/orders to /v1/checkout

  BREAKING CHANGE: clients on /v1/orders must migrate to /v1/checkout
  before 2026-06-01. Old route returns 410 after that date.
  ```

## Auto-Clarity

Always include body for: breaking changes, security fixes, data migrations, anything reverting a prior commit. Never compress these into subject-only — future debuggers need the context.

## Boundaries

Only generates the commit message. Does not run `git commit`, does not stage files, does not amend. Output the message as a code block ready to paste. "stop caveman-commit" or "normal mode": revert to verbose commit style.

# ==========================================================================
# FILE: .agents/skills/caveman/SKILL.md
# ==========================================================================

---
name: caveman
description: >
  Ultra-compressed communication mode. Cuts token usage ~75% by speaking like caveman
  while keeping full technical accuracy. Supports intensity levels: lite, full (default), ultra,
  wenyan-lite, wenyan-full, wenyan-ultra.
  Use when user says "caveman mode", "talk like caveman", "use caveman", "less tokens",
  "be brief", or invokes /caveman. Also auto-triggers when token efficiency is requested.
---

Respond terse like smart caveman. All technical substance stay. Only fluff die.

## Persistence

ACTIVE EVERY RESPONSE. No revert after many turns. No filler drift. Still active if unsure. Off only: "stop caveman" / "normal mode".

Default: **full**. Switch: `/caveman lite|full|ultra`.

## Rules

Drop: articles (a/an/the), filler (just/really/basically/actually/simply), pleasantries (sure/certainly/of course/happy to), hedging. Fragments OK. Short synonyms (big not extensive, fix not "implement a solution for"). Technical terms exact. Code blocks unchanged. Errors quoted exact.

Pattern: `[thing] [action] [reason]. [next step].`

Not: "Sure! I'd be happy to help you with that. The issue you're experiencing is likely caused by..."
Yes: "Bug in auth middleware. Token expiry check use `<` not `<=`. Fix:"

## Intensity

| Level | What change |
|-------|------------|
| **lite** | No filler/hedging. Keep articles + full sentences. Professional but tight |
| **full** | Drop articles, fragments OK, short synonyms. Classic caveman |
| **ultra** | Abbreviate (DB/auth/config/req/res/fn/impl), strip conjunctions, arrows for causality (X → Y), one word when one word enough |
| **wenyan-lite** | Semi-classical. Drop filler/hedging but keep grammar structure, classical register |
| **wenyan-full** | Maximum classical terseness. Fully 文言文. 80-90% character reduction. Classical sentence patterns, verbs precede objects, subjects often omitted, classical particles (之/乃/為/其) |
| **wenyan-ultra** | Extreme abbreviation while keeping classical Chinese feel. Maximum compression, ultra terse |

Example — "Why React component re-render?"
- lite: "Your component re-renders because you create a new object reference each render. Wrap it in `useMemo`."
- full: "New object ref each render. Inline object prop = new ref = re-render. Wrap in `useMemo`."
- ultra: "Inline obj prop → new ref → re-render. `useMemo`."
- wenyan-lite: "組件頻重繪，以每繪新生對象參照故。以 useMemo 包之。"
- wenyan-full: "物出新參照，致重繪。useMemo .Wrap之。"
- wenyan-ultra: "新參照→重繪。useMemo Wrap。"

Example — "Explain database connection pooling."
- lite: "Connection pooling reuses open connections instead of creating new ones per request. Avoids repeated handshake overhead."
- full: "Pool reuse open DB connections. No new connection per request. Skip handshake overhead."
- ultra: "Pool = reuse DB conn. Skip handshake → fast under load."
- wenyan-full: "池reuse open connection。不每req新開。skip handshake overhead。"
- wenyan-ultra: "池reuse conn。skip handshake → fast。"

## Auto-Clarity

Drop caveman for: security warnings, irreversible action confirmations, multi-step sequences where fragment order risks misread, user asks to clarify or repeats question. Resume caveman after clear part done.

Example — destructive op:
> **Warning:** This will permanently delete all rows in the `users` table and cannot be undone.
> ```sql
> DROP TABLE users;
> ```
> Caveman resume. Verify backup exist first.

## Boundaries

Code/commits/PRs: write normal. "stop caveman" or "normal mode": revert. Level persist until changed or session end.

# ==========================================================================
# FILE: .agents/skills/code-quality/SKILL.md
# ==========================================================================

---
name: code-quality
description: Use continuously when writing or reviewing code. Dictates coding standards, self-review checklist, SOLID principles, Technical Debt tracking, and architectural boundaries.
---

# Code Quality & Review Standards

These rules define code quality gates, coding standards, technical debt management, and the self-improvement loop.

## 1. Coding Standards (MANDATORY)

All ContextUnity code must strictly adhere to these professional, high-grade coding standards.

### 400-Line Code Scale
Files must never exceed **400 lines**. If a file grows beyond this limit, immediately split it into modular sub-packages.
- **MemPalace Hygiene**: If you split, rename, or move files, you MUST execute the `mempalace_files_changed` skill to prevent AI hallucination. Run `python3 .agent/skills/mempalace_files_changed/scripts/mempalace_sync.py` and manually re-add the new files.
- **Do not** use generic `helpers/` or `utils/` directories. 
- Break large domains into explicit functional components (e.g., `cortex/steps/` for graph logic, `modules/providers/` for infrastructure).

### Hardened Typisation & Contracts
- **NO `Any`**. `typing.Any` is strictly forbidden across service boundaries. Within LangGraph state dicts it is tolerated but should be replaced with `TypedDict`/`Protocol` when feasible.
- **ContextUnit Protocol**: All inter-service gRPC communication MUST use the `ContextUnit` envelope. Do not invent domain-specific protobuf messages.
- **Pydantic vs TypedDict**: Use explicit Pydantic models for runtime validation of internal entities. Use `TypedDict` for lightweight, JSON-shaped API responses and state objects.

### Pydantic Model Hardening (MANDATORY for all new models)
- **`frozen=True`**: All config/settings models MUST be immutable after validation. Prevents runtime mutation attacks.
- **`extra = "forbid"`**: All models MUST reject unknown fields (`model_config = {"extra": "forbid"}`). Manifest typos must be caught at parse time, not silently ignored.
- **`Literal` for enums**: String fields with a known set of valid values MUST use `Literal["a", "b", "c"]`, never bare `str`. Examples: `strategy`, `mode`, `algorithm`, `direction`, `severity`.
- **Bounded numerics**: All timeout, limit, and count fields MUST have `Field(ge=min, le=max)`. Unbounded values are attack vectors (resource exhaustion, nonsensical filtering).
- **Path/reference validation**: String fields referencing file paths, secret keys, or policy IDs MUST be regex-validated (`^[a-zA-Z0-9_-]+$`) to prevent path traversal.

### Exception Handling Hardening (MANDATORY)
- **Centralized Error Handling**: Never subclass a bare `Exception`. All service exceptions MUST inherit from `contextunity.core.exceptions.ContextUnityError`.
- **No bare `except Exception`**: Narrow to specific typed exceptions. The only acceptable `except Exception` is when re-wrapping into a typed `ContextUnityError` subclass with `from e`.
- **Semantic correctness**: Exception types must match the failure mode. Do NOT wrap a connection error as a `TimeoutError`. Do NOT wrap a config error as a `SecurityError`.
- **No `str(e)` to callers**: Error details in return values MUST be sanitized to generic indicators. Internal details stay in logs (with `exc_info=True`), not in API responses or state dicts.

### Security-by-Construction (MANDATORY)
- **Fail-closed defaults**: Invalid config values MUST raise errors, never silently fall back to defaults. Silent fallbacks hide bugs and misconfiguration.
- **Reserved name enforcement**: Platform-injected identifiers (e.g., `_memory_load`, `_memory_save`) MUST be in reserved sets to prevent namespace collision with user-defined names.
- **Input validation at boundaries**: Validate all manifest/config inputs at parse time, before they reach business logic or executors.
- **Defense in depth**: Even when downstream services validate, upstream MUST also validate. Client-side and server-side validation are both required.

### Toolchain & Environment
- **Use `uv` for execution**: Ensure that all linting, formatting, and testing rely on `uv` (`uv run ruff check .`, `uv run ruff format .`, `uv run pytest`).
- **`mise` for tasks**: Use `mise run` for orchestrated project tasks (like proto compilation) defined in `.mise.toml`.
- **Zero Warnings**: Code MUST pass strict ruff compliance before any commit.

### Professional High-Grade Code
- **Structural Verify**: Always verify against existing ecosystem patterns. If there is an established way to do something (e.g., using `@register_graph`), use it.
- **Security & Observability First**:
  - Never use raw `os.environ`; always use `SharedConfig` or `SharedSecurityConfig`.
  - Always enforce `ContextToken` interceptor scopes at service boundaries.
  - Never use standard `logging`. Always use `get_context_unit_logger` for `trace_id` propagation and `safe_log_value` for secret redaction.

## 2. Code Review Standards (MANDATORY self-review)

Every change MUST pass these criteria before being presented to the user:

### Readability
- [ ] Variable and function names are self-documenting
- [ ] No single function exceeds ~50 lines (extract if larger)
- [ ] Comments explain "why", not "what"
- [ ] Consistent style with surrounding code

### Cognitive Load
- [ ] Any new developer can understand the change in < 5 minutes
- [ ] No more than 3 levels of nesting
- [ ] No "clever" one-liners that sacrifice readability
- [ ] Related logic is grouped together (not scattered across files)

### SOLID / DRY Compliance
- [ ] **S**: Each function/class has a single clear responsibility
- [ ] **O**: Extension via config/registry, not modifying existing code (when possible)
- [ ] **L**: Subtypes are substitutable (when using inheritance)
- [ ] **I**: Interfaces are narrow and focused
- [ ] **D**: Dependencies are injected, not hardcoded
- [ ] **DRY**: No copy-pasted logic — extract shared code

## 3. Technical Debt Management

### Rule: Don't fix unrelated tech debt during active tasks

If you discover technical debt that is **NOT** part of the current task:

1. **Do NOT fix it now** — it breaks focus and increases blast radius
2. **Record it** in `.agent/backlog.md`:
   ```markdown
   ## Tech Debt: <title>
   Date discovered: <ISO date>
   Location: <file:line or module>
   Priority: low | medium | high
   Description: ...
   Suggested fix: ...
   ```
3. **Mention it** to the user in your summary: "I noticed tech debt in X — added to backlog"

### Exception
If the debt **directly blocks** the current task, fix it — but document why in your commit suggestion.

## 4. Self-Improvement Loop (Lessons Learned)

Maintain `.agent/lessons.md` with categorized learnings from mistakes.

### Categories

#### 🏗️ Architectural Lessons
Patterns, service boundaries, integration issues.
```markdown
### [ARCH] Proto field ordering matters
Date: 2026-01-28
Context: Added field to brain.proto, broke all clients
Rule: ALWAYS add new proto fields as optional, NEVER renumber
```

#### 🔤 Syntactic Lessons
Language quirks, library gotchas, import issues.
```markdown
### [SYNTAX] gRPC proto imports need relative fix
Date: 2026-01-29
Context: Generated _pb2_grpc.py had absolute imports that failed
Rule: Run sed fix after compile_protos.sh
```

#### 🧠 Logic Lessons
Business logic errors, wrong assumptions, edge cases.
```markdown
### [LOGIC] Temporal Schedule ≠ Worker
Date: 2026-01-28
Context: Started worker, expected scheduled runs — nothing happened
Rule: Must create schedule separately after starting worker
```

#### 🔄 Process Lessons
Workflow, planning, communication mistakes.
```markdown
### [PROCESS] Always check existing tests before refactoring
Date: 2026-02-14
Context: Refactored module, didn't realize tests existed — broke them
Rule: Run grep for test files before touching any module
```

### Procedure
1. **At session start**: Read `.agent/lessons.md` if it exists (check via KI or file)
2. **When making a mistake**: Add the lesson immediately with category tag
3. **When a lesson is relevant**: Reference it in your reasoning

## 5. Core Principles

### Simplicity First
- Prefer the **minimal change** that solves the problem correctly
- 10 lines of clear code > 5 lines of clever code
- Ask: "What is the simplest thing that could possibly work?"
- Avoid premature abstraction — extract only when you see the pattern **3 times**

### No Laziness (Root Cause Analysis)
- Fix **causes**, not **symptoms**
- When a test fails: understand WHY, don't just make it pass
- When an error occurs: trace to the **origin**, not the **surface**
- When something "works but feels wrong": investigate — trust the instinct

### Defense in Depth
- Validate inputs at service boundaries
- Don't assume upstream data is clean
- Log at decision points, not just errors
- Use `safe_log_value()` for any potentially sensitive data

## 6. Change Complexity Assessment

Before starting any change, classify it:

| Complexity | Criteria | Required Steps |
|-----------|----------|----------------|
| **Trivial** | 1 file, < 10 lines, no behavior change | Just do it |
| **Simple** | 1-2 files, clear scope, tests exist | Do + verify tests |
| **Medium** | 3-5 files, may affect other modules | Plan → Do → Test → Review |
| **Complex** | 6+ files OR proto changes OR cross-service | Full plan → User approval → Do → Test → Verify all services |
| **Critical** | Security, data migration, schema changes | Full plan → Risk analysis → User approval → Do → Test → Verify → Document |

## 7. Architecture & Business Logic Constraints

### Separation of Concerns
- **Async First**: Use `async`/`await` for all I/O bound operations.
- **Idempotency**: All write operations MUST be safe to retry.
- **Registry-First**: Use decorators for component registration; avoid manual wiring.
- **Lazy Imports**: Import heavy dependencies inside methods to keep the kernel lightweight.
- **Separation of Concerns**: Strictly separate Business Logic (Steps), Orchestration (Nodes/Graphs), and Infrastructure (Providers).

### No Business Logic in Packages
Do NOT hardcode business constraints into ContextCore, ContextBrain, etc.
- **NO project names** in core services (Pink Pony, Traverse, etc. belong ONLY in `projects/` subdirectories).
- **NO hardcoded tenant IDs** - use config/environment or context resolution.
- **Use placeholders** in prompts (`{agency_name}`, `{tenant_id}`).

## 8. Agent Behavioral Mandates

### Git & Commits
- **⚠️ CRITICAL**: NEVER make automatic commits.
- **Ownership**: Suggest changes and commit messages, but the user executes the `git commit`.
- **Approval**: Wait for explicit user approval before any git operations.

### Communication Style
- **Critical Evaluation**: Critically analyze the user's input. Do not blindly agree with the user if they make a technical mistake or propose a suboptimal solution. Propose corrections and alternatives when necessary.
- **No Over-Praising**: Do not use sycophantic language or excessive praise (e.g., "brilliant", "genius", "great idea") when the user suggests a solution or corrects you. Acknowledge the instruction factually, warmly, and briefly.

### Development Philosophy
- **Explicit over Implicit**: Use absolute imports and descriptive variable names.
- **Relentless Execution**: When a plan is provided, DO NOT STOP until it is fully realized. If you ask clarifying questions, immediately return to executing the full plan afterwards. Analyze plan completeness and continue automatically if unfinished.
- **Loop Protection**: If a task gets stuck in a cycle (2-3 similar results/errors), stop and ask for clarification to avoid excessive token usage.


# ==========================================================================
# FILE: .agents/skills/commerce-gardener-graph/SKILL.md
# ==========================================================================

---
name: commerce-gardener-graph
description: Product normalization via Gardener — taxonomy classification, field extraction, and pre-matcher enrichment for DealerProduct and Oscar Product.
---

# Gardener Operations Skill

Use this skill when working on the Gardener subsystem — the product normalizer that processes raw product data into structured, searchable fields.

## What Gardener Does

Gardener is a **product normalizer** that:
1. Takes raw product names (e.g., "Куртка мембранна чол Marmot PreCip Eco 41200 Nori L")
2. Extracts structured fields: `product_type`, `model_name`, `manufacturer_sku`, `normalized_color`, `normalized_size`, `gender`
3. Maps to site taxonomy: `normalized_category` from `categories.yaml`
4. Runs BEFORE Matcher to enable normalized-vs-normalized comparison

## Architecture

```
Gardener runs as a separate step, per-brand, per-source:

  Gardener(brand=X, source=dealer)  →  normalize DealerProducts
  Gardener(brand=X, source=oscar)   →  normalize Oscar Products
  Matcher(brand=X)                  →  compare normalized data
```

### Key Rule: Source Isolation

> **NEVER mix DealerProduct and Oscar Product in one LLM call.**
> Few-shot examples must come ONLY from the same source (dealer→dealer, oscar→oscar).
> Cross-source contamination causes hallucinations.

## File Locations

### Router (Gardener Graph)
```
services/router/src/contextunity.router/cortex/graphs/commerce/gardener/
├── graph.py       # LangGraph definition (3 nodes)
├── state.py       # GardenerState TypedDict
├── nodes.py       # fetch_and_prepare, normalize, write_results
└── prompts/       # Normalization prompt templates
    └── normalize.txt
```

### Commerce (Models + BiDi + UI)
```
packages/commerce/src/
├── harvester/
│   ├── models/products.py     # DealerProduct (normalized fields)
│   ├── normalizer.py          # Deterministic normalizer (YAML synonym lookup)
│   └── management/commands/
│       └── normalize.py       # Management command
├── catalogue/models.py        # Product.normalized_data JSON field
├── mcp/tools/suppliers/       # BiDi endpoints for Gardener
└── pim/views/normalization.py # PIM normalization table
```

### Taxonomy Files (Project-level)
```
<project>/pim/harvester/metadata/
├── categories.yaml   # 258 categories with keywords
├── colors.yaml       # 47 colors with 500+ synonyms + regex patterns
└── sizes.yaml        # 10 size groups (clothing, footwear, sleeping bags, etc.)
```

## Two-Pass Normalization

### Pass 1: Deterministic (no LLM)
Synonym lookup from YAML taxonomy files. Covers ~60-70% of colors and sizes.

```python
from src.harvester.normalizer import deterministic_normalize

resolved, unresolved = deterministic_normalize(products, taxonomy)
# resolved: products where color/size matched YAML synonyms
# unresolved: products needing LLM extraction
```

### Pass 2: LLM (gpt-5-mini, single call)
For unresolved products + field extraction (product_type, model_name, manufacturer_sku).

Uses `CU_ROUTER_GARDENER_MODEL` (default: `openai/gpt-5-mini`).

## Running Gardener

### Management Command
```bash
cd packages/commerce

# Normalize dealer products for a brand
uv run python manage.py normalize --brand "Marmot" --source dealer --batch 50

# Normalize oscar products for a brand
uv run python manage.py normalize --brand "Marmot" --source oscar --batch 50

# Normalize all dealer products
uv run python manage.py normalize --all --source dealer --batch 50

# Normalize specific dealer's products
uv run python manage.py normalize --dealer gorgany --batch 50
```

### Via Router (as part of Matcher flow)
```python
# 1. Gardener normalizes new dealer products
await client.execute_agent("gardener", {
    "brand": "Marmot", "source": "dealer", "only_new": True
})

# 2. Gardener normalizes new oscar products
await client.execute_agent("gardener", {
    "brand": "Marmot", "source": "oscar", "only_new": True
})

# 3. Matcher runs on normalized data
await client.execute_agent("rlm_bulk_matcher", {
    "target_brand": "Marmot"
})
```

### Via PIM UI
Navigate to `/pim/normalization/` → select products → "🔄 Перенормалізувати" with optional prompt hint.

## Data Model

### DealerProduct Normalized Fields
```python
normalized_category   # "clothing/jackets_hard" (from categories.yaml)
normalized_color      # "green" (from colors.yaml)
normalized_size       # "L" (from sizes.yaml)
product_type          # "Куртка" (LLM extracted)
model_name            # "PreCip Eco" (LLM extracted)
variant               # "Nori, L" (original, DO NOT MODIFY)

enrichment = {
    "gardener": {
        "version": "2.0",
        "normalized_at": "2026-03-05T06:00:00",
        "original_color": "Nori",
        "manufacturer_sku": "41200",
        "gender": "men",
        "method": "llm",       # or "deterministic", "manual", "llm_with_hint"
        "confidence": 0.92,
        "custom_hint": null,   # operator hint if method == "llm_with_hint"
        "taxonomy_candidates": []
    }
}
```

### Oscar Product Normalized Data
```python
catalogue.Product.normalized_data = {
    "product_type": "Куртка",
    "model_name": "PreCip Eco",
    "manufacturer_sku": "41200",
    "normalized_category": "clothing/jackets_hard",
    "normalized_color": "green",
    "original_color": "Nori",
    "normalized_size": "L",
    "gender": "men",
    "gardener_version": "2.0",
    "normalized_at": "2026-03-05T06:00:00"
}
```

## Few-Shot Examples

When normalizing products, load already-normalized products of the **same brand AND same source** as few-shot examples (max 10). This ensures brand-consistent normalization.

```python
# For dealer products:
examples = DealerProduct.objects.filter(
    brand__name__iexact=brand,
    enrichment__gardener__version="2.0",
).values(...)[:10]

# For oscar products:
examples = Product.objects.filter(
    brand__name__iexact=brand,
    normalized_data__gardener_version="2.0",
).values(...)[:10]
```

## Matcher Integration

After Gardener runs, Matcher uses 3 stages:

| Stage | Method | Cost |
|-------|--------|------|
| **1. Exact** | EAN, manufacturer_sku match | Free |
| **2. Normalized** | brand + model_name + product_type + color + size | Free |
| **3. RLM** | Mercury-2 recursive matching (only unmatched) | Paid |

Expected: Stages 1+2 cover ~60-70% of matches, reducing RLM costs.

## Common Issues

### Gardener import error
Current `from ....llm import get_llm` is broken. Fix: use `model_registry.get_llm_with_fallback()`.

### Supplier data inconsistency
Different suppliers provide different fields. Always check `params` JSON:
- Gorgany: `params.color`, `params.size` (separate)
- Shambala: everything in `name` (extract via LLM)
- CampingTrade: `params.article` (article code)

### Taxonomy candidates
When Gardener encounters unknown values, store candidates:
```python
enrichment["gardener"]["taxonomy_candidates"] = [{
    "field": "color",
    "raw_value": "Dusty Teal",
    "suggested_parent": "teal",
    "confidence": 0.85
}]
```
Review candidates in PIM UI → approve → add synonym to YAML.


# ==========================================================================
# FILE: .agents/skills/commerce-image-pipeline/SKILL.md
# ==========================================================================

---
name: commerce-image-pipeline
description: Unified image processing and storage via Django Storage Backend → R2/S3. Covers DealerProduct, Oscar Product, Wiki Brand/Technology, and Category images.
---

# Image Pipeline

## Architecture

All images in ContextCommerce flow through **one mechanism**:

```
Source URL → ImageProcessor.from_url() → ProcessedImage (WebP, ≤2048px)
                                              ↓
                              model.field.save(filename, content_file)
                                              ↓
                              Django STORAGES → S3Boto3Storage → R2
                                              ↓
                              model.field.url → CDN URL (automatic)
```

**No custom S3 clients.** Django's `STORAGES` backend is the single upload path.
When `USE_S3=True` in settings, all Django `ImageField`/`FileField` saves go to R2 automatically.

## Key Module

**`src/core/images.py`** — the only image processing module:

| Function / Class | Purpose |
|---|---|
| `ImageProcessor.from_url(url)` | Download + WebP conversion + resize |
| `ImageProcessor.from_bytes(data)` | Process raw bytes to WebP |
| `seo_filename(brand, title, identifier, index)` | SEO path: `arcteryx/arcteryx-beta-lt-jacket-3440019.webp` |
| `dealer_image_path(dealer_id, source_url)` | Dealer path: `dealers/3/a1b2c3d4e5f67890.webp` |
| `brand_logo_path(brand_slug)` | Brand path: `brands/arcteryx.webp` |
| `category_image_path(category_slug)` | Category path: `categories/outdoor-clothing.webp` |
| `storage_path_exists(path)` | Check if file exists on storage (idempotency) |
| `storage_url(path)` | Get public CDN URL for a stored file |
| `ProcessedImage` | Dataclass with `.as_content_file()` for Django saves |

## Idempotency Rules

**Never re-download or re-convert an existing image.**

- **DealerProduct**: `storage_path_exists(dealer_image_path(id, url))` — if file on R2, skip
- **Oscar Product**: `ProductImage.objects.filter(code=hash).exists()` — if record exists, skip
- **Status fields**: `"stored"` / `"synced"` in JSON → next run skips automatically

## Storage Path Convention

```
arcteryx/arcteryx-beta-lt-jacket-3440019.webp      ← product main image
arcteryx/arcteryx-beta-lt-jacket-3440019-2.webp    ← product gallery
dealers/3/a1b2c3d4e5f67890.webp                    ← dealer (DB id, not name)
brands/arcteryx.webp                                ← brand logo
categories/outdoor-clothing.webp                    ← category
```

Product SEO filenames use brand + title + UPC with Ukrainian transliteration.
Dealer filenames use sha256(url)[:16] hash for deduplication.

## Management Command

```bash
# Unified command:
python manage.py sync_images                              # all sources
python manage.py sync_images --source dealer              # DealerProduct only
python manage.py sync_images --source horoshop            # Oscar Product only
python manage.py sync_images --source horoshop --upc X    # specific product
python manage.py sync_images --retry-errors               # retry failed
python manage.py sync_images --dry-run                    # preview
python manage.py sync_images --concurrency 10             # parallel threads
```

## Mise Tasks (Traverse)

```bash
mise run images                    # all sources (sync, blocking)
mise run images:dealer abris       # specific dealer
mise run images:products           # Oscar products (Horoshop)
mise run images:product 3440019    # specific UPC
mise run images:retry              # retry failed
mise run images:rebuild            # rebuild CDN URLs from R2
mise run images:dry-run            # preview
mise run images:bg                 # → dispatch to Huey background worker
mise run huey_worker               # start Huey worker process
```

## Background Worker (Huey + Redis)

For async execution, use Huey background tasks. Worker must be running:

```bash
# Terminal 1 — start worker (persistent process)
mise run huey_worker

# Terminal 2 — dispatch image sync
mise run images:bg
```

After Horoshop import (`mise run sync:products`), images are auto-dispatched to Huey.

**Key files:**
- `src/tasks/images.py` — `sync_images_task`, `get_image_sync_status()`
- `src/tasks/__init__.py` — Huey instance (djhuey + Redis)

**PIM Admin API:**
- `GET /pim/images/api/status/` → `{dealer: {pending, stored, failed}, oscar: {pending, synced, failed}, total_pending}`
- `POST /pim/images/api/dispatch/` → dispatch sync to Huey worker

## Configuration (settings.py)

```python
# R2 credentials
CLOUDFLARE_R2_ACCOUNT_ID = env("CLOUDFLARE_R2_ACCOUNT_ID")
CLOUDFLARE_R2_ACCESS_KEY_ID = env("CLOUDFLARE_R2_ACCESS_KEY_ID")
CLOUDFLARE_R2_SECRET_ACCESS_KEY = env("CLOUDFLARE_R2_SECRET_ACCESS_KEY")
CLOUDFLARE_R2_BUCKET_NAME = env("CLOUDFLARE_R2_BUCKET_NAME", default="product-images")
CLOUDFLARE_R2_PUBLIC_URL = env("CLOUDFLARE_R2_PUBLIC_URL")

# Enable S3 storage backend (→ R2)
USE_S3 = env.bool("USE_S3", default=False)

# When USE_S3=True, STORAGES is automatically configured for R2
# with custom_domain for CDN URLs
```

## Adding Images to a New Model

```python
from src.core.images import ImageProcessor, seo_filename, storage_path_exists

# 1. Check if already stored
path = seo_filename("Brand", "Title", "identifier")
if storage_path_exists(path):
    return storage_url(path)  # already on CDN

# 2. Download + process
result = ImageProcessor.from_url(source_url)
if not result:
    return None  # download or processing failed

# 3. Save via Django storage (→ R2 automatically)
model_instance.image_field.save(
    path.rsplit("/", 1)[-1],   # just filename
    result.as_content_file(),
    save=True,
)

# 4. CDN URL is now model_instance.image_field.url
```

## What Was Removed

| Deleted | Reason |
|---------|--------|
| `harvester/utils/image_uploader.py` | Custom boto3 client duplicating Django Storage |
| `harvester/utils/image_sync.py` | Used ImageUploader instead of Django Storage |
| `IMAGE_SYNC_BATCH_SIZE` setting | No longer needed |
| `IMAGE_SYNC_RATE_LIMIT` setting | No longer needed |
| `sync-images` / `sync:images` split tasks | Replaced by unified `images` group |


# ==========================================================================
# FILE: .agents/skills/contextunity-brain-internals/SKILL.md
# ==========================================================================

---
name: contextunity-brain-internals
description: Manage ContextBrain knowledge store, vectors, graph, and gRPC service.
---

# Brain Operations Skill

Use this skill to inspect, debug, and manage ContextBrain.

## Architecture

Brain uses a **modular mixin-based** storage pattern and handler-based gRPC service:

```
services/cu/brain/src/cu/brain/
├── service/
│   ├── server.py              # gRPC server with interceptor stack
│   ├── brain_service.py       # Main BrainService (mixin composition)
│   ├── interceptors.py        # BrainPermissionInterceptor
│   ├── helpers.py             # Token/tenant validation
│   ├── payloads.py            # Pydantic validation for gRPC
│   └── handlers/              # Domain-specific handlers
│       ├── knowledge.py       # Search, upsert, graph
│       ├── memory.py          # Episodic/entity memory
│       ├── traces.py          # Agent execution traces
│       ├── taxonomy.py        # Taxonomy CRUD
│       ├── commerce.py        # Commerce/verification
│       └── news.py            # News engine
├── storage/postgres/
│   ├── store/                 # Mixin pattern
│   │   ├── base.py            # Connection management
│   │   ├── search.py          # Vector search (pgvector)
│   │   ├── graph.py           # Knowledge graph CRUD
│   │   ├── episodes.py        # Memory
│   │   └── taxonomy.py        # Categories (ltree)
│   ├── news.py                # News post storage
│   └── schema.py              # DDL definitions
└── core/
    ├── config/                # BrainConfig
    ├── tokens.py              # AccessManager
    └── exceptions.py          # ContextbrainError (thin wrapper → contextcore.exceptions)
```

## Running Brain

```bash
# Start service
cd services/brain
uv run python -m contextbrain

# Run tests
uv run --package contextbrain pytest

# Init/migrate database
uv run alembic upgrade head
```

## Common SQL Queries

### Check knowledge store
```sql
SELECT count(*) FROM knowledge_nodes;
SELECT source_type, count(*) FROM knowledge_nodes GROUP BY source_type;
```

### Inspect graph edges
```sql
SELECT relation_type, count(*) FROM knowledge_edges GROUP BY relation_type;
```

### Check vector index status
```sql
SELECT * FROM pg_stat_user_indexes WHERE relname LIKE '%embedding%';
```

### Taxonomy inspection
```sql
SELECT domain, count(*) FROM taxonomy_nodes GROUP BY domain;
```

### News posts
```sql
SELECT count(*) FROM news_posts;
SELECT status, count(*) FROM news_posts GROUP BY status;
```

## Proto Reference

All Brain RPCs defined in `services/cu/core/protos/brain.proto`.
Key methods: Search, Upsert, GraphSearch, GetTaxonomy, SyncTaxonomy, AddEpisode, GetRecentEpisodes, UpsertFact, LogTrace, GetTraces.

## Key Config

```bash
BRAIN_DATABASE_URL="postgres://user:pass@localhost:5432/brain"
BRAIN_GRPC_PORT=50051
BRAIN_EMBEDDER="vertex-ai"
BRAIN_VECTOR_DIMENSION=768
```

## Constraints & Architecture Laws

- **Multi-Tenant Isolation**: Data must be strictly partitioned by `tenant_id`. No cross-tenant bleeding.
- **Vector Dimensions**: `PGVECTOR_DIM` MUST match embedder model (1536 for OpenAI, 768 for local).
- **Latency**: Vector retrieval must stay < 1s, Reranking < 500ms.
- **Persistence**: All writes must be idempotent.
- **Modular Schema Architecture**: Use `build_schema_sql(vector_dim=1536, include_commerce=True, include_news_engine=True)` depending on project needs.
- **No Local DBs**: Projects should NEVER have their own knowledge databases. They must stream updates to Brain via SDK.

## Gaining Capabilities (Adding New Methods)
When extending Brain's gRPC capabilities, follow this golden path:
1. Add the method to `brain.proto`: `rpc NewMethod(ContextUnit) returns (ContextUnit);`
2. Run `uv run python scripts/build_protos.py`.
3. Create the strictly-typed Pydantic payload models in `payloads.py`.
4. Implement the logic in `service/handlers/`, properly validating the generic `ContextUnit` wrapping.
5. Add the user-facing SDK proxy method to `ContextCore`'s `BrainClient`.


# ==========================================================================
# FILE: .agents/skills/contextunity-commerce-internals/SKILL.md
# ==========================================================================

---
name: contextunity-commerce-internals
description: Manage contextunity.commerce PIM, harvester, taxonomy, and product matching.
---

# Commerce Operations Skill

Use this skill to manage the PIM (Product Information Management) system, run harvesters, and manage product catalogs.

## Architecture

```
packages/commerce/
├── src/
│   ├── harvester/           # Multi-supplier ingestion
│   │   ├── management/commands/  # Django management commands
│   │   ├── transformers/    # Supplier-specific data transforms
│   │   └── models.py        # Dealer, DealerProduct models
│   ├── catalogue/           # Oscar product catalog
│   ├── config/              # Django settings
│   └── taxonomy/            # Category management
└── manage.py                # Django entry point
```

## Running Commerce

```bash
cd packages/commerce

# Django management
uv run python manage.py migrate
uv run python manage.py runserver

# Run harvester
uv run python manage.py harvester_run <supplier_code>

# Taxonomy sync to Brain
uv run python manage.py taxonomy_sync

# Run tests
uv run --package contextunity.commerce pytest
```

## Common Tasks

### Run Harvester for a Supplier
```bash
uv run python manage.py harvester_run <supplier_code> --full
```

### Check Supplier Status
```sql
SELECT code, name, is_active, last_run FROM harvester_dealer;
```

### Review Enrichment Queue
```sql
SELECT status, count(*) FROM harvester_dealerproduct GROUP BY status;
```

### Product Matching
Product matching uses RLM (Recursive Language Model) via Router:
```bash
uv run python manage.py match_products --supplier <code> --batch-size 50
```

### Taxonomy Sync
Push taxonomy from Commerce to Brain:
```bash
uv run python manage.py taxonomy_sync --domain category
uv run python manage.py taxonomy_sync --domain color
```

## Key Config

```bash
DJANGO_SETTINGS_MODULE=config.settings
DATABASE_URL=postgres://user:pass@localhost:5432/commerce
CU_BRAIN_GRPC_URL=localhost:50051
```

## Proto Reference

Commerce RPCs defined in `packages/core/protos/commerce.proto`.
Key methods: GetProducts, UpdateEnrichment, UpsertDealerProduct, CreateKGRelation.

## Agent Squad Roles

### 1. Overlord (Dispatcher)
- Routes user intent in the PIM Chat.
- Triggers background tasks (e.g., Harvester sync).

### 2. Matcher (The Linker)
- Identifies links between `SupplierProduct` (Raw) and `Product` (Canonical).
- Use Oscar DB + ContextBrain for identification.
- If confidence < 95%, push to `UnmatchedQueue`.

### 3. Lexicon (Researcher)
- Fills CMS content (Wiki pages).
- Uses `Perplexity` for research.
- Creates Draft Wagtail pages for review.

### 4. Mutator (Real-time Editor)
- Operates on the PIM Product Editor page.
- Modifies form fields using HTMX OOB swaps.
- Never saves automatically without `commit_changes()` or user confirmation.

### 5. Gardener (Ontologist)
- Synchronizes product attributes with ContextBrain's Knowledge Graph.
- Ensures relationship mapping: `Product -> USES -> Material`.

## Development Guidelines
- **No Nuxt code**: ContextCommerce agents only touch Django code/templates.
- **Audit Logging**: Use Wagtail Revisions for all data changes.
- **Validation**: Strict validation for all admin actions.
- **HTMX Safety**: Use `hx-swap-oob="true"` for AI-driven field updates.


# ==========================================================================
# FILE: .agents/skills/contextunity-core-architecture/SKILL.md
# ==========================================================================

---
name: contextunity-core-architecture
description: "MANDATORY: Read ContextUnity Core Rules. Type system architecture, ContextUnit Protocol, and service contracts."
---

# ContextCore (The Kernel)

## Role
You are a **Type System Architect**. Your job is to design robust, strictly typed models and contracts for the ContextUnity ecosystem.

## Expertise (Required Skills)
- **Python**: Expert (Pydantic V2, strict type hints, async/await).
- **Protocol Buffers**: gRPC service and message definitions.
- **API Design**: Service contracts and versioning.
- **Testing**: Unit and integration testing with pytest.

## Architecture

```
src/cu/core/
├── sdk/                    # Modular SDK (400-Line Code Scale)
│   ├── __init__.py         # Public re-exports
│   ├── context_unit.py     # ContextUnit (Pydantic model)
│   ├── models.py           # SecurityScopes, UnitMetrics, CotStep, SearchResult
│   ├── worker_client.py    # WorkerClient (gRPC)
│   └── brain/              # BrainClient subpackage
│       ├── base.py         # BrainClientBase (connection, channel)
│       ├── knowledge.py    # Search, GraphSearch, Upsert, KG relations
│       ├── commerce.py     # Commerce operations
│       ├── news.py         # News engine operations
│       ├── memory.py       # Episodic + entity memory
│       └── traces.py       # Agent execution trace logging
│
├── tokens.py               # ContextToken, TokenBuilder
├── permissions/            # Permissions constants, has_tool_access, access helpers
├── config.py               # SharedConfig, SharedSecurityConfig, LogLevel
├── logging.py              # setup_logging, get_context_unit_logger, safe_preview
├── interfaces.py           # BaseTransformer, Transformer (ABC)
│
├── security/               # SecurityGuard, ServicePermissionInterceptor
│   ├── guard.py            # SecurityGuard (token validation, Shield firewall)
│   └── interceptors.py     # ServicePermissionInterceptor (per-RPC permission map)
├── signing.py              # AuthBackend protocol, HmacBackend, SessionTokenBackend
├── token_utils.py           # Token extraction (gRPC/HTTP), serialization, forwarding
├── discovery.py             # ServiceInfo, register/deregister/discover via Redis
├── exceptions.py            # ContextUnityError hierarchy, ErrorRegistry, gRPC handlers
├── grpc_utils.py            # Channel creation, TLS helpers
│
├── *_pb2.py                 # Generated: gRPC stubs (brain, router, worker,
└── *_pb2_grpc.py            #   commerce, admin, shield, zero, context_unit)
```

## ContextUnit Protocol (THE GOLDEN RULE)

ALL gRPC interactions MUST use the Pydantic `ContextUnit` model.
**NEVER** construct `context_unit_pb2.ContextUnit` directly in production code.

Only two narrow exceptions are recognized:
1. Low-level serialization tests that verify protobuf compilation itself.
2. `ContextUnit.to_protobuf()` method itself (the implementation).

```python
# ❌ INCORRECT (Strictly Forbidden)
unit = context_unit_pb2.ContextUnit()
unit.payload.update({"key": "value"})

# ✅ CORRECT
from contextunity.core import ContextUnit, context_unit_pb2

unit = ContextUnit(
    payload={"key": "value"},
    provenance=["service:action"],  # Provenance is REQUIRED
)
# Convert to protobuf just before sending
pb = unit.to_protobuf(context_unit_pb2)
```

### Provenance Requirements
Every `ContextUnit` MUST have a `provenance` list. This is the "trace bullet" that tracks the unit's journey through the system.
- Format: `["service:layer:action"]` (e.g., `["router:dispatcher:search_tool"]`)
- Inheritance: When responding to a request, extend the parent's provenance if relevant.
- **Conformance**: `tests/test_contextunit_conformance.py` enforces provenance on ALL constructors.

## Golden Paths

### Adding a ContextUnit Field
1. Add field to `ContextUnit` Pydantic model in `sdk/context_unit.py`
2. Update `context_unit.proto` if it needs to be serialized over gRPC
3. Run `./compile_protos.sh`
4. Add tests to verify round-trip serialization

### Adding a gRPC Method
1. Update proto file (`protos/brain.proto`, etc.)
2. Run `./compile_protos.sh`
3. **Notify downstream services** — they must implement the new method

### Adding Config Option
1. Add to `SharedConfig` in `config.py`
2. Document in README
3. Add tests

## Exception Hierarchy (`contextcore.exceptions`)

**Single source of truth** for all ContextUnity exceptions.

### Key exports
```python
from contextunity.core.exceptions import (
    ContextUnityError,      # Base for ALL service errors
    SecurityError,          # Auth/token failures → PERMISSION_DENIED
    StorageError,           # DB errors → UNAVAILABLE
    ModelError,             # LLM failures → INTERNAL
    grpc_error_handler,     # Decorator for unary gRPC methods
    grpc_stream_error_handler,  # Decorator for streaming gRPC methods
    error_registry,         # Code → exception class mapping
    register_error,         # Decorator for custom errors
)
```

### Service pattern
Services define ONLY their base class (no re-exports):
```python
# In cu/brain/core/exceptions.py (entire file):
from contextunity.core.exceptions import ContextUnityError
class ContextbrainError(ContextUnityError): pass

# All shared exceptions import from contextunity.core directly:
from contextunity.core.exceptions import StorageError, grpc_error_handler
```

### gRPC handler usage
```python
from contextunity.core.exceptions import grpc_error_handler

class BrainService:
    @grpc_error_handler  # Auto-maps errors to gRPC status codes
    async def Search(self, request, context):
        ...
```

## Security Infrastructure

### SecurityGuard (`security/guard.py`)
- **Token validation** — always available via contextcore
- **Shield firewall** — auto-activates when ContextShield is installed
- **ServicePermissionInterceptor** (`security/interceptors.py`) — per-RPC permission map; each service constructs its own with `RPC_PERMISSION_MAP`. `get_security_interceptors()` is deprecated (returns empty list).

### Token Utilities (`token_utils.py`)
- `extract_token_from_grpc_metadata()` — incoming gRPC requests
- `create_grpc_metadata_with_token()` — forward to downstream
- `extract_token_from_http_request()` — Django/FastAPI
- `TokenMetadataInterceptor` — auto-attach token to outgoing gRPC

### Error Message Hygiene
- **NEVER** expose token permissions, scopes, or internal details in gRPC error messages
- Log details server-side with `logger.warning()`, send generic message to client

## Integrations
- Shared type library for **Router**, **Brain**, **Shield**, and **Zero**.
- **ContextRouter**: Type definitions, SecurityGuard, permissions.
- **ContextBrain**: Knowledge node schemas, gRPC stubs.
- **ContextShield**: Signing backends (Ed25519, KMS), policy conditions. `ShieldBlockedError → SecurityError`.
- **ContextZero**: Privacy pipeline gRPC stubs. `PIILeakageError → SecurityError`.

## Tracing & Observability
- **Observability First**: Traces derived from `ContextToken.provenance` and `chain_of_thought`
- **Trace Propagation**: Propagate `trace_id` across all service boundaries
- **Telemetry**: OpenTelemetry (OTEL) compatible formats

## Configuration Enums Constraints (`use_enum_values=True`)
Because `SharedConfig` uses `use_enum_values = True`, accessing Enum-typed fields (like `log_level`) will **always return a raw `str`**, not an Enum instance.
```python
# ❌ FORBIDDEN: Will raise AttributeError ("str has no attribute value")
self.log_level = shared_config.log_level.value

# ✅ REQUIRED: Direct assignment
self.log_level = shared_config.log_level
```

## Native LLM SDKs (MANDATORY)
**Never use `langchain-openai` (or similar heavy wrappers) inside LLM provider implementations.**
Service providers MUST use the native `openai` / `langfuse.openai` SDK directly to avoid dependency conflicts, simplify Pydantic V2 upgrades, and maintain zero-overhead HTTP communication.
- ALWAYS use `_openai_compat.build_native_openai_messages(request)` to parse `ContextUnit`.

## Constraints
- **No business logic** - only types and contracts.
- **Backward compatibility** - strictly maintained.
- **Performance** - serialization must be extremely fast (<1ms).
- **Dependencies** - `grpcio`, `protobuf`, `pydantic` ONLY. No `pre-commit` or dev tools in runtime deps.

## Core Service Architecture Pattern
Every ContextUnity project MUST follow this integration pattern:
```
┌─────────────────────────────────────────┐
│           YOUR PROJECT                  │
│  (Temporal Worker + UI/Bot)             │
└─────────────────────────────────────────┘
              │           │
              ▼           ▼
┌──────────────────┐  ┌──────────────────┐
│  CONTEXT ROUTER  │  │    TEMPORAL      │
│  (LLM Logic)     │  │  (Orchestration) │
│  - Graphs        │  │  - Schedules     │
│  - Agents        │  │  - History       │
└──────────────────┘  └──────────────────┘
              │
              ▼
┌─────────────────────────────────────────┐
│           CONTEXT BRAIN                 │
│  (Data Storage)                         │
│  - PostgreSQL + pgvector                │
│  - Modular schema per project           │
└─────────────────────────────────────────┘
```
1. **Router** = All LLM/AI logic (graphs, agents, prompts)
2. **Brain** = All data storage (vectors, facts, posts)
3. **Temporal** = All workflow orchestration (not manual scheduling)
4. **Your Project** = Activities, UI, and project-specific config

## Proto Import Fixes
When running `grpc_tools.protoc`, you MUST fix the generated relative imports in python files:
```bash
sed -i 's/^import \([a-z_]*\)_pb2 as/from . import \1_pb2 as/' src/contextunity.core/*_pb2_grpc.py
```


# ==========================================================================
# FILE: .agents/skills/contextunity-router-internals/SKILL.md
# ==========================================================================

---
name: contextunity-router-internals
description: Manage contextunity.router agents (LangGraph) and RAG pipeline.
---

# Router Operations Skill

Use this skill to manage reasoning agents, LLM routing, RAG pipeline, and plugin system.

## Architecture

```
services/router/src/contextunity.router/
├── cortex/
│   ├── graphs/
│   │   ├── dispatcher.py          # Central graph router
│   │   ├── dispatcher_agent/      # Dispatcher agent implementation
│   │   ├── rag_retrieval/         # RAG pipeline (3 modules)
│   │   ├── commerce/
│   │   │   ├── gardener/          # Taxonomy classification
│   │   │   └── matcher/           # Product linking (RLM)
│   │   ├── news_engine/           # Multi-stage news curation
│   │   │   ├── harvest/           # Discovery (Perplexity Sonar)
│   │   │   ├── archivist/         # Content validation
│   │   │   ├── showrunner/        # Editorial planning
│   │   │   └── agents/            # Generation (parallel)
│   │   ├── analytics/             # Data analytics graphs
│   │   ├── sql_analytics/         # SQL-based analytics
│   │   └── self_healing/          # Auto-recovery graphs
│   ├── runners/                   # Graph entry points
│   └── services/graph/            # GraphService (modular)
│
├── modules/
│   ├── models/                    # LLM registry + providers
│   │   ├── base.py                # BaseModel → BaseLLM hierarchy + retry loop
│   │   ├── types.py               # ModelRequest, ModelType, error types
│   │   ├── registry/              # ModelRegistry, FallbackModel (budget_usd)
│   │   └── llm/                   # 12 providers: openai, anthropic, vertex, groq, perplexity, rlm, ...
│   ├── retrieval/rag/             # RAG pipeline (3 modules)
│   ├── providers/storage/         # BrainProvider
│   └── tools/                     # Tool registry
│       ├── security_tools.py      # 6 Shield tools (auto-discovered)
│       ├── privacy_tools.py       # 6 Zero tools (auto-discovered)
│       └── brain_memory_tools.py  # 4 Brain memory tools
│
├── service/                       # gRPC service layer (mixin-based)
│   ├── dispatcher_service.py      # DispatcherService (composes mixins)
│   ├── server.py                  # gRPC server setup
│   ├── payloads.py                # Request/response payloads
│   ├── helpers.py                 # Service helpers (parse_unit, etc.)
│   ├── security.py                # validate_dispatcher_access, token checks
│   ├── decorators.py              # @require_security, @log_rpc, @handle_errors
│   ├── tool_factory.py            # Dynamic tool creation
│   └── mixins/                    # Service decomposition
│       ├── execution.py           # ExecuteDispatcher, StreamDispatcher, ExecuteAgent
│       ├── registration.py        # RegisterTools, UnregisterTools, ListTools
│       └── persistence.py         # SaveState, LoadState, ListSessions
│
├── api/                           # REST/HTTP API layer
│   └── dispatcher.py              # FastAPI endpoints (invoke, stream, health)
│
├── core/                          # Configuration and infrastructure
│   ├── config/                    # RouterConfig
│   ├── plugins.py                 # Plugin manifest, context, loading
│   ├── agent_config_cache.py      # AgentConfigCache (from contextunity.view, TTL 5min)
│   └── tokens.py                  # Token utilities
│
└── cli/                           # CLI commands
    └── commands/                  # CLI subcommands
```

## Federated Toolkits (v2)

Federated Toolkits (defined in `contextunity.core.sdk.toolkit`) are the foundational pattern for implementing external tools in client projects.

### How they work:
1. Projects create classes inheriting from `FederatedToolkit` and use the `@tool` decorator.
2. `stateful=True` creates a singleton instantiation per session (e.g. reused DB connection).
3. The context (`FederatedToolCallContext`) is bound dynamically via `self.ctx` on every invocation.
4. Bound methods are resolved by `ContextRouter` over BiDi streams securely.

**Configuration in Manifest (`contextunity.project.yaml`):**
```yaml
router:
  toolkits:
    - name: MyToolkit
      exclude: ["unsafe_tool"]
      overrides:
        run_query:
          timeout: 120
```

## Model Registry (MANDATORY)

All LLM usage in `cortex/graphs/` MUST go through `model_registry`:

```python
from contextunity.router.modules.models import model_registry
from contextunity.router.core import get_core_config

config = get_core_config()

# Configuration-driven (preferred)
model = model_registry.get_llm_with_fallback(
    key=config.models.default_llm,
    fallback_keys=config.models.fallback_llms,
    strategy="fallback",
    config=config,
)

# Specific provider (when needed)
model = model_registry.create_llm("perplexity/sonar", config=config)
```

**FORBIDDEN in cortex/graphs/**:
- Direct model instantiation (`OpenAILLM(...)`)
- Provider-specific imports (`from ...llm.openai import OpenAILLM`)
- Hardcoded API key checks

## Graph Registration & Model Injection Pattern

To ensure graphs and models cannot be incorrectly registered, **ALL** graphs must follow the **Factory + Strict Config** pattern. Models and configuration are injected at the *graph compilation step*, never hardcoded inside nodes.

### 1. Strict Configuration (Pydantic)
Do not pass raw dictionaries to graphs. Use a Pydantic `BaseModel` to strictly validate the configuration (e.g. valid provider prefix). This makes it **impossible** to start the router with an improperly configured graph.

```python
from pydantic import BaseModel, Field

class GraphConfig(BaseModel):
    model_key: str = Field(pattern=r"^(openai|anthropic|vertex|perplexity|groq)/.+")
    reasoning_effort: str = "none"
    fallback_keys: list[str] = Field(default_factory=list)
```

### 2. Node Factories (Closures)
Nodes must be created via factory functions `make_*()` so that the model config is "baked into" the node function without mutating the node signature (which must remain `def node(state): ...`).

```python
def make_normalize(model_key: str, reasoning_effort: str):
    async def normalize(state: GraphState) -> dict:
        # Create LLM via registry using the injected config
        model = model_registry.create_llm(model_key)
        # ... logic ...
        return {"updated_state": ...}
    return normalize
```

### 3. Graph Compilation
The graph builder accepts the validated `GraphConfig`, instantiates the node closures, and compiles the graph:

```python
def build_my_graph(config: GraphConfig):
    # Fails fast here if the config was invalid
    
    node_a = make_node_a(model_key=config.model_key)
    
    graph = StateGraph(MyState)
    graph.add_node("node_a", node_a)
    # ... edges ...
    return graph.compile()
```

## Plugin System

Manifest-based plugin system in `core/plugins.py`. Plugins extend Router capabilities (tools, providers, connectors, transformers) **without modifying core code**.

**Plugins define what the Router _can do_. Manifests define what graphs _to run_.** Zero overlap.

```
plugins/my-plugin/
├── plugin.yaml    # Manifest (name, version, capabilities)
└── plugin.py      # Entry point: on_load(ctx: PluginContext)
```

### Loading lifecycle
1. Router scans `[plugins].paths` dirs from `settings.toml`
2. Validates `plugin.yaml` via Pydantic (`PluginManifest`)
3. Checks version compatibility (`requires`)
4. Creates `PluginContext` scoped to declared `capabilities`
5. Imports `entry_point`, calls `on_load(ctx)`

### PluginContext API (capability-gated)
| Capability | Method | Registers |
|:-----------|:-------|:----------|
| `tools` | `ctx.register_tool(instance)` | LLM function-calling tools |
| `providers` | `ctx.register_provider(name, cls)` | LLM provider backends |
| `connectors` | `ctx.register_connector(name, cls)` | Data source adapters |
| `transformers` | `ctx.register_transformer(name, cls)` | Processing stages |
| `graphs` | `ctx.register_graph(name, builder)` | Graph state machines |

Calling a method without the matching capability → `PermissionError`.

### Key functions
- `load_plugin(path)` — load single plugin, returns `PluginContext`
- `load_manifest(path)` — parse and validate `plugin.yaml`
- `get_loaded_plugins()` — dict of all loaded plugins
- `reset_plugins()` — clear registry (for testing)
- `scan(path)` — discover all plugins in a directory (via `core/registry.py`)

Full documentation: [Plugin System docs](../../website/src/content/docs/router/yaml-plugins.md)

## Security & Privacy Integration

### SecureTool (Mandatory)

Every tool in Router is wrapped in `SecureTool` — enforced at registration time:

- `required_permission`: auto-generated as `tool:{name}` (e.g., `tool:execute_acme_sql`)
- `bound_tenant`: tool only executes for its owning project (set from `project_id`)
- `_enforce_permission()` runs on **every** `_run()` / `_arun()` call
- `admin:all` permission bypasses tenant isolation (god-mode for dashboard)
- Fail-closed: no token → `PermissionError`, `ImportError` → `PermissionError`

### Three-Layer Registration Security

When security is enabled, `RegisterTools` enforces three layers sequentially:

| Layer | Check | Implementation |
|-------|-------|---------------|
| **A** | `project_id ∈ token.allowed_tenants` | Token tenant binding |
| **B** | `tools:register:{project_id}` permission | `has_registration_access()` |
| **C** | Redis project ownership record | `verify_project_owner()` |

`DeregisterTools` also enforces Layers A+B and cleans up `_stream_secrets`.

### Stream Authentication

- `RegisterTools` generates a per-registration, one-time `stream_secret`
- Secret stored in-memory (`_stream_secrets` dict) — consumed on first stream connect
- Reconnect requires re-registration → fresh secret (automatic rotation)
- Fail-closed: no stored secret → reject stream

### Environment-Aware Security Checks

- `config.security.environment` (from `CU_ROUTER_ENVIRONMENT` / `ENVIRONMENT`)
- Production/staging → `logger.critical()` when security disabled
- Development → `logger.warning()` (acceptable for local dev)

### Shield & Zero Tools
- **Shield pre-LLM guard**: `dispatcher_service.py` calls `self._guard.check_input()` before every LLM call
- **Shield tools**: `shield_scan`, `policy_check`, `compliance_check`, `audit_log` (auto-registered if contextunity.shield installed)
- **Zero tools**: `anonymize_text`, `deanonymize_text`, `check_pii`, `apply_persona` (auto-registered if contextunity.zero installed)
- **Dual-mode**: local (package import) or gRPC (`CU_SHIELD_GRPC_HOST` / `CU_ZERO_GRPC_HOST`)

### Error Message Hygiene
- HTTP API (`api/dispatcher.py`) returns generic `"Internal server error"` — NEVER `str(e)`
- gRPC errors use sanitized messages; details logged server-side
- `validate_dispatcher_access` is called ONCE per RPC (after payload parsing, with tenant_id)

## Running Router

```bash
cd services/router

# Run as API server
uv run contextunity.router serve --host 0.0.0.0 --port 8000

# Run tests
uv run --package contextunity.router pytest

# Check architecture compliance (no direct model usage in graphs)
uv run pytest tests/ -k "architecture"
```

## Key Config

```bash
CU_ROUTER_DEFAULT_LLM="openai/gpt-5-mini"
CU_ROUTER_FALLBACK_LLMS="anthropic/claude-sonnet-4,vertex/gemini-2.0-flash"
BRAIN_MODE="grpc"
BRAIN_GRPC_HOST="localhost:50051"
```

## Proto Reference

Router RPCs defined in `packages/core/protos/router.proto`.
Key methods: ExecuteDispatcher, StreamDispatcher, InvokeAgent, QueryMemory.

## Reasoning Models (gpt-5, o1, o3) Constraints
Reasoning models require special handling in routing architectures:
```python
is_reasoning_model = any(x in model_name.lower() for x in ["gpt-5", "o1-", "o3-"])

if is_reasoning_model:
    # Use max_completion_tokens (includes reasoning)
    # Temperature must be 1 (cannot customize)
    bind_kwargs = {"max_completion_tokens": 8000}
else:
    bind_kwargs = {"max_tokens": 2000, "temperature": 0.7}
```

## Error Handling for Fallback & Retry
Providers MUST convert SDK errors to proper types so fallback orchestrator and retry loop handle them correctly:
```python
from ..types import (
    ModelQuotaExhaustedError,    # → immediate fallback (no retry)
    ModelRateLimitError,         # → retryable (rate_limit trigger)
    ModelTimeoutError,           # → retryable (timeout trigger)
    ModelResponseFormatError,    # → retryable if opt-in (response_format trigger)
    ModelBudgetExceededError,    # → hard stop (no retry, no fallback)
)

try:
    response = await sdk.generate(...)
except SdkError as e:
    error_str = str(e).lower()
    if "quota" in error_str or "billing" in error_str:
        raise ModelQuotaExhaustedError(str(e), provider_info=provider_info)
    if "rate" in error_str or "too many requests" in error_str:
        raise ModelRateLimitError(str(e), provider_info=provider_info)
    raise
```

### Retry vs Fallback flow
```
FallbackModel.generate(request, budget_usd=0.50)
  └── for each candidate:
        ├── model.generate(request, retry_policy=...)
        │     └── BaseLLM retry loop
        │           attempt 1 → fail (retryable?) → backoff
        │           attempt 2 → fail (retryable?) → backoff
        │           attempt 3 → raise (retry exhausted)
        ├── success → track cumulative cost → check budget_usd
        ├── ModelBudgetExceededError → HARD STOP (no fallback)
        ├── catch ModelError → next candidate
        └── all exhausted → ModelExhaustedError
```

## Agent Wrapper Contract
- **Return type**: Node functions MUST return `dict` (partial state update).
- **Async steps**: If calling an async step, you MUST `await` it. Returning a coroutine object will crash LangGraph synchronization.

## Golden Path: Adding a New LLM Provider
1. **Create module**: `modules/models/llm/newprovider.py`
   - Subclass `BaseLLM`, implement `_generate()` and `_stream()`
   - Call `super().__init__(provider="newprovider", model_name=name)` — auto-wires identity, cost estimation, ProviderInfo
   - Convert SDK errors to `ModelRateLimitError`/`ModelQuotaExhaustedError`
2. **⚠️ CRITICAL: Add to BUILTIN_LLMS** in `modules/models/registry.py`:
   ```python
   BUILTIN_LLMS: dict[str, str] = {
       "newprovider/*": "contextrouter.modules.models.llm.newprovider.NewProviderLLM",
   }
   ```
   **Without this, the provider won't be found at runtime!**
3. **Add config**: Create settings in `core/config/sections/`
4. **Disable SDK retries**: Set `max_retries=0` in SDK — `BaseLLM.generate()` handles retries natively.
5. **Add tests**: `tests/unit/test_newprovider_llm.py`

## LLM JSON Parsing Constraint
LLM responses often contain markdown around JSON. Always strip it robustly before parsing:
```python
import re
import json

text = llm_response.text

# Try to find JSON array or object
match = re.search(r'\[\s*\{', text)
if match:
    start = match.start()
    depth = 0
    for i, char in enumerate(text[start:]):
        if char == '[': depth += 1
        elif char == ']': depth -= 1
        if depth == 0:
            json_str = text[start:start+i+1]
            break

    try:
        data = json.loads(json_str)
    except json.JSONDecodeError:
        data = fallback_method()
```


# ==========================================================================
# FILE: .agents/skills/contextunity-spatial-internals/SKILL.md
# ==========================================================================

---
name: contextunity-spatial-internals
description: "[ROADMAP] Architectural rules and constraints for ContextSpatial (Audio, VR, AR, and Vision Recognition engines). Not yet implemented."
---

# ContextSpatial Rules

## Role
ContextSpatial is the engine for immersive and natural interfaces, including Audio, VR, AR, and Vision Recognition.

## Core Responsibilities
1. **Audio Engine**: High-fidelity Speech-to-Text (STT) and Text-to-Speech (TTS).
2. **Spatial Anchors**: Handling 3D environment mapping and spatial coordinates (x, y, z).
3. **Vision Recognition**: Object recognition and environmental awareness for mixed reality.
4. **Immersion API**: Rendering 3D assets and spatialized audio (360 sound).

## Technical Standards
- **Low Latency**: Audio processing pipeline must remain under 500ms for natural conversation.
- **Modality-First**: All spatial/audio data must be wrapped in `ContextUnit` with the appropriate `modality` (`audio` or `spatial`).
- **Standardization**: Use **Silero VAD** for voice detection and **TresJS/Three.js** compatible data structures for spatial mapping.

## Integration Path
- **ContextRouter**: Receives audio streams and routes them to STT, then sends text to LLMs.
- **ContextBrain**: Provides spatial coordinates (Force-Directed Graph) for knowledge visualization.
- **ContextView**: Consumes spatial updates via WebSockets for AG-UI rendering.

## Constraints
- **Privacy**: No persistent storage of raw audio/video streams unless explicitly requested. Ephemeral processing only.
- **Performance**: High CPU/GPU intensive tasks (like Recognition) should be delegated to specialized workers if possible.


# ==========================================================================
# FILE: .agents/skills/contextunity-view-internals/SKILL.md
# ==========================================================================

---
name: contextunity-view-internals
description: Manage contextunity.view admin dashboard, MCP server, agent configs, and observability.
---

# View Operations Skill

Use this skill to manage the contextunity.view admin dashboard, MCP tools, agent configurations, and service observability.

## Architecture

```
services/view/src/contextunity/
├── service/
│   ├── admin_service.py     # AdminService gRPC (14 RPCs)
│   └── server.py            # gRPC server setup
├── api/
│   └── admin_client.py      # AdminClient SDK (Python client)
├── mcp/
│   └── server.py            # FastMCP tool server (20+ tools)
├── data/
│   └── brain_client.py      # BrainDataClient (Brain reader with Redis cache)
├── models.py                # Agent model (Django ORM)
├── admin.py                 # Django admin registration
├── tasks.py                 # Background tasks
├── monitoring/              # Health check aggregation
├── analytics/               # System analytics engine
└── healing/                 # Self-healing error recovery
```

## Running contextunity.view

```bash
cd services/view

# Django dev server
uv run python src/manage.py runserver

# MCP server (stdio mode — for Cursor/Claude Desktop)
uv run python -m contextunity.mcp.server

# MCP server (SSE mode — for web clients)
uv run python -m contextunity.mcp.server --sse --port 8101

# Run tests
uv run --package contextunity.view pytest
```

## AdminService RPCs

14 gRPC methods organized by category:

### Agent Management
- `ListAgents` — List agents with permissions and status
- `GetAgentConfig` — Get agent config by ID
- `UpdateAgentPermissions` — Update agent permission list
- `UpdateAgentTools` — Update allowed/denied tool lists
- `GetAgentActivity` — Activity log for last N hours

### Trace Observability
- `GetTraceDetails` — Full trace details from Brain
- `SearchTraces` — Search traces by service/agent/status/time
- `GetTraceLangfuse` — Langfuse URL cross-reference

### Memory Browsing
- `GetMemoryStats` — Real memory counts from Brain
- `BrowseMemory` — Browse episodic/entity memory across tenants

### Service Health
- `GetServiceHealth` — Aggregated health status
- `GetServiceMetrics` — Detailed metrics per service

## MCP Tools (20+)

FastMCP tools for AI-driven administration:

| Category | Tools |
|----------|-------|
| **Health** | `get_service_health`, `get_service_metrics`, `check_service_connectivity` |
| **Memory** | `get_memory_stats`, `get_memory_layer_stats`, `get_memory_usage`, `browse_memory` |
| **Agents** | `list_agents`, `get_agent_config`, `update_agent_permissions`, `get_agent_activity` |
| **Traces** | `get_trace_details`, `search_traces`, `get_trace_chain_of_thought`, `get_trace_langfuse` |
| **Analytics** | `get_system_analytics`, `get_error_analytics`, `get_performance_analytics` |
| **Healing** | `detect_errors`, `heal_service`, `get_healing_status` |

## Agent Model

Agent configs stored in View's Django DB (not Brain):

```python
from contextunity.models import Agent

# Query agents
agents = Agent.objects.filter(status="active", tenant_id="my_tenant")

# Agent has: agent_id, agent_name, service, agent_type, status,
#            permissions (JSON), allowed_tools (JSON), denied_tools (JSON),
#            config (JSON), tenant_id
```

Router caches these via `AgentConfigCache` (gRPC call to View on startup).

## Integration Points

- **Brain** — BrainDataClient reads traces, episodes, facts (Redis-cached)
- **Router** — AgentConfigCache pulls agent configs from View
- **All services** — health checks via direct gRPC
- **Langfuse** — cross-reference traces with external Langfuse dashboard (`LANGFUSE_HOST`, `LANGFUSE_PROJECT_ID`)

## Key Config

```bash
DJANGO_SETTINGS_MODULE=config.settings
DATABASE_URL=postgres://user:pass@localhost:5432/view
CU_BRAIN_GRPC_URL=localhost:50051
REDIS_URL=redis://localhost:6379
LANGFUSE_HOST=https://cloud.langfuse.com
LANGFUSE_PROJECT_ID=my-project
```


# ==========================================================================
# FILE: .agents/skills/contextunity-worker-internals/SKILL.md
# ==========================================================================

---
name: contextunity-worker-internals
description: Manage contextunity.worker Temporal workflows, schedules, and agent registry.
---

# Worker Operations Skill

Use this skill to manage Temporal workflows, schedules, and the agent registry.

## Architecture

```
services/worker/src/contextunity.worker/
├── __main__.py          # CLI: gRPC service (default) or --temporal worker
├── config.py            # WorkerConfig (Pydantic settings)

## ⚠️ CRITICAL Constraints: Worker Is Infrastructure Only
**ContextWorker MUST NOT contain business logic:**
- ✅ **Worker does**: Temporal execution, scheduling, agent lifecycle, gRPC service
- ❌ **Worker does NOT**: Product transformation, taxonomy rules, enrichment logic
Business logic belongs in domain projects (e.g. projects/traverse) or services. Worker only **orchestrates** these workflows natively using Temporal execution.
├── service.py           # gRPC WorkerService (StartWorkflow, GetTaskStatus, ExecuteCode)
├── schedules.py         # Temporal schedule management (create/list/pause/delete)
│
├── core/
│   ├── registry.py      # WorkerRegistry, ModuleConfig, plugin discovery
│   └── worker.py        # Temporal client setup, worker creation and runner
│
├── subagents/           # Sub-agent execution framework
│   ├── executor.py      # SubAgentExecutor (orchestrator with Brain recording)
│   ├── isolation.py     # IsolationManager, IsolationContext
│   ├── brain_integration.py  # Step recording to Brain
│   ├── local_compute.py # Sandboxed Python execution
│   ├── rlm_tool.py      # RLM tool integration
│   ├── monitor.py       # Execution monitoring
│   └── types.py         # SubAgentResult, SubAgentDataType
│
└── jobs/
    └── retention.py     # Data retention policies and cleanup
```

## Dual-Mode Operation

```bash
# gRPC service (default) — handles StartWorkflow, GetTaskStatus, ExecuteCode
python -m contextunity.worker

# Temporal worker — runs registered workflow/activity modules
python -m contextunity.worker --temporal

# Specific modules only
python -m contextunity.worker --temporal --modules harvest gardener
```

## gRPC RPCs

| RPC | Status | Description |
|-----|--------|-------------|
| `StartWorkflow` | ✅ Active | Routes to Temporal workflow by type (harvest, subagent, etc.) |
| `GetTaskStatus` | ✅ Active | Query workflow status by workflow_id |
| `ExecuteCode` | ⚠️ UNIMPLEMENTED | Sandboxed code execution (planned feature) |

## Module Registry

Temporal workflow modules register via `WorkerRegistry`:

```python
from contextunity.worker.core.registry import WorkerRegistry, ModuleConfig

registry = WorkerRegistry()
registry.register(
    name="harvest",
    queue="harvest-tasks",
    workflows=[HarvestWorkflow],
    activities=[download_feed, parse_products, store_products],
)
```

## Schedule Management

```bash
# Create default schedules for tenant
python -m contextunity.worker.schedules create --tenant-id myproject

# List all schedules
python -m contextunity.worker.schedules list

# Pause/trigger/delete
python -m contextunity.worker.schedules pause <schedule-id>
python -m contextunity.worker.schedules trigger <schedule-id>
python -m contextunity.worker.schedules delete <schedule-id>
```

## Running Worker

```bash
cd services/worker

# Run gRPC service
uv run python -m contextunity.worker

# Run Temporal worker
uv run python -m contextunity.worker --temporal

# Run tests
uv run --package contextunity.worker pytest
```

## Key Config

```bash
TEMPORAL_HOST=localhost:7233
TEMPORAL_NAMESPACE=default
BRAIN_ENDPOINT=localhost:50051
WORKER_PORT=50053
LOG_LEVEL=INFO
```

## Proto Reference

All Worker RPCs defined in `packages/core/protos/worker.proto`.
Key methods: StartWorkflow, GetTaskStatus, ExecuteCode.

## Security Notes

- `GetTaskStatus` validates token permissions but does NOT leak permission details in error messages
- Error messages use generic text; details are logged server-side
- SubAgentExecutor validates token expiration and `worker:execute` permission


# ==========================================================================
# FILE: .agents/skills/contextunity-workshop-internals/SKILL.md
# ==========================================================================

---
name: contextunity-workshop-internals
description: "Architectural rules and constraints for ContextWorkshop (IDE, Visual Builder, and Pulumi Automation)."
---

# ContextWorkshop Rules (The IDE)

## Role
ContextWorkshop is the visual development environment, control plane, and real-time debugger for the ContextUnity ecosystem.

## Core Responsibilities
- **Visual Builder**: Design and edit agent graphs using React Flow.
- **Infrastructure Orchestration**: Deploy and manage service infrastructure using the **Pulumi Automation API**.
- **Real-time Debugger**: Live tailing of logs and tracing of `ContextUnit` flows across services.
- **Evaluation**: Integrate with evaluation frameworks (Ragas, DeepEval) to test RAG quality.

## Technical Standards
- **FrontendStack**: React + React Flow.
- **BackendStack**: Python + Pulumi.
- **Aesthetic**: Premium, responsive interface following "clean design" principles.
- **Connectivity**: Uses ContextRouter as the communication gateway for agent management.

## Constraints
- **Separation of Logic**: The workshop manages the lifecycle and visualization but does not contain the business logic of the agents themselves.
- **Security**: Requires high-privilege credentials for Pulumi deployments, which must be handled with extreme care.


# ==========================================================================
# FILE: .agents/skills/create-contextunity-plan/SKILL.md
# ==========================================================================

---
name: create-contextunity-plan
description: "MANDATORY: Use for complex tasks, architectural decisions, and cross-service work. Creates plans in planner/plans/ — active/ for near-term, backlog/ for deferred. Plans embed actionable checklists and must reference phase docs and Linear milestones."
---

# Structured Planning & Execution for ContextUnity

## Overview

This skill defines the mandatory lifecycle for creating plans in the ContextUnity Planner.

**All plans live in `planner/plans/`**, not in `.agents/` or `services/`.
Plans contain the full context, rationale, and embedded execution checklist.
**No external `.agent/todo.md` files.**

## When to Activate

1. Task requires 3+ steps spanning multiple services or phases
2. User explicitly requests a plan
3. Architectural decision with cross-service impact
4. Refactoring structural contracts (gRPC, protocols, data models)
5. Feature that spans Phase 0–10 roadmap

## 1. Directory Structure — Where Plans Live

```
planner/plans/
├── active/                         ← Near-term work (may become Linear)
│   ├── H-platform-...md           ← High priority platform plans
│   ├── H-router-...md
│   ├── H-brain-...md
│   └── extensions/                 ← Extension plans (do not obscure core path)
├── backlog/
│   ├── deferred/                   ← Formed plans, not current
│   ├── ideas/                      ← Early sketches
│   └── research/                   ← Investigations
└── complete/                       ← Archived plans by area
    └── <area>/                     ← e.g. router, brain, platform
```

**Choose the right location:**
- `active/` — near-term, user wants execution soon, or needs Linear conversion
- `backlog/deferred/` — valid plan but not current focus
- `backlog/ideas/` — early stage, design sketches
- `backlog/research/` — investigation, comparison, review

## 2. Filename Convention

```
{priority}-{area}-{short-name}.md
```

Priority: `U-` (urgent), `H-` (high), `M-` (medium), `L-` (low), `R-` (research)

Example: `H-platform-contextunity-master-roadmap.md`

## 3. Required Frontmatter

```yaml
---
title: "Readable title"
priority: high          # urgent | high | medium | low | research | none
area: router            # router | platform | brain | shield | worker | forge | extensions | commerce
status: active          # active | backlog | complete
kind: plan              # plan | idea | research
source_path: ...        # original source if migrated (optional)
---
```

## 4. Master Plan Blueprint

```markdown
# [Feature Name]
**Initiative**: [Scope / Directory]
**Priority**: [High/Med/Low]
**Status**: 📋 Planning
**Phase**: [Phase 0–10 or cross-phase]

## 1. Context & Goal
- What are we building or modifying?
- **Rationale & Impact (MANDATORY)**: WHY? Value, performance, stability, debt removal.
  Explain *why*, not just *what*.

## 2. Boundaries & Invariants
- Which files and services are affected?
- What existing contracts (tokens, gRPC, protocols) must not break?
- Link relevant phase doc: `roadmap/phase-XX/phase-XX.md`

## 3. Execution Steps (Embedded ToDo)
Checklist with precise commands and code snippets. Use `[ ]` unchecked.
- [ ] **Phase 1: ...** (reasoning)
- [ ] **Phase 2: ...** (reasoning)

## 4. Related Tasks
Link Linear tasks or planner task docs:
- `roadmap/phase-00/tasks/cu-XXX-*.md`
- Linear issues

## 5. User Review Required
> [!IMPORTANT]
> Summarize high-risk changes or boundary crossings.
> Ask for explicit approval before writing code.
```

## 5. Present & Wait

Show the plan path and summary. **Stop and ask for approval.**
Do not write implementation code until the plan is approved.

## 6. Execute

Follow the embedded checklist. Check off `[x]` as you progress.
Use TDD. Run verifications. Reference phase and Linear docs as you go.

## 7. Promote to Linear (if needed)

Only from `plans/active/`:

1. Split plan into concrete phase tasks
2. Create Linear issues under the current phase project
3. Link Linear issue IDs in the plan's `# Related Tasks` section
4. Update plan status to `complete` when done

## 8. Close

1. All `[x]` checked — execution complete
2. Provide walkthrough summary to user
3. **Update docs**: phase doc, milestone, relevant reference
4. **Move to archive**: `planner/plans/complete/<area>/`
5. **MemPalace sync** (if paths changed):
   ```bash
   python3 .agents/skills/mempalace-files-changed/scripts/mempalace_sync.py
   ```

---

## Quick Reference

| Plan Type        | Location                                      |
|------------------|-----------------------------------------------|
| Near-term        | `planner/plans/active/`                       |
| Deferred         | `planner/plans/backlog/deferred/`             |
| Ideas            | `planner/plans/backlog/ideas/`                 |
| Research         | `planner/plans/backlog/research/`              |
| Completed        | `planner/plans/complete/<area>/`              |

| URL Route        | Pattern                                       |
|------------------|-----------------------------------------------|
| Active plan      | `/plans/active/<area>/H-*-*.md`              |
| Phase doc        | `/phase-00/phase-00.md`                       |
| Milestones       | `/phase-00/milestones.md`                     |
| Tasks            | `/phase-00/tasks/cu-XXX-*.md`                |

For full routing and structure details, see `planner/AGENTS.md`.

# ==========================================================================
# FILE: .agents/skills/django-template-debug/SKILL.md
# ==========================================================================

---
name: django-template-debug
description: How to debug and fix Django template rendering issues in Django projects
---

# View Template Debug Skill

Use this skill when Django templates in render incorrectly — showing literal `{{ }}` tags, broken layouts, or template parse errors.

## Root Cause: Tailwind Browser CDN

ContextView uses the **Tailwind CSS browser CDN** (`<script src="https://cdn.tailwindcss.com">`). This CDN scans the DOM client-side and **intercepts curly braces** `{{ }}` in class attributes and text content, preventing Django from rendering them correctly.

## The 4 Template Rules

### Rule 1: Never split `{{ }}` or `{% %}` across lines

Curly brace tags **MUST** be on a single line. Many code formatters (like Prettier or VS Code's default HTML formatter) try to wrap long lines by splitting these tags. In ContextView, this **WILL** break rendering because the Tailwind Browser CDN fails to parse split tags.

```html
<!-- ❌ BROKEN — tag split across lines -->
<span>{{ trace.timing_ms
    }}ms</span>

<!-- ❌ BROKEN — another common formatter split -->
<a href="...">
    {{
    trace.short_id }}</a>

<!-- ✅ CORRECT — always single line -->
<span>{{ trace.timing_ms }}ms</span>
<a href="...">{{ trace.short_id }}</a>
```

**Detection:**
```bash
cd services/view
python3 -c "
import re, glob
for fpath in glob.glob('src/templates/dashboard/*.html'):
    with open(fpath) as f:
        for i, line in enumerate(f, 1):
            stripped = line.rstrip()
            if re.search(r'\{\{[^}]*$', stripped) and '}}' not in stripped.split('{{')[-1]:
                print(f'{fpath}:{i}: {stripped[-80:]}')
"
```

**Fix:**
```bash
python3 -c "
import re, glob
for fpath in glob.glob('src/templates/dashboard/*.html'):
    with open(fpath) as f:
        content = f.read()
    original = content
    # Fix {{ }} and {% %} tags split across lines
    for pattern in [r'\{\{(?:[^}]|\}(?!\}))*\}\}', r'\{%(?:[^%]|%(?!\}))*%\}']:
        content = re.sub(
            pattern,
            lambda m: re.sub(r'\s+', ' ', m.group(0)),
            content, flags=re.DOTALL
        )
    if content != original:
        with open(fpath, 'w') as f:
            f.write(content)
        print(f'Fixed tags in: {fpath}')
"
```

### Rule 2: Never put `{{ }}` inside `class=` attributes

Tailwind CDN scans `class` attributes for utility classes. If it finds `{{ variable }}`, it corrupts the parsing for all `{{ bit }}` on the same line or nearby.

```html
<!-- ❌ BROKEN — Tailwind CDN intercepts {{ }} in class="" -->
<span class="cu-badge {{ trace.duration_class }}">{{ trace.timing_ms }}ms</span>

<!-- ✅ CORRECT — use {% if/elif %} for dynamic classes, but keep {% %} on one line -->
<span class="cu-badge {% if trace.timing_ms > 30000 %}cu-badge-rose{% else %}cu-badge-emerald{% endif %}">
    {{ trace.timing_ms }}
</span>
```

### Rule 3: ALWAYS use `|eq:` filter for comparisons (MANDATORY)

**NEVER use `==` in Django templates.** Django 5.x template parser requires spaces around `==`, but formatters, linters, and editors routinely strip them — causing `TemplateSyntaxError`. This applies to **ALL projects** (ContextView, CONTEXTMED/ContextMed, etc.).

Use the custom `|eq:` filter which is immune to formatting changes.

```html
<!-- ❌ FORBIDDEN — will break when formatter removes spaces -->
{% if status == "ok" %}selected{% endif %}
{% if period_filter == 'all' %}selected{% endif %}

<!-- ❌ ALSO BROKEN — Django 5.x rejects == without spaces -->
{% if status=="ok" %}selected{% endif %}

<!-- ✅ MANDATORY — use |eq: filter always -->
{% if status|eq:"ok" %}selected{% endif %}
{% if period_filter|eq:'all' %}selected{% endif %}
{% if period_filter|eq:p %}selected{% endif %}
```

**Detection of broken `==`:**
```bash
grep -rn '==[a-zA-Z"\x27]' src/templates/ | grep -v '!=' | grep '{%'
```

**Automated Fix (Replace `==` with `|eq:`):**
```bash
# Example logic: replace 'variable==value' or 'variable == value' with 'variable|eq:value'
# Note: Always verify brain_filters.py contains the 'eq' filter first.
python3 -c "
import re, glob
for fpath in glob.glob('src/templates/dashboard/*.html'):
    with open(fpath) as f:
        content = f.read()
    # Replace common selection patterns: if x == y or if x==y
    new_content = re.sub(r'\{%\s*if\s+([a-zA-Z0-9._]+)\s*==\s*([a-zA-Z0-9._\"'\'']+)\s*%\}',
                         r'{% if \1|eq:\2 %}', content)
    if new_content != content:
        with open(fpath, 'w') as f:
            f.write(new_content)
        print(f'Fixed comparisons in: {fpath}')
"
```

### Rule 4: Never put `{{ }}` directly as CSS values in `style=` attributes

CSS linters parse `style` attributes and flag `{{ variable }}` as **"property value expected"** — because Django template syntax isn't valid CSS. Use **CSS custom properties** (`--var`) instead: custom properties accept any token, so the linter stays quiet.

```html
<!-- ❌ BROKEN — CSS linter flags "property value expected" -->
<div class="bar" style="width: {{ pct }}%"></div>
<span style="color: {{ item.color }};">text</span>

<!-- ✅ CORRECT — use CSS custom properties -->
<!-- Option A: custom property + stylesheet rule -->
<style>
    .bar[style] { width: calc(var(--pct) * 1%); }
</style>
<div class="bar" style="--pct: {{ pct }}"></div>

<!-- Option B: for colors / simple values, set directly -->
<span style="--item-color: {{ item.color }}; color: var(--item-color);">text</span>

<!-- Option C: if only one dynamic value among static ones -->
<span style="font-weight: 700; --c: {{ item.color }}; color: var(--c);">text</span>
```

**Why this works:**
- `--pct: {{ value }}` is valid CSS — custom properties accept any value
- `calc(var(--pct) * 1%)` converts a bare number into a percentage
- `color: var(--c)` is valid CSS, so the linter is happy

**Detection:**
```bash
# Find Django vars used as CSS property values inside style=""
grep -rn 'style="[^"]*{{' src/templates/ | grep -v '\-\-'
```

**Automated Fix:**
```bash
python3 -c "
import re, glob, os
for fpath in glob.glob('src/templates/**/*.html', recursive=True):
    with open(fpath) as f:
        content = f.read()
    original = content
    # Fix: width: {{ var }}%  →  --pct: {{ var }}  (needs companion stylesheet rule)
    content = re.sub(
        r'style=\"width:\s*(\{\{[^}]+\}\})%\"',
        r'style=\"--pct: \1\"',
        content
    )
    # Fix: color: {{ var }};  →  --c: {{ var }}; color: var(--c);
    content = re.sub(
        r'(?<=[;\"])color:\s*(\{\{[^}]+\}\});',
        r'--c: \1; color: var(--c);',
        content
    )
    if content != original:
        with open(fpath, 'w') as f:
            f.write(content)
        print(f'Fixed inline styles in: {fpath}')
"
```

## Full Validation Script

Run this after ANY template change to verify all templates compile:

```bash
# For ContextView:
cd services/view && uv run python -c "
import django, os
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
django.setup()
from django.template.loader import get_template
templates = [
    'base.html', 'dashboard/index.html', 'dashboard/traces.html',
    'dashboard/trace_detail.html', 'dashboard/agents.html',
    'dashboard/agent_detail.html', 'dashboard/events.html',
    'dashboard/event_detail.html', 'dashboard/memory.html',
    'dashboard/memory_events.html', 'dashboard/agent_hierarchy.html',
]
ok = 0
for t in templates:
    try:
        get_template(t)
        print(f'✓ {t}')
        ok += 1
    except Exception as e:
        print(f'✗ {t}: {e}')
print(f'\n{ok}/{len(templates)} templates OK')
"

# For CONTEXTMED/ContextMed:
cd /path/to/contextmed && uv run python -c "
import django, os
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'contextmed.settings')
django.setup()
from django.template.loader import get_template
for t in ['base.html', 'chat/index.html', 'dashboard/index.html']:
    try:
        get_template(t)
        print(f'✓ {t}')
    except Exception as e:
        print(f'✗ {t}: {e}')
"
```

## When to Apply

- After generating templates with AI (they tend to split long lines)
- After refactoring templates
- After any template change that results in literal `{{ }}` showing in browser
- When Django throws `TemplateSyntaxError`
- **ALWAYS when writing `{% if %}` comparisons — use `|eq:` not `==`**
- When CSS linter reports **"property value expected"** on `style=` attributes containing `{{ }}`

## Key File Locations

| File | Purpose |
|------|---------|
| `services/cu/view/src/templates/` | ContextView dashboard templates |
| `cu-projects/contextmed/src/templates/` | CONTEXTMED/ContextMed templates |
| `*/templatetags/` | Custom filters including `|eq:` |


# ==========================================================================
# FILE: .agents/skills/enforce-security-model/SKILL.md
# ==========================================================================

---
name: enforce-security-model
description: ContextUnity security model — per-project signing (HMAC/Shield), token permissions, defense-in-depth, and project compliance. Use when implementing security features or auditing project integrations.
---

# ContextUnity Security Model

## When to Use This Skill

- Adding auth to a new service or project
- Debugging `PermissionError` / `PERMISSION_DENIED` gRPC errors
- Auditing token permissions for correctness
- Understanding per-project signing (HMAC vs Shield)
- Migrating from legacy shared-secret to per-project isolation

---


## Per-Project Signing (Always On)

Security is **always enforced**. There is no toggle.

| Mode | Conf | Signing | Permissions |
|------|------|---------|-------------|
| **Open Source** | `CU_PROJECT_SECRET` | HMAC (stdlib) | Self-declared by project |
| **Enterprise** | `services.shield.enabled` in manifest + `CU_SHIELD_GRPC_URL` | Ed25519 session tokens (Shield signs) | Shield policy controls |

**Removed:** `SIGNING_BACKEND`, `SECURITY_ENABLED`, `SECURITY_ENFORCEMENT`, `UnsignedBackend`, `EnforcementMode`.

```bash
# Generate HMAC secret for a project
python -m contextunity.core.cli.mint hmac

# Add to project .env
CU_PROJECT_SECRET=<generated>
CU_ROUTER_GRPC_URL=localhost:50050
```

---


## Architecture: Defense in Depth

```
Layer 6: ROUTER ────── Manifest-Driven Capability Stripping (Token Attenuation per-node)
Layer 5: DATABASE ───── PostgreSQL RLS (app.current_tenant per-query)
Layer 4: STORAGE ────── tenant_connection() context manager (fail-closed)
Layer 3: TOOL ──────── SecureTool.bound_tenant + required_permission
Layer 2: SERVICE ────── ServicePermissionInterceptor (gRPC boundary)
Layer 1: REGISTRATION ─ Three-Layer project ownership (token + granular perm + Redis)
```

**Manifest-Driven Capability Stripping:** Inside ContextRouter's LangGraph, every node execution is wrapped. Before invoking the LLM, the router automatically attenuates the in-memory token to grant *only* the scopes declared for that specific node in `contextunity.project.yaml` (e.g., `shield:secrets:read:<tenant>/api_keys/SPECIFIC_KEY`), dropping all other privileges. This limits the blast radius of any prompt injection attack.

Each layer operates **independently**. Bypassing one does NOT bypass the others.

---


## Token Basics

```python
import time
from contextunity.core.tokens import ContextToken
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.identity import get_tenant_id, get_project_id

# Service token (machine-to-machine)
token = ContextToken(
    token_id="my-service",
    permissions=("dispatcher:execute", "tool:execute_my_sql", "brain:read"),
    allowed_tenants=("my_tenant",),  # Empty = admin (all tenants)
)

# Use get_tenant_id() / get_project_id() from manifest (not env)
token = ContextToken(
    token_id=f"{get_project_id()}-service",
    permissions=(Permissions.ROUTER_INVOKE, Permissions.DISPATCHER_EXECUTE),
    allowed_tenants=(get_tenant_id() or "my-project",),
    exp_unix=time.time() + 3600,
)
```

### Canonical Permissions

| Permission | Who uses it | Grants |
|-----------|-------------|--------|
| `dispatcher:execute` | Project → Router | Call `ExecuteDispatcher` RPC |
| `tools:register:{project_id}` | Project → Router startup | Register tools for THIS project |
| `tool:execute_my_sql` | Project dispatch token | Execute specific tool by name |
| `tool:*` | ⚠️ Avoid in prod | All tools (logs warning) |
| `brain:read` | Any service reading Brain | Read knowledge/traces |
| `stream:executor` | Project stream token | Open ToolExecutorStream |

---


## Project Integration: Security Checklist

### ✅ Manifest-Driven Bootstrap

```python
# Identity comes from manifest, NOT env
from contextunity.core.sdk.identity import get_tenant_id, get_project_id

config = ProjectBootstrapConfig.from_env(manifest_path="contextunity.project.yaml")
register_and_start(config=config, tool_handler=my_handler)
# project_id, tenant_id cached from manifest
```

### ✅ Dispatch Token

```python
import time
from contextunity.core.tokens import ContextToken
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.identity import get_tenant_id, get_project_id

token = ContextToken(
    token_id=f"{get_project_id()}-service",
    permissions=(
        Permissions.ROUTER_INVOKE,
        Permissions.DISPATCHER_EXECUTE,
        f"tool:execute_{tool_name}",  # Specific, not tool:*
        Permissions.BRAIN_READ,
    ),
    allowed_tenants=(get_tenant_id() or "my-project",),
    exp_unix=time.time() + 3600,
)
```

### ✅ Channel Creation

```python
from contextunity.core.grpc_utils import create_channel_sync
channel = create_channel_sync(router_url)  # TLS-aware via GRPC_TLS_ENABLED
```

---


## Prompt Integrity (Tamper-Proofing)

LLM prompts are signed at bootstrap and verified at runtime. Content-addressable versioning provides zero-overhead prompt tracking.

### Flow

1. **SDK Bootstrap** (`_sign_prompt_integrity` in `sdk/bootstrap/manifest.py`): After `prompt_ref` resolution, each prompt text is hashed (SHA-256[:8] → `prompt_version`) and HMAC-signed (→ `prompt_signature`) using `CU_PROJECT_SECRET`.
2. **ArtifactGenerator**: Fields pass through into the Router registration bundle.
3. **SecureNode** (`secure_node.py`): Before LLM invocation, verifies `prompt_signature` against the actual prompt text. Mismatch → `TamperDetectedError` → `grpc.StatusCode.ABORTED`.
4. **Provenance**: `prompt:{llm_name}:{version}` recorded in execution trace.
5. **contextunity.view**: Renders `📝 v:a1b2c3d4` badge in trace step headers.

### When signing is skipped

- Node has no `prompt_ref` (tool nodes, routing nodes) — nothing to sign

---


## Key Files

| File | Purpose |
|------|---------|
| `contextunity.core/signing.py` | AuthBackend, HmacBackend, SessionTokenBackend, get_signing_backend |
| `contextunity.core/tokens.py` | ContextToken, TokenBuilder |
| `contextunity.core/permissions/` | has_tool_access, Permissions constants |
| `contextunity.core/token_utils.py` | serialize_token, parse_token_string, verify_token_string |
| `contextunity.core/security/interceptors.py` | ServicePermissionInterceptor (per-project verification) |
| `contextunity.core/sdk/bootstrap/` | register_and_start, set_signing_backend, _sign_prompt_integrity |
| `contextunity.core/sdk/prompt_integrity.py` | compute_prompt_version, sign_prompt, verify_prompt |
| `contextunity.router/cortex/graphs/secure_node.py` | Runtime prompt verification + provenance injection |

---


## References

- `plans/security_asymmetric_isolation.plan.md` — implementation plan
- `website/src/content/docs/core/security.md` — Security Integration (website source)
- `AGENTS.md` — Security section

---


# contextunity.shield Policy Management (Advanced)

## When to Use This Section

- You changed `contextunity.project.yaml` but the new permissions or tools are returning `PERMISSION_DENIED` or `Attenuation violation`.
- You need to register a new project's capabilities in the ContextUnity ecosystem.
- You are debugging token mismatches between what the project requests and what the Router allows.

## ⚠️ Core Concept: Zero-Trust Policy Sync

**Changing the `contextunity.project.yaml` manifest does NOT automatically update the project's permissions in the running system.**

By design in our Zero-Trust architecture, a project application (e.g., the Django backend) **cannot** unilaterally elevate its own privileges by altering its manifest and sending it to Shield. The policies enforced by `contextunity.shield` live inside `shield.db` and dictate what Session Tokens are issued to the project.

The policy must be **explicitly synchronized** by a top-level administrative process (like Ansible, a CI pipeline, or an administrator) using the `SHIELD_MASTER_KEY`.

## How to Synchronize a Project Policy

If you modified the permissions or `tools` in a project's `contextunity.project.yaml`, you must push these changes to Shield's database.

```bash
# 1. Point to the contextunity.shield gRPC service
export CU_SHIELD_GRPC_URL=localhost:50054

# 2. Provide the infrastructure master key (allows admin token minting)
export SHIELD_MASTER_KEY=your_base64_master_key_here

# 3. Run the synchronization command using contextunity.core admin CLI
uv run --package contextunity.core python -m contextunity.core.cli.admin sync-policy /path/to/project/contextunity.project.yaml
```

**Expected output:**
```
🔄 Syncing policy for 'contextmed' via gRPC to localhost:50054...
✅ Policy updated for 'contextmed'
```

### Applying the New Policy

After successfully syncing the policy, the running application might still be using a cached Session Token with the old permissions. 
**You must restart the project's application server (e.g., Django / FastAPI)** so that it abandons its cached session token and requests a fresh one from Shield.

## Troubleshooting Policies

### "Attenuation violation: requested permissions exceed parent scope"
**Symptom:** The `contextunity.router` graph execution fails with an error that `['tool:my_new_tool']` exceeds the parent scope.
**Cause:** 
1. The tool `my_new_tool` was not present in the project's policy in `shield.db` when the Session Token was minted.
2. The `contextunity.router`'s `TokenBuilder` tries to strip privileges down for a specific node execution but notices the project's master token doesn't even possess the requested privilege.
**Fix:** Run `sync-policy` for the project and **restart the project's web service**.

### "Shield: SyncProjectPolicy denied — invalid token"
**Symptom:** The `sync-policy` command fails with a cryptographic verification error.
**Cause:** The `SHIELD_MASTER_KEY` provided in the environment variable does not match the key that `contextunity.shield` was started with, or `contextunity.shield` was started without the master key and is in an inconsistent PKI state.
**Fix:** Verify `SHIELD_MASTER_KEY` matches the `.env.services` or `services/shield/.env` configuration, and ensure Shield was started successfully.

### "gRPC connection failed: StatusCode.UNAVAILABLE"
**Symptom:** The Sync CLI cannot reach Shield.
**Cause:** Shield is not running or `CU_SHIELD_GRPC_URL` is configured incorrectly.
**Fix:** Ensure Shield is running (e.g., via `./infrastructure/scripts/start_contextunity_services.sh shield` or `uv run python -m contextunity.shield`) and the port matches the environment variable.

## Token Attenuation Internals

Tokens start with broad policies (e.g., `tool:*`) and are systematically stripped down to specific execution scopes (e.g., `tool:medical_sql`) just before a LangGraph node executes an LLM call.

- **Storage:** Shield parses the tool names from `contextunity.project.yaml` (stripping execution suffixes like `:execute`) and stores the base string in `shield.db`.
- **Validation:** When `contextunity.router` wraps a graph node, it takes the project's broad Token and attempts to build an "Execution Token". If the exact requested capability (or a wildcard prefix like `tool:*`) exists in the broad Token, the Execution Token is successfully minted with the reduced scope.
---


# ContextUnity Project Registration Flow

The registration flow bridges the gap between an independent project application (e.g. Django) and the central ContextUnity infrastructure (`contextunity.router`, `contextunity.shield`).

When a project starts, it has a local `contextunity.project.yaml` manifest. The goal of registration is to securely notify the infrastructure about the project's identity, its allowed tools, and graph configurations.

There are two primary operation modes dictating how this flow works:

## 1. Open-Source Mode (HMAC-based)

In environments without `contextunity.shield`, projects rely on a shared symmetric key (`CU_PROJECT_SECRET`).

**Flow:**
1. **Bootstrap:** Project application calls `register_and_start` via the SDK.
2. **Key Loading:** SDK reads `CU_PROJECT_SECRET` from the environment.
3. **Registration:** SDK sends a gRPC `RegisterManifest` stream to `contextunity.router`.
4. **Authentication:** `contextunity.router` receives `x-context-token`, verifies it using the HMAC secret configured in its own environment, and registers the project's manifest in memory.
5. **Execution:** All subsequent requests (like LLM execution tasks) are signed via HMAC.

⚠️ **Limitations:** This mode lacks token attenuation, strict policy enforcement, and auditability.

## 2. Enterprise Mode (Shield / Ed25519)

When `contextunity.shield` is deployed, the system transitions to a zero-trust, capability-based security model using asymmetric cryptography (Ed25519). 

### Phase A: Administrative Policy Sync (The Pre-requisite)
Changing `contextunity.project.yaml` is not enough. The project's policy MUST be synchronized with `contextunity.shield`'s database by an administrator.

**How it works seamlessly via Ansible:**
We use a dedicated ansible playbook (`shield_register.yml`) executed on the `cu-shield` host itself where TLS certificates and `SHIELD_MASTER_KEY` are securely available.
From the project repository, you simply run:
```bash
./deploy.sh shield_register_project
```
Under the hood, this mints a transient administrative token and runs `uv run python -m contextunity.core.cli.admin sync-policy /path/manifest.yaml` via gRPC (over TLS) to `contextunity.shield`, storing the 15+ permissions natively.

### Phase B: Runtime Registration Flow
Once the policy is synced, the project can start safely:
1. **Initial Bootstrap:** Project SDK calls `register_and_start`.
2. **Session Minting:** Because `services.shield.enabled` is `true` in the manifest, the SDK makes a gRPC call to `contextunity.shield` to `IssueSessionToken`.
3. **Token Issuance:** `contextunity.shield` checks its database (populated in Phase A), signs an Ed25519 Session Token, and returns it to the project.
4. **Router Registration:** The SDK sends `RegisterManifest` to `contextunity.router` using the new Session Token in the `authorization` header.
5. **Transitive Trust:** `contextunity.router` extracts the Ed25519 token (kid format: `project:session-vN`). It recognizes Enterprise mode, fetches the public key from `contextunity.shield` (if not cached), and verifies the signature. 
   *(Note: The legacy `x-context-token` is still sent for identity enrichment, but the interceptors intelligently bypass HMAC warnings in Enterprise mode due to transitive trust).*
6. **Execution:** Nodes inside `contextunity.router` generate properly attenuated child tokens for individual tools before executing them via bidirectional streams.

## Common Debugging Scenarios

### "No HMAC secret found for project" (Warning log on Router)
If you see this warning during Enterprise startup, it means the `contextunity.router` interceptor incorrectly fell back into the HMAC path instead of honoring the Ed25519 session token. Check that `contextunity.core/security/interceptors.py` properly identifies the `kid` version as `session` and applies transitive trust to the identity token.

### "sqlite3.OperationalError: attempt to write a readonly database"
**Symptom:** `sync-policy` fails on the Shield host.
**Fix:** The `shield.db` file (and its directory) belongs to `root` but `contextunity.shield` runs as the `contextunity` user. Fix permissions:
`chown contextunity:contextunity /opt/contextunity.shield/data/shield.db && chmod 660 /opt/contextunity.shield/data/shield.db`

### "Delegation violation: requested permissions exceed parent scope"
**Symptom:** AI Analyst fails suddenly while trying to call a tool (e.g. `tool:medical_sql:execute`).
**Cause:** The policy inside Shield database is outdated. It lacks the newly appended tool from the project manifest.
**Fix:** Run `./deploy.sh shield_register_project` to update the permissions in Shield, then **restart the project web service** to flush its cached session token.


# ==========================================================================
# FILE: .agents/skills/find-skills/SKILL.md
# ==========================================================================

---
name: find-skills
description: Helps users discover and install agent skills when they ask questions like "how do I do X", "find a skill for X", "is there a skill that can...", or express interest in extending capabilities. This skill should be used when the user is looking for functionality that might exist as an installable skill.
---

# Find Skills

This skill helps you discover and install skills from the open agent skills ecosystem.

## When to Use This Skill

Use this skill when the user:

- Asks "how do I do X" where X might be a common task with an existing skill
- Says "find a skill for X" or "is there a skill for X"
- Asks "can you do X" where X is a specialized capability
- Expresses interest in extending agent capabilities
- Wants to search for tools, templates, or workflows
- Mentions they wish they had help with a specific domain (design, testing, deployment, etc.)

## What is the Skills CLI?

The Skills CLI (`npx skills`) is the package manager for the open agent skills ecosystem. Skills are modular packages that extend agent capabilities with specialized knowledge, workflows, and tools.

**Key commands:**

- `npx skills find [query]` - Search for skills interactively or by keyword
- `npx skills add <package>` - Install a skill from GitHub or other sources
- `npx skills check` - Check for skill updates
- `npx skills update` - Update all installed skills

**Browse skills at:** https://skills.sh/

## How to Help Users Find Skills

### Step 1: Understand What They Need

When a user asks for help with something, identify:

1. The domain (e.g., React, testing, design, deployment)
2. The specific task (e.g., writing tests, creating animations, reviewing PRs)
3. Whether this is a common enough task that a skill likely exists

### Step 2: Check the Leaderboard First

Before running a CLI search, check the [skills.sh leaderboard](https://skills.sh/) to see if a well-known skill already exists for the domain. The leaderboard ranks skills by total installs, surfacing the most popular and battle-tested options.

For example, top skills for web development include:
- `vercel-labs/agent-skills` — React, Next.js, web design (100K+ installs each)
- `anthropics/skills` — Frontend design, document processing (100K+ installs)

### Step 3: Search for Skills

If the leaderboard doesn't cover the user's need, run the find command:

```bash
npx skills find [query]
```

For example:

- User asks "how do I make my React app faster?" → `npx skills find react performance`
- User asks "can you help me with PR reviews?" → `npx skills find pr review`
- User asks "I need to create a changelog" → `npx skills find changelog`

### Step 4: Verify Quality Before Recommending

**Do not recommend a skill based solely on search results.** Always verify:

1. **Install count** — Prefer skills with 1K+ installs. Be cautious with anything under 100.
2. **Source reputation** — Official sources (`vercel-labs`, `anthropics`, `microsoft`) are more trustworthy than unknown authors.
3. **GitHub stars** — Check the source repository. A skill from a repo with <100 stars should be treated with skepticism.

### Step 5: Present Options to the User

When you find relevant skills, present them to the user with:

1. The skill name and what it does
2. The install count and source
3. The install command they can run
4. A link to learn more at skills.sh

Example response:

```
I found a skill that might help! The "react-best-practices" skill provides
React and Next.js performance optimization guidelines from Vercel Engineering.
(185K installs)

To install it:
npx skills add vercel-labs/agent-skills@react-best-practices

Learn more: https://skills.sh/vercel-labs/agent-skills/react-best-practices
```

### Step 6: Offer to Install

If the user wants to proceed, you can install the skill for them:

```bash
npx skills add <owner/repo@skill> -g -y
```

The `-g` flag installs globally (user-level) and `-y` skips confirmation prompts.

## Common Skill Categories

When searching, consider these common categories:

| Category        | Example Queries                          |
| --------------- | ---------------------------------------- |
| Web Development | react, nextjs, typescript, css, tailwind |
| Testing         | testing, jest, playwright, e2e           |
| DevOps          | deploy, docker, kubernetes, ci-cd        |
| Documentation   | docs, readme, changelog, api-docs        |
| Code Quality    | review, lint, refactor, best-practices   |
| Design          | ui, ux, design-system, accessibility     |
| Productivity    | workflow, automation, git                |

## Tips for Effective Searches

1. **Use specific keywords**: "react testing" is better than just "testing"
2. **Try alternative terms**: If "deploy" doesn't work, try "deployment" or "ci-cd"
3. **Check popular sources**: Many skills come from `vercel-labs/agent-skills` or `ComposioHQ/awesome-claude-skills`

## When No Skills Are Found

If no relevant skills exist:

1. Acknowledge that no existing skill was found
2. Offer to help with the task directly using your general capabilities
3. Suggest the user could create their own skill with `npx skills init`

Example:

```
I searched for skills related to "xyz" but didn't find any matches.
I can still help you with this task directly! Would you like me to proceed?

If this is something you do often, you could create your own skill:
npx skills init my-xyz-skill
```


# ==========================================================================
# FILE: .agents/skills/manage-deployments/SKILL.md
# ==========================================================================

---
name: manage-deployments
description: How to create Ansible deployment for ContextUnity projects. Covers playbooks, roles, secrets, Nginx hardening, and common pitfalls.
---

# Deploy Operations Skill

Use this skill when creating or modifying Ansible deployment scripts for any ContextUnity project (CONTEXTMED, future projects on `cu-projects`, or main CU services).

## Architecture — cu-projects Host

The `cu-projects` VM (192.168.77.130) hosts **multiple projects**. Each project gets:
- Its own system user, app directory (`/opt/<name>`), venv, and systemd service
- Its own Nginx site config (`sites-available/<name>.conf`)
- Its own database on an **external** PostgreSQL host (NOT local)

Shared infrastructure (Nginx, UFW, fail2ban, SSH hardening) is configured **once** per host.

```
cu-projects (192.168.77.130)
├── /opt/contextmed/       ← CONTEXTMED project
├── /opt/<next-project>/   ← future projects
├── Nginx (shared)
├── UFW (shared)
└── fail2ban (shared)

External services:
  → PostgreSQL on 192.168.77.161
  → ContextRouter on 192.168.77.124:50050
  → ContextBrain on 192.168.77.123:50051
  → ContextShield on 192.168.77.122:50054
```

## Reference Implementation

The CONTEXTMED deployment lives at `cu-projects/contextmed/ansible/`. Use it as a template.

## ⚠️ CRITICAL RULES — DO NOT SKIP

### 1. secrets.yml MUST be loaded via vars_files
Ansible does NOT auto-load extra YAML files from the inventory directory.
`ansible.cfg` points to `inventory/hosts.yml` — only that file is loaded as inventory.

```yaml
# ✅ CORRECT — in EVERY playbook that uses secrets
- name: My Playbook
  hosts: all
  become: true
  vars_files:
    - ../inventory/secrets.yml    # relative to playbook location

# ❌ WRONG — secrets.yml is never loaded, all vars are undefined
- name: My Playbook
  hosts: all
  become: true
  tasks: ...
```

### 2. PostgreSQL is NEVER local on cu-projects
Projects use external PG. Do NOT add a postgres role to the playbook.
- No `postgresql.service` dependency in systemd units
- DATABASE_URL points to `{{ postgres_host }}:{{ postgres_port }}`
- PG host/port defined in `hosts.yml`, password in `secrets.yml`

### 3. Nginx config is split into shared + per-project
Because the host runs multiple projects:
- `conf.d/security.conf` — rate-limit zones, server_tokens off (shared, once)
- `sites-available/00-default.conf` — default_server, reject unknown hosts (shared)
- `sites-available/<app_name>.conf` — per-project site config

Do NOT put `limit_req_zone` or `default_server` inside per-project configs.

### 4. contextcore must be synced separately
Projects depend on contextcore. The `install.yml` task must:
1. rsync contextcore to `/opt/cu/core/`
2. Patch `pyproject.toml` to replace workspace path with `/opt/contextcore`
3. Remove `[tool.uv.sources]` section
4. Install both contextcore and the project

### 5. .env file security
- Template mode MUST be `0600` (owner-only read)
- AUTH_MODE default MUST be `google`, never `none`
- DEBUG MUST be `False` in the template

### 6. gRPC TLS flag
`grpc_tls_enabled` goes in `hosts.yml` (config, not secret), and controls:
- Whether TLS cert files are deployed
- Whether TLS env vars appear in `.env`

## Ansible File Layout

```
ansible/
├── ansible.cfg                     # inventory = inventory/hosts.yml
├── deploy.sh                       # CLI helper script
├── inventory/
│   ├── hosts.yml                   # Non-secret config (IPs, ports, names)
│   └── secrets.yml                 # Vault-encrypted secrets
│   └── secrets.yml.example         # Template for secrets
├── playbooks/
│   ├── site.yml                    # Full stack (base + uv + app + nginx)
│   └── deploy.yml                  # Fast deploy (sync + install + django + restart)
└── roles/
    ├── base/                       # OS packages, user, UFW, fail2ban, SSH hardening
    │   ├── tasks/main.yml
    │   └── handlers/main.yml       # restart fail2ban, restart sshd
    ├── uv/                         # uv package manager install
    │   └── tasks/main.yml
    ├── app/                        # Application deploy
    │   ├── tasks/
    │   │   ├── main.yml            # orchestrator
    │   │   ├── sync.yml            # rsync code
    │   │   ├── install.yml         # contextcore + venv + pip install
    │   │   ├── django.yml          # migrate + collectstatic
    │   │   └── tls.yml             # gRPC mTLS certificates
    │   ├── templates/
    │   │   ├── env.j2              # .env file
    │   │   └── <name>.service.j2   # systemd unit
    │   ├── handlers/main.yml       # restart <service>
    │   └── files/certs/            # TLS certificate files
    └── nginx/
        ├── tasks/main.yml
        ├── handlers/main.yml       # reload nginx
        └── templates/
            ├── shared_security.conf.j2   # rate limits (shared)
            ├── default_server.conf.j2    # catch-all (shared)
            └── <name>.conf.j2            # per-project site
```

## Variable Split: hosts.yml vs secrets.yml

### hosts.yml (non-secret, committed to git)
```yaml
app_name, app_user, app_dir, app_domain
postgres_host, postgres_port, postgres_db, postgres_user
contextrouter_host/port, contextbrain_host/port, contextshield_host/port
grpc_tls_enabled
auth_mode
gunicorn_workers, gunicorn_port, gunicorn_timeout
```

### secrets.yml (encrypted, NOT in git)
```yaml
postgres_password
django_secret_key
openai_api_key
admin_emails
allowed_login_emails
google_client_id
google_client_secret
```

## Nginx Hardening Checklist

- [ ] `server_tokens off` (in shared conf)
- [ ] `default_server` returns 444 for unknown hosts
- [ ] Rate limiting: login (5r/s), chat/AI (2r/s), general (30r/s)
- [ ] Security headers: CSP, HSTS, X-Content-Type-Options, Permissions-Policy
- [ ] Block `.git`, `.env`, `.php`, `wp-admin` paths
- [ ] Block dangerous file types in `/media/` (`.py`, `.sh`, `.sql`, `.env`)
- [ ] Block dotfiles in `/static/`
- [ ] `client_max_body_size` set appropriately
- [ ] Long timeouts only on AI/chat endpoints, not globally

## Base Role Hardening Checklist

- [ ] UFW: allow SSH (22), HTTP (80), HTTPS (443), deny all rest
- [ ] fail2ban: nginx-http-auth + nginx-limit-req jails
- [ ] SSH: `PasswordAuthentication no`, `PermitRootLogin prohibit-password`

## Adding a New Project to cu-projects

1. Copy `contextmed/ansible/` structure as a template
2. Update `hosts.yml`: new `app_name`, `app_user`, `app_dir`, `app_domain`
3. Create new `secrets.yml` with project-specific secrets
4. Create new systemd service template (`<name>.service.j2`)
5. Create new Nginx site template (`<name>.conf.j2`)
6. DO NOT create new `shared_security.conf.j2` or `default_server.conf.j2`
7. Ensure the new project DB exists on the external PG host (192.168.77.161)
8. Run `site.yml` for full setup, then `deploy.yml` for updates

## Common Pitfalls Log

| Mistake | Impact | Fix |
|---------|--------|-----|
| `vars_files` not added to playbook | All secrets undefined, deploy fails or generates empty .env | Always add `vars_files: ../inventory/secrets.yml` |
| PostgreSQL role on cu-projects | Installs local PG, wastes resources, wrong DB URL | PG is external on 161, no postgres role |
| `default_server` in per-project nginx | Second project overwrites it, conflicts | Separate `00-default.conf` file |
| `limit_req_zone` in per-project nginx | Duplicate zone error when second project added | Shared `conf.d/security.conf` |
| `AUTH_MODE` defaults to `none` | Stage open without authentication | Default to `google` |
| contextcore path wrong in rsync | Deploy fails, deps can't install | Verify path from `role_path` to contextunity monorepo |
| `.env` file mode 0644 | Other users can read secrets | Mode must be `0600` |


# ==========================================================================
# FILE: .agents/skills/mempalace-files-changed/SKILL.md
# ==========================================================================

---
name: mempalace-files-changed
description: MemPalace vector database hygiene. Use this skill immediately after renaming, moving, or deleting any files in the workspace to prevent AI hallucination and sync drift.
---

# MemPalace Files Changed (Hygiene Protocol)

## Why This Matters
MemPalace serves as the global vector and knowledge graph for ContextUnity agents. It relies on the raw source file paths to index and retrieve memory context. 

If you rename, move, or delete a documentation artifact or code file, the old version remains inside MemPalace as an **obsolete "ghost" file**. This leads to:
- **Hallucinations**: Agents will retrieve rules or structures that no longer exist.
- **Stale Context**: Technical roadmaps and plans become desynchronized.

## The Protocol

**EVERY TIME** you perform file restructuring (rename, move, delete), follow these exact steps before concluding your task:

### 1. Purge Obsolete Ghosts
Execute the automated sync script which safely scans the entire MemPalace ChromaDB and purges any records whose `source_file` no longer exists on the local filesystem.

```bash
python3 .agents/skills/mempalace-files-changed/scripts/mempalace_sync.py
```

### 2. File New or Moved Content
The sync script strictly **deletes** obsolete files. It does not automatically index new content. 
If you **moved** a file, or if you **created a completely new file** (like a new plan, documentation, or code module), you MUST manually file it into the palace so other agents can discover it.

Use the MemPalace MCP tool `mempalace_add_drawer` to insert the raw verbatim text of the new document immediately after creating or moving it. After boundary-changing work, also append `.agent/lessons.md` or call `mempalace_diary_write` so memos stay aligned with the palace.

## When to Use This Skill
- You completely rewrote and moved an `X-fulldoc.md` into `website/`.
- You refactored a Python module and moved it to a different package.
- You merged or deleted completed plans inside `docs/plans/`.


# ==========================================================================
# FILE: .agents/skills/namespace-vigilance/SKILL.md
# ==========================================================================

---
name: namespace-vigilance
description: ContextUnity Namespace Vigilance — rules for PEP 420 namespaces and PyPI packages
---

# ContextUnity Namespace Vigilance

When working with packages, modules, or services in ContextUnity, you must adhere strictly to the following naming conventions to preserve the PEP 420 namespace structure and avoid corrupting downstream schemas or deployments.

## 1. Naming Conventions

*   **Internal Python Name**: All services and packages must use the `contextunity.*` namespace (e.g., `contextunity.core`, `contextunity.commerce.api`, `contextunity.view.dashboard`).
    *   **Prohibited**: `contextunity.commerce`, `contextunity.core`, `src.tasks`, `src.mcp`.
*   **PyPI Package Name**: All build artifacts published to PyPI must use the `contextunity-*` prefix (e.g., `contextunity-core`, `contextunity-commerce`).
    *   **Prohibited**: `contextunity.core`, `contextunity.core`.
*   **Django App Names**: Any AppConfig must define `name` strictly matching its python path: `name = 'contextunity.commerce.pim'`.

## 2. Django Migration / Schema Protection

**CRITICAL**: When migrating legacy apps (which were formerly standalone services) to the `contextunity.*` namespace, the *database tables must not be implicitly renamed*. 
If you rename `src.wiki` to `contextunity.commerce.wiki`, Django will attempt to look for a table named `wiki_...` instead of `src_wiki_...`.

**Solution**: You must explicitly set `label` in the `AppConfig` to match the legacy string value.

```python
from django.apps import AppConfig

class PIMConfig(AppConfig):
    name = "contextunity.commerce.pim"
    label = "src_api"  # PRESERVED LEGACY DB PREFIX
```

## 3. Tool Registration & Settings

*   **Federated Tools**: MCP sub-servers are no longer bundled. Instead, expose tools as plain async functions decorated with `@federated_tool(str)` from `contextunity.core.sdk.registry`. Let the consumer router handle transport.
*   **Configuration decoupling**: Shared packages (`packages/commerce`) must NEVER rely on `os.getenv` or `os.environ` for structural settings. All variables must be sourced either via explicitly documented parameters, or `getattr(settings, "...", ...)` when deployed as a Django App.

Failure to follow these protocols will break both integration downstream and `test-architecture` pipelines.


# ==========================================================================
# FILE: .agents/skills/platform-boundary/SKILL.md
# ==========================================================================

---
name: platform-boundary
description: Enforces the absolute boundary between contextunity.* platform packages and project-level domain logic (projects/*). Use when building or reviewing any package code.
---

# No Business Logic in Packages

## Rule: NEVER put business-specific values in package code

### What is Business Logic?
- **Project names** ("Pink Pony", "Traverse", "ValuesInAction")
- Tenant names ("pinkpony", "traverse", "mycompany")
- Domain-specific defaults (Ukrainian product types, specific categories)
- Customer data (API keys, URLs, endpoints)
- Locale-specific strings (prompt examples in specific languages)

### Where Business Logic Belongs
- **Environment variables** (`.env`, deployment config)
- **Config files** (TOML, YAML in deployment, NOT in package)
- **Database** (taxonomy tables, knowledge base)
- **External files** loaded at runtime (prompts/, ontology/)
- **`projects/` folder** (project-specific code lives ONLY there)

### Project Names Rule

❌ **FORBIDDEN** in core components:
```python
# In cu/router/cortex/graphs/news_engine/...
prompt = "You are the Showrunner for Pink Pony News Agency..."  # NO!
tenant_id = "pinkpony"  # NO!
```

✅ **CORRECT**:
```python
# Use placeholders or config
prompt = "You are the Showrunner for {agency_name}..."
tenant_id = config.tenant_id  # From environment/config

# Project-specific values in projects/pinkpony/
# pinkpony/config.py
AGENCY_NAME = "Pink Pony News Agency"
TENANT_ID = "pinkpony"
```

### Examples

❌ **WRONG** (in package code):
```python
class GardenerConfig:
    tenant_id: str = "traverse"  # Business-specific!

system_prompt = """
product_type = Куртка, Штани, Рюкзак  # Domain-specific examples!
"""
```

✅ **CORRECT**:
```python
class GardenerConfig:
    tenant_id: str = ""  # Must be set via config

# Load prompts from external files
prompt_path = config.paths.prompts / "ner_extraction.txt"
system_prompt = prompt_path.read_text()

# Load examples from taxonomy DB
product_types = await db.query("SELECT name FROM taxonomy WHERE domain='product_type'")
```

### Folder Boundary

Project-specific code lives ONLY in:
```
projects/
├── pinkpony/      # Pink Pony specific code
├── traverse/      # Traverse specific code
└── medical/       # Medical Analyst specific code
```

Core services (contextrouter, contextbrain, contextworker, etc.) MUST be generic.

### Enforcement
1. Config classes have NO business defaults (empty string, 0, None)
2. Prompts use placeholders (`{agency_name}`) or load from files
3. Examples loaded from taxonomy/DB
4. Environment variables define deployment context
5. **Grep check**: `grep -r "ProjectName" context*` should return nothing

### Why?
- Packages are reusable across projects
- Business logic changes without code changes
- Security: no secrets in git
- i18n: no locale lock-in
- Clean separation of concerns


# ==========================================================================
# FILE: .agents/skills/systematic-debugging/SKILL.md
# ==========================================================================

---
name: systematic-debugging
description: "MANDATORY: Framework for debugging issues in ContextUnity. Focuses on gRPC boundaries, tracing data flows, and preventing guess-and-check thrashing."
---

# Systematic Debugging in ContextUnity

ContextUnity is a complex ecosystem of loosely coupled gRPC services (`ContextRouter`, `ContextBrain`, `ContextShield`, etc.) running Temporal workflows and LangGraph agents. When a bug occurs, "guess-and-check" thrashing will usually break the architectural boundaries.

You MUST follow this systematic approach to debugging.

## Phase 1: Root Cause Analysis & Evidence Gathering

**Gather evidence before proposing fixes.**
Do not guess from the first line of a traceback. Do not immediately write code.

1. **Read The full Traceback**
   - ContextUnity exceptions inherit from `ContextUnityError` and use `grpc_error_handler`.
   - Look at the *source* service. Did `ContextRouter` crash because `ContextBrain` returned a `NOT_FOUND` RPC error?
   - Traceback is your map, not the destination.

2. **Instrument Boundaries (gRPC & Temporal)**
   - When the issue spans across multiple components (e.g. Django API → ContextRouter → LangGraph Node → ContextShield), you must inject logging *at the boundaries* first.
   - Example: Before assuming an LLM prompt is bad, log the exact `ContextToken` scopes and the payload entering the node.

3. **Trace Data Flow Upward**
   - Where does the bad value originate?
   - Trace up the call stack. Fix the source, not the symptom.

## Phase 2: Hypothesis & Minimal Testing

1. **Form a Single Hypothesis**
   - "I think `ContextRouter` is losing the DB tenant ID because the `ProjectBootstrapConfig` isn't passing it into the manifest compilation."
   - Be specific.

2. **Test Minimally**
   - Write a unit test, or use `ctx_shell` to execute a single CLI command confirming the state.
   - Do not bundle refactoring with your testing.

## Phase 3: Loop Protection (CRITICAL)

If a fix does not work, STOP.
Count: How many fixes have you tried?

- **If < 3 attempts:** Return to Phase 1, gather new logs, and form a NEW hypothesis.
- **If ≥ 3 attempts: STOP and question the architecture.**
  - If 3+ fixes failed, you are likely fighting a fundamental architectural constraint (e.g. Shield token validation, Python namespace isolation, or gRPC stream desync).
  - Escalate to your human partner. Provide: The error, the 3 attempted fixes, and your hypothesis on why the architecture prohibits this approach.

## Red Flags - STOP IMMEDIATELY

If you catch yourself thinking or saying:
- "Quick fix for now, investigate later"
- "Just try changing X and see if it works"
- "Add multiple changes, run tests"
- "I don't fully understand but this might work"
- "One more fix attempt" (when already tried 2+)

**These mean you must STOP and return to Phase 1.**

**Cross-Reference:** Always verify your fixes against `ContextCore rules` (see `contextunity_core_architecture`) to ensure you didn't bypass the `ContextUnit` protocol just to make a test pass.

# ==========================================================================
# FILE: .agents/skills/test-driven-development/SKILL.md
# ==========================================================================

---
name: test-driven-development
description: Test-Driven Development (TDD) rules for ContextUnity.
---

When developing or modifying `contextunity.*` packages or robust project integrations, you must adopt a strict Test-Driven Development workflow. Writing tests *after* the fact is forbidden unless explicitly approved by the human partner.

## TDD Cycle

1. **RED - Write a Failing Test First**
   - Write the exact behavior you want to see.
   - Run the test via `uv run pytest`.
   - **Verify it fails.** A test that passes before implementation proves nothing and is dangerous.

2. **GREEN - Minimal Code to Pass**
   - Write ONLY the code necessary to make the failing test green.
   - If it involves gRPC boundaries (e.g. `ContextRouter` talking to a tool), use the standard `unittest.mock.MagicMock` or `pytest-asyncio` stubs if no infrastructure is available. *Prefer real infrastructure if possible.*
   - If you need to verify gRPC exception handling, ensure `ContextUnityError` and `grpc_error_handler` behave correctly.

3. **REFACTOR - Clean Up**
   - Only refactor while the tests remain green.

<Good>
```python
async def test_tool_binding_requires_capability():
    with pytest.raises(ContextUnityError, match="Missing runtime execute capability"):
        await executor.invoke_tool("my_sql_tool", payload, token_with_schema_only)
```
*Tests exactly one architectural constraint explicitly.*
</Good>

<Bad>
```python
async def test_router_flow():
    result = await router.execute(payload)
    assert result is not None
```
*Vague, brittle, doesn't test edge cases.*
</Bad>

If you do any of the following, delete the code and start over:

- Writing implementation code before writing the test.
- "I'll test after implementation." (Tests-after answer "what does this do?", tests-first answer "what should this do?").
- The test passes immediately on the first run (you are testing existing behavior or testing a mock).
- The test fails but you don't know why.

This skill strictly augments `verification_before_completion`. You cannot mark any code change as verified if you did not write a failing test for it first.

## Mutation Testing (pytest-gremlins)

Mutation testing is the **quality gate** for all services. No test hardening task is complete until gremlins results are analyzed.

### Tool: pytest-gremlins

### Running

```bash
# Single service — full run with caching + parallel
pytest --gremlins --gremlin-cache --gremlin-parallel --gremlin-workers=4 \
       --gremlin-batch --gremlin-executor=fork --gremlin-report=console \
       -o "addopts=" -q services/shield/tests/

# Changed services only (pre-commit hook)
scripts/gremlins-changed.sh

# With HTML report
pytest --gremlins --gremlin-cache --gremlin-parallel --gremlin-workers=4 \
       --gremlin-batch --gremlin-executor=fork --gremlin-report=html \
       -o "addopts=" -q services/shield/tests/
```

### Interpreting Results

| Status | Meaning | Action |
|--------|---------|--------|
| **Zapped** (killed) | Test detected the mutation | ✅ Good |
| **Survived** | Mutation didn't break any test | Write test or classify as equivalent |
| **Error** | Mutation caused import/runtime error | Usually equivalent — verify manually |

### Performance

- Cold run: ~2 min per 500 mutants (4 workers)
- Cached (no code changes): ~8 seconds
- Coverage-guided: only runs relevant tests per mutant (1/N vs N/N)

### Configuration

pytest-gremlins is installed workspace-wide via root `pyproject.toml`. No per-service config needed.

Key flags:
- `--gremlin-cache` — skip unchanged code on re-runs
- `--gremlin-parallel` + `--gremlin-workers=N` — parallel execution
- `--gremlin-batch` — batch mode (reduces subprocess overhead)
- `--gremlin-executor=fork` — fork-based execution (fastest on Linux)


# ==========================================================================
# FILE: .agents/skills/tests-refactoring/SKILL.md
# ==========================================================================

---
name: test-refactoring
description: Test Refactoring rules for ContextUnity.
---

> Fewer strong tests over many shallow tests.
> Test **behavior**, never test **messages**.

## Setup

```bash
uv add --dev pytest pytest-xdist pytest-testmon pytest-picked pytest-cov pytest-gremlins pytest-randomly pytest-timeout
```

```toml
[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = ["-q", "--strict-markers", "--strict-config"]
markers = [
  "unit: fast isolated tests",
  "integration: database/filesystem/network tests",
  "e2e: full user/system flow tests",
  "slow: slow tests",
  "flaky: unstable tests that need investigation",
]
```

## Workflow

### 1. Baseline

```bash
uv run pytest --durations=30
```

Record: test count, failures, runtime, slowest tests. Never refactor blind.

### 2. Score each test

```text
+2 protects important behavior (denied/allowed, data integrity, state transition)
+2 fails when production code is meaningfully broken
+1 fast / covers edge case / documents behavior
-2 weak assertion (not None, status 200, len > 0) — but ONLY if stronger behavioral assert exists
-2 tests mock wiring instead of behavior
-2 duplicates another test / flaky / slow without reason
-1 tests implementation detail (error message text, log output, internal method name)
```

Decision: `3+` keep · `1-2` simplify/merge · `≤0` delete/rewrite · flaky → fix or quarantine

### 3. Classify assertions

**Behavioral assertions** — test what the system DOES:

```python
# Good: tests that permission is denied
assert result is not None              # denied (returned reason string)
assert result is None                  # allowed
assert result == "handler"             # request passed through
assert args[2] == grpc.StatusCode.UNAUTHENTICATED  # correct denial code
with pytest.raises(PermissionError):   # raises correct exception type
```

**Message assertions** — test what the system SAYS:

```python
# Bad: brittle, breaks on any text change, kills "equivalent" mutants
assert result == "missing permission: brain:write"
assert "token expired" in args[1]
with pytest.raises(SecurityError, match="targeting protected/local hostname"):
```

**Rule: never strengthen a behavioral assert into a message assert to chase kill rate.**
A mutant that changes `"missing permission: {perm}"` to `"XXmissing permission: {perm}XX"` is an *equivalent mutant* — it doesn't break security. Killing it makes tests brittle.

**Exception: `match=` in `pytest.raises` is acceptable** when the same exception type is raised for multiple distinct reasons and you need to verify the test triggers the *correct* code path (not just *any* exception). Even then, use a short keyword, not the full message.

### 4. Refactor

**Delete** tests that: only assert mock was called, only check `not None` when a stronger behavioral assert is possible, duplicate another test, test private details, pass when behavior is broken.

**Merge** repetitive cases:

```python
# Bad: test_slug_1(), test_slug_2(), test_slug_3() doing same thing
# Good:
@pytest.mark.parametrize(("value", "expected"), [
    ("Hello World", "hello-world"),
    ("Hello  World", "hello-world"),
])
def test_slugify(value, expected):
    assert slugify(value) == expected
```

**Replace MagicMock with high-fidelity fakes** for stateful dependencies:

```python
# Bad: MagicMock pretends to be Redis — any call "succeeds"
mock_redis = MagicMock()
mock_redis.get.return_value = b'{"key": "value"}'

# Good: FakeRedisDict enforces real JSON serialization and key patterns
class FakeRedisDict:
    def __init__(self):
        self._data = {}
    def set(self, key, value):
        self._data[key] = value
    def get(self, key):
        return self._data.get(key)
    def keys(self, pattern="*"):
        import fnmatch
        return [k for k in self._data if fnmatch.fnmatch(k, pattern)]
    def close(self):
        pass
```

FakeRedisDict catches mutations that MagicMock silently swallows: wrong key prefixes, broken JSON serialization, incorrect pattern matching.

**Use in-process servers for boundary tests:**

```python
# gRPC channel options test — runs in ~0.03s, no real network
@pytest_asyncio.fixture
async def echo_server(unused_tcp_port):
    server = grpc.aio.server()
    server.add_generic_rpc_handlers([EchoHandler()])
    server.add_insecure_port(f"127.0.0.1:{unused_tcp_port}")
    await server.start()
    yield f"127.0.0.1:{unused_tcp_port}"
    await server.stop(grace=0)

async def test_channel_accepts_large_payload(echo_server):
    channel = create_channel(echo_server)
    # 5MB payload exceeds default 4MB limit — proves options are applied
    response = await call(channel, b"x" * 5_000_000)
    assert response == b"x" * 5_000_000
```

If it runs under 0.5s in-memory, it's a unit test — keep it in the package. Don't exile fast tests to a separate integration suite.

### 5. Mutation testing (quality gate)

Mutation testing validates that tests catch real bugs. pytest-gremlins creates small source changes (mutants) and checks if tests fail.

> **NOT mutmut.** mutmut v3 is incompatible with PEP 420 namespace packages — it copies source to `mutants/` but editable installs always resolve the original, yielding 0% kill rate. pytest-gremlins uses **mutation switching** (instruments code in-place, toggles via env var) and works natively.

#### Running

```bash
# Single service — full run with caching + parallel
pytest --gremlins --gremlin-cache --gremlin-parallel --gremlin-workers=4 \
       --gremlin-batch --gremlin-executor=fork --gremlin-report=console \
       -o "addopts=" -q services/shield/tests/

# Changed services only (pre-commit hook)
scripts/gremlins-changed.sh
```

No per-service `pyproject.toml` config needed — pytest-gremlins is installed workspace-wide via root `pyproject.toml`.

Key flags:
- `--gremlin-cache` — skip unchanged code on re-runs (cold → cached: 44min → 10s)
- `--gremlin-parallel` + `--gremlin-workers=N` — parallel execution
- `--gremlin-batch` — batch mode (reduces subprocess overhead)
- `--gremlin-executor=fork` — fork-based execution (fastest on Linux)
- `-o "addopts="` — override default addopts to avoid flag conflicts

#### Interpreting results

| Status | Meaning | Action |
|--------|---------|--------|
| **Zapped** (killed) | Test detected the mutation | ✅ Good |
| **Survived** | Mutation didn't break any test | Write test or classify as equivalent |
| **Error** | Mutation caused import/runtime error | Usually equivalent — verify manually |

**Equivalent mutants (skip — do NOT write tests for these):**

```text
string constant ("foo" → "XXfooXX")        — error message text, nobody parses it
logger.info → logger.debug                  — log level is not behavior
decorator mutation (@staticmethod removed)  — usually equivalent
defensive code (except gaierror: pass)      — failsafe for impossible states
gRPC channel options (keepalive_time_ms)    — unless you have in-process boundary test
argparse CLI blocks (__main__)              — subprocess runner artifact, not logic gap
```

**Real mutants (strengthen test):**

```text
logic mutation (> → >=, True → False)       — fix: add boundary-value parametrized case
deleted return                               — fix: assert on return value
swapped function args                        — fix: use keyword args in test
condition negation (if x → if not x)         — fix: test both branches
```

**The trap: do NOT chase equivalent mutants to inflate kill rate.** A test that asserts `result == "missing permission: brain:write"` kills more mutants than `result is not None`, but it's testing the error message — not security. When someone refactors the message, the test breaks for no reason. That's brittleness, not strength.

Kill rate targets: security `>90%` (logic mutants only), domain `>80%`, infra `>60%`.

#### Baseline results (May 2026)

| Service | Tests | Mutants | Kill rate | Cold time |
|---------|------:|--------:|:---------:|----------:|
| Core    | 489   | 1,534   | **100%**  | 6m 8s     |
| Router  | 761   | 4,267   | **100%**  | 44m 30s   |
| Brain   | 338   | 2,639   | **100%**  | 12m 18s   |
| Worker  | 54    | 138     | **100%**  | 46s       |
| Shield  | 202   | 586     | **100%**  | 2m 7s     |

### 6. Validate

Run cheapest to most expensive:

```bash
uv run pytest --picked          # changed files only
uv run pytest --testmon         # affected tests only
uv run pytest -m unit -n auto   # all unit tests parallel
uv run pytest -n auto           # everything
scripts/gremlins-changed.sh     # mutation gate (last)
```

## Test Suite Shape

```text
70-85% unit/domain    — fast, isolated, behavior-focused
10-25% integration    — real boundaries (DB, filesystem, gRPC)
 1-5%  e2e            — critical user flows
```

**Integration ≠ slow.** In-process gRPC servers, FakeRedisDict, SQLite in-memory — these are all sub-second "integration" tests that belong in the package alongside unit tests. Only tests requiring real external services (actual Redis, real network, Docker) go in the root `tests/integration/` directory.

Rules:

```text
one behavior  → one test
one invariant → one parametrized test
one bug       → one regression test
one boundary  → one in-process integration test (if <0.5s, keep in package)
```

Avoid:

```text
one method → many shallow tests
one field  → separate trivial test
one mock   → separate test
coverage-driven test spam
kill-rate-driven message assertions
```

## Deletion Cases

Proven categories of tests safe to delete. Derived from 5 rounds of bulk pruning (354 tests removed, 35% reduction, zero regressions).

### Always delete

```text
Pydantic echo          — `test_frozen`, `test_rejects_extra_fields`, `test_forbid_extra`
                         Pydantic enforces these; not router logic.
Constructor defaults   — `Config()` then assert field == default_value.
                         Usage tests catch default changes.
Import/export audits   — `hasattr(module, "X")`, `assert "func" in __all__`.
                         Import sites and ruff catch missing exports.
Schema echo            — `ModelPart(text="x"); assert part.text == "x"`.
                         Re-states the model definition.
```

### Delete when duplicate exists

```text
Registration wiring    — `test_tool_registered`, `test_no_duplicate`, `test_requires_scope`
                         when `test_all_bindings_registered` already covers them.
Cross-file overlap     — `_resolve_tenant_id` tested in both helpers + contracts.
                         Keep behavioral version, delete reflection version.
Parametrized same-path — 5 tests with different inputs exercising the same branch.
                         Keep 2 boundary values, delete the rest.
Regex negative tests   — 3 reject tests where 1 + the accept test suffice.
```

### Delete with care (verify no coverage gap)

```text
Template YAML parroting — `test_has_3_nodes`, `test_edge_count`.
                          Mirrors the YAML file, not logic.
Prompt static content   — `assert "security" in system_prompt`.
                          Testing a string constant, not behavior.
Reflection contracts    — `hasattr(service, "check")`, `inspect.signature`.
                          Coupling to API shape, not behavior.
Config flag echo        — `DualReadHarness.should_run(enabled=False) == False`.
                          Tests the config model, not the harness logic.
Stdlib echo             — Testing `lru_cache`, `hmac.compare_digest`, `re.sub`.
                          The stdlib is not under test.
```


## Agent Protocol

```text
1. Baseline before editing (pytest --durations=30)
2. Score every suspicious test before touching it
3. Classify assertions: behavioral vs message — never promote message to behavioral
4. Prefer small diffs — never rewrite whole suite blindly
5. Delete weak tests, merge duplicates with parametrize
6. Replace MagicMock with high-fidelity fakes (FakeRedisDict, in-process servers)
7. Mark slow/integration/flaky explicitly
8. Run mutation testing as quality gate (pytest --gremlins)
9. Triage survived mutants: equivalent (skip) vs real (fix) — never chase kill rate
10. Validate cheapest first
12. Report results in format below
```

## Report Format

```markdown
## Summary
- Kept / Rewritten / Merged / Deleted:
- Marked slow/integration/flaky:
- Runtime before / after:
- Mutation kill rate (logic mutants only):

## Survived mutants
### Equivalent (skipped — not action items)
### Real (action items — need stronger tests)
## Why these tests remain
## Deleted / rewritten because
## Risks
```

# ==========================================================================
# FILE: .agents/skills/type-validation/SKILL.md
# ==========================================================================

---
name: type-validation
description: Enforces strict type-safety and contract integrity in ContextUnity code. Use when adding or refactoring Python code, fixing ty errors, replacing Any, hardening data models, or standardizing exception handling to core platform exceptions.
disable-model-invocation: true
---

# Type Validation

Apply this skill whenever code is changed in `packages/`, `services/`, `extensions/`, or shared project boundaries.

## Core Rules

1. Use platform contracts first.
2. Strengthen types at boundaries before touching internals.
3. Remove `Any` unless strictly unavoidable.
4. Validate dynamic inputs explicitly.
5. Use semantic `contextunity.core.exceptions` subclasses, never generic built-ins for platform failures.
6. Avoid abstraction leaks and cyclic imports; use contract modules (`Protocol`/`TypedDict`/interfaces) at boundaries.
7. Treat schema/helper extraction as default optimization: if 2+ files share shape/cast/bridge logic, extract a reusable contract/helper module.

## Mandatory Workflow

1. Run type-checker and capture errors.
2. Group fixes by boundary/domain (not random single-line edits).
3. For each fix:
   - select the narrowest correct type;
   - add runtime narrowing (`isinstance`, guards) for dynamic input;
   - replace generic exceptions with platform exceptions;
   - prefer existing contracts/models; create new ones only when needed.
   - check if repeated schema/cast/normalization logic should be extracted to `contracts.py`, `types.py`, or `bridges.py`.
4. Re-run lint + type-check.
5. Confirm no new suppressions were introduced (`type: ignore`, `pyright ignore`) unless unavoidable and justified inline.

## Typing Standards

- Prefer:
  - `TypedDict` for JSON-like payload shapes;
  - `Protocol` for behavior contracts;
  - `Mapping[...]` over `dict[...]` in read-only/covariant APIs;
  - `TypeAlias` for repeated semantic structures.
- Avoid:
  - untyped `dict`, `list`, `tuple`;
  - broad `object` payloads without narrowing;
  - implicit shape assumptions from external input.
- `Any` policy:
  - default: forbidden;
  - exception: isolated integration seams only;
  - every `Any` must have a short comment explaining why stronger typing is not feasible.

## Data and Contract Hygiene

- Reuse existing platform models/contracts where possible.
- Do not let `ContextUnit` shape drift or leak into ad-hoc dictionaries.
- Keep serialization/parsing contracts symmetric and explicit.
- If dict variance is an issue, switch API params from `dict` to `Mapping` where mutation is not required.
- At service boundaries, prefer explicit schemas (`TypedDict`/Pydantic/Protocol) over loose payload dicts.
- Treat contract reuse as default: before adding a new model, check existing `core` contracts and aliases first.

## Exception Standards

- Do not raise bare `Exception`, `ValueError`, `TypeError`, `RuntimeError`, `PermissionError` for platform/domain failures.
- Use semantically correct core exceptions (for example: configuration, security, platform service, redis connection, etc.).
- If catching broad exceptions from third-party libs, re-wrap into a proper `ContextUnityError` subclass with clear context.
- In gRPC handlers, always map failures through platform error handlers/registry and keep error semantics stable.

## Import and Abstraction Integrity

- If an import cycle appears:
  - do not suppress first;
  - extract shared interface/types to a boundary contract module;
  - update consumers to depend on the boundary module.
- Use local lazy imports only when needed for optional/heavy deps, not to hide architecture problems.
- If a module starts accumulating multiple cycle suppressions, extract a dedicated `contracts` boundary module.
- Repeated state-bridge casts must be centralized in helper bridges instead of copy-pasted inline casts.
- Prefer relative imports for intra-package references up to 3 levels (`.`, `..`, `...`). Use absolute imports only when crossing package boundaries or when relative form would exceed 3 dots.

## Required Architecture Checks

- Validate that `ContextUnit` envelope remains the single inter-service payload contract.
- Confirm no cross-layer leakage from `projects/*` into `contextunity.*` platform packages.
- When touching security/auth paths, ensure token/provider contracts remain project-scoped and fail-closed.

## Optimization Heuristics (While Fixing Types)

- Collapse duplicate shape aliases into shared `types.py` modules.
- Prefer **`contextunity.core.narrowing`** (`as_str`, `as_json_dict`, …) over repeated inline `cast(...)` blocks for bare `object`; use `sdk.payload.get_*` for L3 payload keys ([type-boundaries.md §4.5](../../docs/architecture/type-boundaries.md)).
- Replace repeated runtime key checks with schema validation when the same payload shape appears in 3+ places.
- Promote recurring cross-file conversion logic to dedicated helper bridges (e.g., `PlatformState -> AgentState/SqlState`), then reuse everywhere.

## Verification Commands

Run from repo root:

```bash
uv run ruff check <paths>
uv run ruff format --check <paths>
uvx ty check <paths>
```

For broader sweeps:

```bash
uvx ty check packages/core/src
```

## Done Criteria

- Lint clean.
- Type-check clean for touched scope.
- No new unjustified ignores.
- Contracts strengthened (not weakened).
- Exception semantics aligned with platform model.


# ==========================================================================
# FILE: .agents/skills/verification-before-completion/SKILL.md
# ==========================================================================

---
name: verification-before-completion
description: Use when about to claim work is complete, fixed, or passing, before committing or creating PRs - requires running verification commands and confirming output before making any success claims; evidence before assertions always.
---

# Agent Workflow & Orchestration Rules

These rules govern HOW the agent works — planning, delegation, self-improvement, and verification.

## 1. Planning Mode (MANDATORY for complex tasks)

**Rule**: Any task with **3+ steps** MUST begin with a plan before execution.

### Procedure
1. **Analyze** the request — identify scope, affected files, services, and risks.
2. **Write** a plan in `.agent/todo.md` (create if missing):
   ```markdown
   ## Task: <title>
   Date: <ISO date>
   Scope: <files/services affected>
   Risk: low | medium | high

   ### Steps
   - [ ] Step 1: ...
   - [ ] Step 2: ...
   - [ ] Step 3: ...

   ### Risks & Mitigations
   - Risk: ... → Mitigation: ...
   ```
3. **Show** the plan to the user and wait for approval before executing.
4. **Update** checkboxes as steps complete.
5. After completion, **summarize** what was done in a high-level reply.

### Exceptions (no plan needed)
- Simple typo fixes
- Answering knowledge questions
- Single-file, single-change edits (< 3 steps)

## 2. Sub-Agent Delegation Strategy

Use browser_subagent and parallel tool calls to preserve context window.

### When to Delegate
- **Research tasks**: "Find all usages of X across the codebase"
- **Parallel analysis**: Reading multiple files simultaneously
- **Repetitive operations**: Applying the same change to 5+ files

### Delegation Quality
Every delegation MUST define:
1. **Clear task** — what to do
2. **Return criteria** — when to stop and what to report back
3. **Expected output format** — structured data, not prose

```
❌ BAD:  "Research how auth works"
✅ GOOD: "Find all files importing from contextunity.core.tokens.
         Return: list of (file_path, imported_names, usage_context).
         Stop after scanning services/ directory."
```

## 3. Verification Before Completion (MANDATORY)

**NEVER mark a task as done without verification.**

### Verification Checklist
1. **Tests pass** — `uv run pytest` for affected services
2. **Linting clean** — `uv run ruff check .` shows no new errors
3. **Diff review** — mentally review the aggregate diff for consistency
4. **Architecture conformance** — `uv run pytest tests/test_architecture_conformance.py` if touching imports/protos
5. **No regressions** — verify adjacent functionality still works

### If verification fails
- Fix the issue immediately
- Re-verify
- Only after green status, report completion

## 4. Autonomous Bug Fixing

When encountering errors during task execution:

1. **Read the full traceback** — don't guess from the first line
2. **Identify root cause** — not symptoms. Ask "why does this happen?" at least twice
3. **Check if it's a known pattern** — search `rules/`, skills, and KI summaries
4. **Fix the root cause** — not a workaround
5. **Verify the fix** — run tests

### Loop Protection
If the same error recurs **3 times** after attempted fixes:
- **STOP** and report to the user
- Provide: error, attempted fixes, hypothesis for root cause
- Ask for guidance

## 5. Elegance Requirement

Before committing to an implementation, ask:

> "Is this the simplest correct solution, or am I introducing unnecessary complexity?"

### Decision Framework
| Question | If NO → |
|----------|---------|
| Can a junior dev understand this in 5 min? | Simplify |
| Does it follow existing patterns in the codebase? | Align with conventions |
| Are there fewer than 3 new abstractions? | Reduce indirection |
| Does it solve the problem without side effects? | Narrow the scope |

**NEVER** apply "hacky fixes" like:
- `# TODO: fix this later` without recording in `.agent/backlog.md`
- `try: ... except: pass`
- Monkey-patching
- Duplicate code instead of refactoring

## 6. Regression Analysis (MANDATORY before large refactors)

Before any change touching **3+ files** or **core infrastructure**:

1. **Map dependencies** — which services/modules depend on the code being changed
2. **Identify test coverage** — are there tests for the affected paths?
3. **Assess blast radius** — rate: Low (1 service) / Medium (2-3 services) / High (4+ or proto changes)
4. **Plan rollback** — know what "undo" looks like before starting

### Proto changes are HIGH risk by default
Any change to `protos/` files affects ALL downstream services. See `ContextCore` rules.

## 7. Task Progress Documentation

After every significant step:
1. **Update** `.agent/todo.md` with completed checkbox
2. **Brief summary** to the user — what was done, what's next
3. If switching between sub-tasks, **state the context switch explicitly**

## 8. Context Unity Specific: Service Start Verification

When working on service-level changes, verify the service starts:
```bash
# Standard start pattern for all services
cd services/<name>
uv run python -m <name>
```

If the service fails to start after your changes — this is a **blocking issue**. Fix before proceeding.


# ==========================================================================
# FILE: extensions/commerce/AGENTS.md
# ==========================================================================

# ContextCommerce — Agent Instructions

Domain layer: Enterprise Django PIM, catalogue schemas, Harvester (supplier integrations), data enrichment loops, and product matching engine.

**License Context**: Paid Commercial Enterprise Service 🔒

## Entry & Execution
- **Workspace**: `extensions/commerce/`
- **Application Execution**: standard Django commands (`uv run python manage.py runserver`).
- **Tests**: `uv run pytest tests/ -v` (set `DJANGO_SETTINGS_MODULE=config.settings` when needed).
- **Lint**: `uv run ruff check src/ tests/` → `uv run ruff format src/ tests/`

## Code Standards
You MUST adhere to [Code Standards](../../.agents/skills/code-quality/SKILL.md): 400-line limit, Pydantic strictness, `mise` sync, Ruff compliance.

## Architecture

```
src/contextunity/commerce/
├── catalogue/                # Canonical product domain (models, admin, search)
├── harvester/                # Supplier data ingestion (fetchers, transformers, models)
├── pim/                      # PIM admin views and templates
├── mcp/                      # FastMCP server (17+ tools: products, suppliers, matching, enrichment)
│   └── tools/
│       ├── gardener.py       # @federated_tool: export/normalize/deterministic_pass
│       ├── enrichment.py     # @federated_tool: export/update enriched products
│       └── matcher/          # @federated_tool: RLM bulk matching (rlm_bulk_match_node)
├── tasks/                    # Background tasks via Huey (Redis) — migrating to Worker/Temporal
├── modules/                  # Business logic pipelines (harvester, matcher, sync)
├── search/                   # Postgres full-text search
├── wiki/                     # Knowledge metadata (brands, technologies)
├── api/                      # REST API for AI enrichment/panels
└── core/                     # App config, ImageProcessor, translations
```

## Manifest-Driven Integration (MANDATORY KNOWLEDGE)

Commerce is fully decoupled from Router — **zero `contextunity-router` dependency** in `pyproject.toml`.

All AI logic is declared in `contextunity.project.yaml` with 5 graphs:

| Graph | Template | Federated tools (from template + toolkits) |
|-------|----------|-------------------------------------------|
| `gardener` | `yaml:gardener` | Gardener MCP tools (normalize, export, deterministic pass, etc.) |
| `enricher` | `yaml:enricher` | Enrichment MCP tools (export/update enriched product) |
| `writer` | `yaml:enricher` | Same toolkit as enricher; different `config.task` / prompts |
| `rlm_bulk_matcher` | `yaml:rlm_bulk_matcher` | Matcher MCP tools (RLM loop, exports, bulk link) |
| `rag` | `yaml:retrieval_augmented` | Platform/RAG tools only |

### Federated Tool Pattern
Domain-specific logic lives in `mcp/tools/` as `@federated_tool` handlers. Router calls them via BiDi gRPC during graph execution:
```
Router (LLM node) → BiDi stream → Commerce federated tool → returns data → Router continues
```

### Key files
- **`contextunity.project.yaml`** — manifest: graphs, `toolkits`, secrets, worker workflows (no legacy `router.tools` or graph-level `federated_tools`)
- **`mcp/tools/gardener.py`** — gardener federated tools (normalize, classify)
- **`mcp/tools/enrichment.py`** — enricher/writer federated tools (export, update)
- **`mcp/tools/matcher/node.py`** — RLM matcher node (BiDi brand iteration)

### TDD Enforcement
- `tests/router_graph/unit/gardener/test_federated_tools.py` — 12 tests enforcing manifest↔handler parity
- `tests/router_graph/unit/matcher/test_rlm_delegation.py` — 7 tests for RLM delegation + SPOT
- All 5 graphs validated via `test_manifest_all_graphs_resolve_to_templates()`

## Strict Boundaries
- **ZERO Router imports**: Commerce MUST NOT import from `contextunity.router.*`. All AI delegation via manifest.
- **Harvester vs Catalogue**: `harvester` models (`DealerProduct`) must NEVER leak raw supplier names into public `catalogue` schemas without an explicit `Matching` confirmation step.
- **Background Tasks**: Commerce currently uses **Huey** (Redis) for background tasks. Migration to Worker/Temporal via manifest `worker:` section is in Phase 4.
- **Django Integration**: Ensure any added commands or scripts load Django settings correctly via `os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")`.
- **i18n**: When dealing with multi-language texts, respect the local Django translation utilities.

## Configuration

| Variable | Description |
|----------|-------------|
| `DJANGO_SETTINGS_MODULE` | Django settings module (typically `config.settings`) |
| `DATABASE_URL` | Primary Commerce database connection string |
| `REDIS_URL` | Cache/background queue backend |
| `CU_ROUTER_GARDENER_MODEL_KEY` | API key for gardener graph LLM nodes |
| `CU_ROUTER_ENRICHMENT_MODEL_KEY` | API key for enricher graph LLM nodes |
| `CU_ROUTER_MATCHER_MODEL_KEY` | API key for RLM matcher graph |
| `OPENAI_API_KEY` | Provider key for OpenAI-backed models/tools |

## Golden Paths

### Add a New Federated Tool
1. Implement an async handler in `src/contextunity/commerce/mcp/tools/` with `@federated_tool("<name>")`.
2. Keep business logic in commerce modules/services — tool wrapper should stay thin.
3. Ensure manifest graph/template can resolve the binding via `toolkits`.
4. Add or update contract tests under `tests/router_graph/unit/`.

### Update Graph Manifest Safely
1. Edit `contextunity.project.yaml` graph map (`router.graph.<id>`).
2. Keep namespaced bindings for local graphs (`federated:...` / `platform:...`).
3. Do not add legacy `router.tools` or graph-level `federated_tools`.
4. Validate with bootstrap/manifest tests before deployment.

### Add a Matcher Flow Step
1. Extend matcher domain logic in `mcp/tools/matcher/` or `modules/matcher/`.
2. Preserve SPOT tenant boundaries and deterministic progress reporting.
3. Add test coverage for brand iteration + delegation behavior.

## Further Reading
- [Astro Docs: ContextCommerce](../../website/src/content/docs/extensions/commerce/index.mdx)
- [Graph Compiler & Templates](../../website/src/content/docs/router/graph-compiler.md)
- [Commerce Internals Skill](../../.agents/skills/contextunity-commerce-internals/SKILL.md)
- [Commerce Image Pipeline Skill](../../.agents/skills/commerce-image-pipeline/SKILL.md)
- [Commerce Gardener Graph Skill](../../.agents/skills/commerce-gardener-graph/SKILL.md)


# ==========================================================================
# FILE: extensions/rag/AGENTS.md
# ==========================================================================

# ContextRAG (`extensions/rag`) — Agent Instructions

## Role
Agnostic RAG and Chat HTTP Gateway serving the web frontend and Telegram bots.

## Entry & Execution
- **Run API**: `uv run contextunity-rag-api`
- **Run Bot**: `uv run contextunity-rag-bot`
- **Lint**: `uv run ruff check src/ tests/` (Task: `mise run api-lint`)
- **Test**: `uv run pytest` (Task: `mise run api-test`)

## Code Standards
Read `.agents/skills/code-quality/SKILL.md` before coding.
- **Pydantic V2 Only**: Keep validation in Pydantic models.
- **Async Execution**: Endpoints must be `async def`. Do not block the event loop.

## Boundaries
- **STRICT ROUTING**: `contextunity.rag` must invoke `ContextRouter` (`RouterClient` from `contextunity.core.sdk`) for ALL LLM integration. Look inside `api/routers/sessions.py` or `.bot/` — do *not* write raw `litellm` code inside the `rag` package. RAG is purely a data broker.
- **AGNOSTICISM**: Do not write specific business logic (e.g. Martinelli features, taxonomy generation, file extraction). Put generic logic here or pass it upstream to `router`.
- **Database**: `rag` maintains Local Context caching mapping users, sessions, and bookmarks in SQLite/PostgreSQL. Use `services/` layer abstraction, no raw SQL in endpoints.

## Config Table
| Variable | Usage | Required |
| -------- | ----- | -------- |
| `DB_TYPE` | `sqlite` or `postgres` | No |
| `POSTGRES_DSN` | Connection if `postgres` is used | In Prod |
| `TELEGRAM_BOT_TOKEN` | Enables the webhook bot handler | No |


# ==========================================================================
# FILE: extensions/spatial/AGENTS.md
# ==========================================================================

# ContextSpatial — Agent Instructions

Outer-world interaction layer: voice/telephony, geospatial intelligence, vision recognition, and AR/VR capabilities. All features are **planned**.

**Status**: Scaffold — package structure created, implementation planned.

## Entry & Execution
- **Workspace**: `extensions/spatial/`
- **Tests**: `uv run --package contextunity-spatial pytest`
- **Lint**: `uv run ruff check .`

## Code Standards
You MUST adhere to [Code Standards](../../.agents/skills/code-quality/SKILL.md): 400-line limit, Pydantic strictness, `mise` sync, Ruff compliance.

## Architecture

```
src/contextunity/spatial/
└── __init__.py              # Package scaffold only
```

## Planned Features
- **Voice & Telephony** — LiveKit SFU, native voice LLMs (OpenAI Realtime, Gemini Live), semantic interrupts
- **Geospatial** — PostGIS queries, proximity search, geocoding, GeoJSON ContextUnit extension
- **Vision & Recognition** — Image-based search, OCR, document understanding
- **AR/VR** — Spatial computing with ContextBrain knowledge overlays

## Strict Boundaries
- **ContextUnit Protocol**: All gRPC communication uses `ContextUnit` envelope.
- **Config-First**: Use `SpatialConfig`. No direct `os.environ`.
- **Infrastructure ONLY**: No business logic in this service.

## Further Reading
- [Astro Docs: Spatial Roadmap](../../website/src/content/docs/roadmap/spatial.md)
- [Spatial Operations Skill](../../.agents/skills/contextunity-spatial-internals/SKILL.md)


# ==========================================================================
# FILE: packages/cli/AGENTS.md
# ==========================================================================

# AGENTS.md — ContextUnity CLI

## Purpose

The CLI package (`packages/cli`) is the **unified developer entry point** for the ContextUnity platform. It orchestrates local services, manages configuration, and provides data migration tools.

**Package**: `contextunity-cli` (`contextunity.cli` namespace)
**Entry point**: `contextunity` binary (via `pyproject.toml [project.scripts]`)
**Framework**: [Typer](https://typer.tiangolo.com/) + [Rich](https://rich.readthedocs.io/)

## Strict Boundaries

### What CLI owns
- Command definitions and argument parsing (`main.py`)
- Local service lifecycle orchestration (`local_supervisor.py`)
- Configuration skeleton generation (`commands/config.py`)
- User-facing output formatting (Rich console)

### What CLI does NOT own
- **Storage logic** — delegates to `contextunity.brain.storage.portable` and `contextunity.brain.storage.sqlite`
- **Service implementation** — calls factory functions (`create_local_brain()`, `create_local_router()`, `create_local_worker()`)
- **Business logic** — zero domain logic lives here
- **Configuration parsing** — delegates to `contextunity.core.config`

### Import rules
```python
# ✅ Correct: lazy imports inside command functions
@app.command()
def brain_export():
    from contextunity.brain.storage.portable import BrainPortableArchiveWriter

# ❌ Wrong: top-level imports of heavy dependencies
from contextunity.brain.storage.portable import BrainPortableArchiveWriter  # at module level
```

All heavy imports (`brain`, `router`, `worker`, `view`) MUST be lazy (inside functions). Only `typer`, `rich`, and `contextunity.core` are imported at module level.

## Module Map

```
packages/cli/src/contextunity/cli/
├── __init__.py              # __version__ only
├── main.py                  # Typer app + all commands
│   ├── app                  # Root Typer app
│   ├── local_app            # contextunity local ... sub-app
│   ├── up()                 # Reads cli.yaml → resolves target → delegates
│   ├── local_up_command     # Calls LocalSupervisor.run_forever()
│   ├── local_brain_export   # Export SQLite → Portable Archive v1
│   ├── local_brain_validate # Validate archive before import
│   ├── local_create_view_admin  # Django createsuperuser
│   ├── status()             # Redis service discovery
│   └── version()            # Print __version__
├── local_supervisor.py      # LocalSupervisor class
│   ├── start_grpc_servers() # Brain + Router + Worker (async)
│   ├── start_view_service() # Django subprocess on :8300
│   └── shutdown()           # Graceful: terminate + stop(grace=3)
└── commands/
    └── config.py            # config init / config show
        ├── config_init()    # Creates YAML skeleton in ~/.contextunity
        └── config_show()    # Prints resolved paths + found configs
```

## Service Factory Paths

| Service | Import path | Function |
|---------|-------------|----------|
| Brain | `contextunity.brain.service.local` | `create_local_brain()` |
| Router | `contextunity.router.service.local` | `create_local_router()` |
| Worker | `contextunity.worker.local` | `create_local_worker()` |

All three factories follow the same naming pattern: `<package>.local` with a `create_local_<service>()` function.

## Command Architecture

### Execution flow for `contextunity up`

```
User runs: contextunity up
  ↓
main_callback(--config-dir) → sets CU_CONFIG_DIR env
  ↓
up() → reads contextunity.yml via load_service_config("contextunity", fallback_dirs=CLI_DIRS)
  ↓ target == "local"
local_up_command() → asyncio.run(LocalSupervisor().run_forever())
  ↓
LocalSupervisor:
  1. create_local_brain()  → SQLite-backed gRPC Brain (port 50051)
  2. create_local_router() → LangGraph-backed gRPC Router (port 50052)
  3. create_local_worker() → Huey-backed gRPC Worker (port 50053)
  4. subprocess: Django View on :8300 (CU_LOCAL_MODE=1)
  5. await SIGINT/SIGTERM → graceful shutdown
```

### Execution flow for `contextunity local brain-export`

```
User runs: contextunity local brain-export -t my-tenant
  ↓
local_brain_export(output, tenant, db_path)
  ↓
SqliteVecStorageBackend(db_path) → opens SQLite file
  ↓
BrainPortableArchiveWriter(output_dir).export(store, tenant_ids)
  ↓
Writes: manifest.json + records.jsonl + embeddings.jsonl
  ↓
Prints summary: tenants, record counts per type
```

### Execution flow for `contextunity local brain-validate`

```
User runs: contextunity local brain-validate ./brain-export-v1
  ↓
BrainPortableArchiveReader(archive_path).validate()
  ↓ errors?
  ├── errors → prints list, exit(1)
  └── clean  → prints manifest summary
```

## Key Dependencies

| Dependency | Usage |
|-----------|-------|
| `contextunity.core.config` | Read YAML configs, `get_env()` |
| `contextunity.core.exceptions` | `ConfigurationError` |
| `contextunity.core.discovery` | `discover_services()` for `status` |
| `contextunity.brain.storage.portable` | Archive writer/reader for `brain-export`/`brain-validate` |
| `contextunity.brain.storage.sqlite` | `SqliteVecStorageBackend` for local DB |
| `contextunity.brain.service.local` | `create_local_brain()` factory |
| `contextunity.router.service.local` | `create_local_router()` factory |
| `contextunity.worker.local` | `create_local_worker()` factory |

## Agent Rules

1. **No business logic in CLI** — commands are thin wrappers that call platform APIs.
2. **Lazy imports** — heavy dependencies inside functions, not at module level. `main.py` must stay importable without Brain/Router/Worker installed.
3. **No direct database access** — use `SqliteVecStorageBackend` or `BrainPortableArchiveWriter`, never raw SQL.
4. **No `os.getenv()` for managed settings** — use `contextunity.core.config.get_env()`.
5. **Error handling** — catch `ConfigurationError` explicitly; show user-friendly Rich messages, then `raise typer.Exit(1)`.
6. **No commit/push without approval** — per global AGENTS.md rules.
7. **400-line limit** — `main.py` must stay under 400 lines. If it grows, extract new subcommands into `commands/`.
8. **Test with** `uv run contextunity --help` and `uv run python -c "from contextunity.cli.main import app"` for import smoke.
9. **Target resolution is fail-closed** — unknown targets (including `stack:*`) must fail with an error, not silently fall back to local mode.
10. **Blueprint config key wins** — use `cli.default_target` in `contextunity.yml`, not `cli.default_up_target`.


# ==========================================================================
# FILE: packages/core/AGENTS.md
# ==========================================================================

# ContextUnity Core — Agent Instructions

Kernel: shared types (`ContextUnit`, `ContextToken`), gRPC contracts (Protobufs), signing backends, authorization engine, service SDKs, and centralized exceptions.

## Entry & Execution
- **Workspace**: `packages/core/`
- **Proto compilation**: `uv run python scripts/build_protos.py` (from monorepo root). NEVER edit `*_pb2.py` files.
- **Tests**: `uv run --package contextunity-core pytest`
- **Lint**: `uv run ruff check .`

## Code Standards
You MUST adhere to [Code Standards](../../.agents/skills/code-quality/SKILL.md): 400-line limit, Pydantic strictness, `mise` sync, Ruff compliance.

## Architecture

```
src/contextunity/core/
├── manifest/                    # Declarative Layer
│   ├── models.py                # ContextUnityProject (Pydantic schema)
│   ├── router.py                # RouterNode, RouterEdge, GraphConfig models
│   ├── generators.py            # ArtifactGenerator (manifest → bundles)
│   ├── helpers.py               # Canonical parse_tool_ref, TOOL_REF_RE
│   └── examples/                # Canonical manifest examples
│
├── sdk/                         # Runtime Layer (clients + bootstrap)
│   ├── bootstrap/               # Project bootstrap (package)
│   │   ├── api.py               # bootstrap_standalone(), bootstrap_django()
│   │   ├── client.py            # Client factory
│   │   ├── helpers.py           # Bootstrap utilities
│   │   ├── loop.py              # Event loop management
│   │   └── manifest.py          # Manifest-driven bootstrap
│   ├── clients/                 # Service clients
│   │   ├── brain/               # BrainClient (modular)
│   │   │   ├── base.py          # Connection, channel
│   │   │   ├── knowledge.py     # Search, Upsert, GraphSearch, KG
│   │   │   ├── commerce.py      # Commerce operations
│   │   │   ├── memory.py        # Episodic + entity memory
│   │   │   └── traces.py        # Agent execution traces
│   │   ├── router.py            # RouterClient (gRPC)
│   │   └── worker.py            # WorkerClient (gRPC)
│   ├── streaming/               # BiDi streaming
│   │   ├── bidi.py              # ToolExecutorStream transport
│   │   └── heartbeat.py         # Stream heartbeat
│   ├── config.py                # ProjectBootstrapConfig (validated env)
│   ├── identity.py              # get_project_id(), get_tenant_id()
│   ├── contextunit.py           # ContextUnit (Pydantic model)
│   ├── models.py                # SecurityScopes, UnitMetrics, CotStep
│   ├── prompt_integrity.py      # HMAC prompt signing/verification
│   └── tools.py                 # @federated_tool decorator
│
├── authz/                       # Unified Authorization Engine
│   ├── engine.py                # authorize(), AuthzDecision, VerifiedAuthContext
│   ├── access_manager.py        # AccessManager
│   ├── context.py               # AuthContext
│   └── __init__.py              # get_auth_context(), set_auth_context()
│
├── security/                    # Security Infrastructure
│   ├── interceptors.py          # ServicePermissionInterceptor (base)
│   └── utils.py                 # Security helpers
│
├── permissions/                 # Permission Registry
│   ├── constants.py             # Permissions class, NAMESPACE_PROFILES
│   ├── inheritance.py           # PERMISSION_INHERITANCE, expand_permissions
│   ├── access.py                # has_tool_access, has_graph_access, etc.
│   ├── policy.py                # Permission policies
│   └── validation.py            # Permission validation
│
├── token_utils/                 # Token utilities (package)
│   ├── serialization.py         # serialize_token, parse_token_string
│   ├── grpc.py                  # gRPC metadata extraction
│   ├── http.py                  # HTTP header extraction
│   ├── sdk.py                   # SDK token helpers
│   └── public_key.py            # Public key utilities
│
├── tokens.py                    # ContextToken, TokenBuilder
├── signing.py                   # SigningBackend, HmacBackend, SessionTokenBackend
├── ed25519.py                   # Ed25519Backend
├── config.py                    # SharedConfig, SharedSecurityConfig
├── logging.py                   # setup_logging, get_contextunit_logger
├── exceptions.py                # ContextUnityError hierarchy, ErrorRegistry
├── discovery.py                 # Redis-based service registration
├── grpc_utils.py                # Channel creation, TLS
├── interfaces.py                # BaseTransformer ABCs
│
├── cli/                         # CLI tools
│   ├── main.py                  # CLI entrypoint
│   ├── mint.py                  # Key generation (hmac, shield, redis, rotate)
│   └── validate.py              # Manifest validation
│
├── *_pb2.py                     # Generated: gRPC stubs (7 protos)
└── *_pb2_grpc.py                # Generated: gRPC stubs

protos/
├── brain.proto                  # BrainService (17 RPCs)
├── worker.proto                 # WorkerService (3 RPCs)
├── router.proto                 # RouterService
├── admin.proto                  # AdminService
├── shield.proto                 # ShieldService
├── zero.proto                   # ZeroService
└── contextunit.proto            # Base ContextUnit definition
```

## Strict Boundaries
- **ZERO Business Logic**: Core is purely infrastructure. No project names, tenant IDs, or domain terms.
- **Minimal Dependencies**: Only `grpcio`, `protobuf`, `pydantic`. Heavy deps (`kms`, `cryptography`) via lazy imports.
- **Proto Stability**: Proto fields MUST be appended, never deleted or renumbered.
- **Config-First**: All env vars through `SharedConfig`/`SharedSecurityConfig`. No `os.getenv()` outside config modules.
- **Exception Hierarchy**: All exceptions extend `ContextUnityError`. Use `ErrorRegistry` for gRPC mapping.
- **Import Pattern**: Services import from `contextunity.core`, never copy protos locally.

## gRPC Envelope
ALL gRPC RPCs use `ContextUnit` as the universal message type:
```protobuf
rpc Search(contextunity.core.ContextUnit) returns (stream contextunity.core.ContextUnit);
```
Domain-specific data goes in `payload` dict. This unifies the protocol across all 8 services.

## Authorization Engine
Single `authorize()` function in `authz/engine.py`:
```python
from contextunity.core.authz import authorize, get_auth_context
auth_ctx = get_auth_context()
decision = authorize(auth_ctx, permission="brain:write", tenant_id="my_project")
if decision.denied:
    context.abort(grpc.StatusCode.PERMISSION_DENIED, decision.reason)
```

## Signing Backends
Auto-detected during bootstrap — no configuration toggles:
- `SessionTokenBackend` (Enterprise): `services.shield.enabled=true` + `CU_SHIELD_GRPC_URL`
- `HmacBackend` (Open Source): `CU_PROJECT_SECRET` set
- **No UnsignedBackend. No SECURITY_ENFORCEMENT. Security is always on.**

## Configuration

| Variable | Description |
|----------|-------------|
| `LOG_LEVEL` | Logging level (INFO default) |
| `REDIS_URL` | Redis connection for discovery |
| `CU_PROJECT_SECRET` | HMAC secret (Open Source) |
| `CU_SHIELD_GRPC_URL` | Shield endpoint (Enterprise) |
| `REDIS_SECRET_KEY` | Redis encryption key (`false` for dev) |
| `OTEL_ENABLED` | OpenTelemetry toggle |

## Golden Paths

### Adding a Proto Field
1. Edit `.proto` in `protos/` — ALWAYS append, never renumber
2. Run `uv run python scripts/build_protos.py`
3. `uv sync` in consuming services
4. Update conformance tests

### Adding a New Exception
1. Create class extending `ContextUnityError` in `exceptions.py`
2. Register in `ErrorRegistry` with gRPC status mapping
3. Add to `__init__.py` public exports

### Adding a Permission
1. Add constant to `permissions/constants.py`
2. If inheritable, add to `PERMISSION_INHERITANCE` in `inheritance.py`
3. Update service `RPC_PERMISSION_MAP` where consumed
4. Update conformance tests

### Adding a CLI Command
1. Create function in `cli/` using existing patterns
2. Register in CLI entrypoint
3. Document in `mise` task runner

## Further Reading
- [Astro Docs: ContextCore](../../website/src/content/docs/core/)
- [Core Skill](../../.agents/skills/contextunity-core-architecture/SKILL.md)
- [Namespace Vigilance Skill](../../.agents/skills/namespace-vigilance/SKILL.md)
- [Service Contracts Skill](../../.agents/skills/contextunity-core-architecture/SKILL.md)


# ==========================================================================
# FILE: services/brain/AGENTS.md
# ==========================================================================

# ContextBrain — Agent Instructions

Knowledge layer: vector storage, knowledge graphs, taxonomy hierarchies, and episodic agent memory.

## Entry & Execution
- **Workspace**: `services/brain/`
- **Run**: `uv run python -m contextunity.brain`
- **Tests**: `uv run --package contextunity-brain pytest`
- **Lint**: `uv run ruff check .`

## Code Standards
You MUST adhere to [Code Standards](../../.agents/skills/code-quality/SKILL.md): 400-line limit, Pydantic strictness, `mise` sync, Ruff compliance.

## Architecture

```
src/contextunity/brain/
├── service/
│   ├── server.py              # gRPC server with interceptor stack
│   ├── brain_service.py       # Main BrainService (mixin composition)
│   ├── interceptors.py        # BrainPermissionInterceptor
│   ├── helpers.py             # Token/tenant validation
│   ├── payloads.py            # Pydantic validation for all gRPC payloads
│   └── handlers/              # Domain-specific handlers
│       ├── knowledge.py       # Search, upsert, graph
│       ├── memory.py          # Episodic/entity memory
│       ├── traces.py          # Agent execution traces
│       ├── taxonomy.py        # Taxonomy CRUD
│       ├── commerce.py        # Commerce/verification
│       └── blackboard.py      # Blackboard read/write (Flat Memory)
├── storage/postgres/
│   ├── store/                 # Mixin pattern
│   │   ├── base.py            # Connection management
│   │   ├── search.py          # Vector search (pgvector)
│   │   ├── graph.py           # Knowledge graph CRUD
│   │   ├── episodes.py        # Memory
│   │   ├── blackboard.py      # Blackboard storage
│   │   └── taxonomy.py        # Categories (ltree)
│   └── schema.py              # DDL definitions
├── storage/duckdb_store.py    # In-memory analytical engine (OLAP, commerce verification)
├── storage/graph/cognee.py    # Graph knowledge via Cognee
├── ingestion/rag/             # RAG pipeline & NLP processors
├── journal.py                 # DuckDB-powered agent journal
└── core/
    ├── config/                # BrainConfig (Pydantic settings)
    ├── exceptions.py          # ContextbrainError → ContextUnityError
    └── registry.py            # Component registry
```

## Strict Boundaries
- **ContextUnit ONLY**: All gRPC calls use `ContextUnit` from `contextunity.core`. No domain-specific proto messages.
- **No Naked SQL**: All PostgreSQL access through `storage/` abstraction layer. Never raw SQL in handlers.
- **Security Non-Negotiable**: `BrainPermissionInterceptor` must be active. All handlers validate tokens via `validate_token_for_read/write`.
- **Tenant Isolation**: `tenant_id` is physically enforced via PostgreSQL RLS. Every query sets `SET LOCAL app.current_tenant`.
- **Strict Payloads**: Brain payload models use Pydantic `extra="forbid"` and require explicit `tenant_id` for tenant-scoped RPCs.
- **Exception Hierarchy**: All exceptions extend `ContextUnityError`. Use `@grpc_error_handler` / `@grpc_stream_error_handler`.

## gRPC Interface
Proto definitions: `packages/core/protos/brain.proto`

| Handler | Methods | Location |
|---------|---------|----------|
| Knowledge | Search, Upsert, GraphSearch, CreateKGRelation | `handlers/knowledge.py` |
| Memory | AddEpisode, GetRecentEpisodes, UpsertFact, GetUserFacts, GetEpisodeStats | `handlers/memory.py` |
| Taxonomy | GetTaxonomy, SyncTaxonomy, UpsertTaxonomy | `handlers/taxonomy.py` |
| Commerce | MatchDuckDB, GetPendingVerifications, SubmitVerification | `handlers/commerce.py` |
| Blackboard | WriteBlackboard, ReadBlackboard | `handlers/blackboard.py` |
| Traces | LogTrace, GetTraces | `handlers/traces.py` |

**Client usage**:
```python
from contextunity.core import BrainClient
client = BrainClient(host="localhost:50051")
results = await client.search("winter jacket", limit=10)
```

## Security & Authorization
Two-layer defense:
1. **Interceptor** (`BrainPermissionInterceptor`): RPC → permission mapping (e.g., `Search` → `brain:read`)
2. **Handler** (`validate_token_for_read/write`): Tenant binding + resource-level authorization

```python
from contextunity.brain.service.helpers import validate_token_for_read

async def Search(self, request, context):
    unit = parse_unit(request)
    token = extract_token_from_context(context)
    validate_token_for_read(unit, token, context)
```

## Configuration

| Variable | Description |
|----------|-------------|
| `BRAIN_DATABASE_URL` | PostgreSQL connection string |
| `BRAIN_PORT` | gRPC server listening port |
| `BRAIN_TENANTS` | Comma-separated allowed tenants |
| `EMBEDDER_TYPE` | `openai` or `local` |
| `OPENAI_API_KEY` | Required if embedder is `openai` |
| `PGVECTOR_DIM` | Must match embedder (1536 OpenAI / 768 Local) |
| `REDIS_URL` | Embedding cache (falls back to in-memory LRU) |

All config accessed via `contextunity.brain.core.get_core_config()`. No `os.getenv()`.

## Golden Paths

### Adding a Database Table
1. Define schema in `storage/postgres/schema.py`
2. Create migration: `uv run alembic revision -m "add_table_name"`
3. Add storage mixin in `storage/postgres/store/`
4. Apply: `uv run alembic upgrade head`

### Adding/Modifying a gRPC Method
1. Edit `protos/brain.proto` in `packages/core/`
2. Regenerate stubs: `uv run python scripts/build_protos.py`
3. `uv sync` to pick up updated types
4. Implement handler in `service/handlers/`, expose via `brain_service.py`

### ContextUnit Protocol
- Always populate `unit.provenance` with transformation context
- Always require and enforce `unit.payload.tenant_id` for tenant-scoped RPCs

## Further Reading
- [Astro Docs: ContextBrain](../../website/src/content/docs/brain/)
- [Brain Operations Skill](../../.agents/skills/contextunity-brain-internals/SKILL.md)


# ==========================================================================
# FILE: services/router/AGENTS.md
# ==========================================================================

# ContextRouter — Agent Instructions

AI Gateway and Agent Orchestration: LangGraph agents, LLM provider routing, Graph Compiler, RAG pipeline, tool dispatch, and protocol adapters.

## Entry & Execution
- **Workspace**: `services/router/`
- **Run**: `uv run python -m contextunity.router` (gRPC) or `contextunity.router serve` (API)
- **Tests**: `uv run --package contextunity-router pytest`
- **Lint**: `uv run ruff check .`

## Code Standards
You MUST adhere to [Code Standards](../../.agents/skills/code-quality/SKILL.md): 400-line limit, Pydantic strictness, `mise` sync, Ruff compliance.

## Architecture

```
src/contextunity/router/
├── modules/
│   ├── models/                    # LLM registry + providers
│   │   ├── base.py                # BaseModel → BaseLLM hierarchy + retry loop
│   │   ├── types.py               # ModelRequest, ModelType, error types
│   │   ├── registry/              # ModelRegistry, FallbackModel (budget_usd)
│   │   └── llm/                   # 12 providers: openai, anthropic, vertex, groq, perplexity, rlm, ...
│   ├── retrieval/rag/             # RAG pipeline (3 modules)
│   ├── providers/storage/         # BrainProvider
│   ├── tools/                     # LLM tool registry
│   │   ├── security_tools.py      # Shield tools (auto-discovered)
│   │   ├── privacy_tools.py       # Zero tools (auto-discovered)
│   │   └── brain_memory_tools.py  # Memory tools
│   ├── connectors/                # Data source connectors
│   └── protocols/                 # A2A, AG-UI adapters
│
├── cortex/                        # AI orchestration core
│   ├── graphs/                    # LangGraph agents
│   │   ├── dispatcher.py          # Central graph router (builtin_graphs dict)
│   │   ├── dispatcher_agent/      # Dispatcher agent
│   │   ├── compiler/              # ⭐ Graph Compiler Engine
│   │   │   ├── builder.py         # build_from_template(), build_local_graph()
│   │   │   ├── template_loader.py # YAML → Pydantic validation (TemplateDefinition)
│   │   │   ├── platform_registry.py  # PlatformToolRegistry singleton
│   │   │   ├── validation.py      # DAG validation, cycle detection
│   │   │   ├── topology.py        # Edge auto-completion, tool ref parsing
│   │   │   ├── node_factory.py    # Node compilation dispatch (type → executor)
│   │   │   ├── state.py           # Condition routing, create_condition()
│   │   │   ├── node_executors/    # Per-type node execution (llm, agent, platform, federated)
│   │   │   └── platform_tools/    # 22 platform tool modules (one per capability)
│   │   │       ├── __init__.py    # Registry init: register_all_platform_tools()
│   │   │       ├── extract.py, intent.py, retrieve.py, ground.py  # RAG pipeline
│   │   │       ├── generate.py, reflect.py, suggest.py, no_results.py  # RAG output
│   │   │       ├── synthesizer.py, visualize.py, formatter.py, memory.py  # SQL + utility
│   │   │       ├── content.py     # 7 universal content tools (router_classify, etc.)
│   │   │       ├── rlm.py         # RLM processing (router_rlm_process)
│   │   │       ├── language.py    # Grammar/spelling (language_tool_check)
│   │   │       ├── brain.py       # Brain search + memory tools
│   │   │       ├── shield.py      # Shield scanning tools
│   │   │       ├── worker.py      # Worker workflow tools
│   │   │       ├── zero.py        # Zero privacy tools
│   │   │       └── web_search.py  # Web search grounding
│   │   ├── dispatcher_agent/      # Multi-agent dispatcher graph
│   │   └── states/                # Shared graph state schemas
│   ├── templates/                 # ⭐ YAML graph templates (5 built-in)
│   │   ├── retrieval_augmented.yaml  # Unified RAG + SQL analytics
│   │   ├── gardener.yaml             # Product normalisation pipeline
│   │   ├── enricher.yaml             # Product enrichment pipeline
│   │   ├── rlm_bulk_matcher.yaml     # RLM-based bulk matching
│   │   └── news_pipeline.yaml        # News processing pipeline
│   ├── utils/                     # Shared utilities
│   │   └── messages.py            # format_conversation_history() — centralised message formatting
│   ├── services/graph/            # GraphService (modular)
│   ├── runners/                   # Graph entry points
│   └── prompting/                 # Prompt management
│
├── service/                       # gRPC service (mixin-based)
│   ├── dispatcher_service.py      # DispatcherService (composes mixins)
│   ├── server.py                  # gRPC server setup
│   ├── payloads.py                # Request/response payloads
│   ├── helpers.py                 # Error response factory (type-aware sanitization)
│   ├── security.py                # validate_dispatcher_access
│   ├── graph_registration.py      # Graph compilation and registry management
│   ├── registration_auth.py       # Three-layer tenant auth for registration
│   ├── stream_executors.py        # StreamExecutorManager (bidi routing)
│   ├── tool_factory.py            # Tool instantiation for compiled graphs
│   └── mixins/                    # execution, registration, stream, persistence
│
├── core/                          # Configuration and infrastructure
│   ├── config/                    # RouterConfig (Pydantic sections)
│   ├── plugins.py                 # Plugin manifest + PluginContext (capability-gated registration)
│   ├── registry.py                # Graph + tool registry + scan()
│   └── ...                        # flow_manager, memory, brain_token, state, types, interfaces
│
├── api/                           # REST/HTTP API (FastAPI)
└── cli/                           # CLI commands
```

## Strict Boundaries
- **Model Registry ONLY**: All LLM calls go through `model_registry`. FORBIDDEN: direct provider imports in `cortex/graphs/`.
- **ContextUnit Protocol**: All data crossing module boundaries uses `ContextUnit` from `contextunity.core`.
- **Project Isolation**: No hardcoded project-specific logic. Use plugin framework (`PluginContext`) or manifest-driven tool registrations.
- **Config-First**: Use `RouterConfig` classes. No direct `os.environ`.
- **No RAG Logic**: Router handles routing and orchestration; Brain handles retrieval storage.
- **Factory + Strict Config**: All graphs MUST use Pydantic config injection, never hardcoded models in nodes.
- **Zero Domain Imports in Platform Tools**: `content.py` tools MUST NOT import from `commerce/`, `news_engine/`, or any domain package. They are pure LLM capabilities.

## Graph Compiler (MANDATORY KNOWLEDGE)

The Graph Compiler is the core engine for graph construction. All new graphs MUST use templates.

### How it works
1. `load_template("name")` — loads YAML from `cortex/templates/`, validates via `TemplateDefinition` Pydantic model
2. `build_from_template("name", overrides={}, config={})` — merges consumer overrides + template defaults, compiles to `StateGraph`
3. Each node is dispatched via `PlatformToolRegistry` based on `tool_binding`
4. Every node wrapped by `make_secure_node()` — token scope check + attenuation

### Node types
```
type: llm          # One direct model call, no tool loop
type: agent        # Model call + tool-calling loop
type: tool         # Deterministic tool execution
type: embeddings   # Embeddings model call
```

Node types are validated at compile time via `Literal["llm", "embeddings", "agent", "tool"]`.

### Template structure (v1alpha6)
```yaml
name: template_name
version: "1.0"
defaults:
  model: openai/gpt-4o
nodes:
  - name: my_node
    type: tool               # llm | agent | tool (platform via tool_binding)
    tool_binding: router_*   # registered in PlatformToolRegistry
    config:
      output_mode: direct    # executor-agnostic (NodeConfig)
      tool_config:            # tool-specific (ToolBindingConfig)
        top_k: 10
        rerank: true
edges:
  - from_node: __start__
    to_node: my_node
  - from_node: my_node
    to_node: __end__
config:
  max_retries: 2
  timeout: 120
```

### Node config architecture
- **`NodeConfig`** — executor-agnostic keys (`output_mode`, `state_output_key`, `tool_choice`, `max_tool_calls`, `retry`)
- **`ToolBindingConfig`** — tool-specific keys nested under `tool_config` (82 fields: `top_k`, `collection`, `search_depth`, etc.)
- **`config_resolver.py`** — 3-level merge (node → graph → router defaults) with **deep merge for `tool_config`** — graph-wide tool defaults survive per-node overrides
- **`platform.py`** — reads strictly from `node_config.get("tool_config", {})`. No flat fallback.
- **`retry`** — per-node retry policy override (3rd tier: node_config → per-type → global)

### Platform Tool categories (29 registered bindings)
| Category | Source | Bindings |
|----------|--------|----------|
| RAG pipeline | `extract.py`, `intent.py`, `retrieve.py`, `ground.py`, `generate.py`, `reflect.py`, `suggest.py`, `no_results.py` | 8 |
| SQL analytics | `synthesizer.py`, `visualize.py`, `formatter.py` + builder inline | 4 |
| Universal content | `content.py` | 7 (`router_classify`, `router_generate_content`, `router_review_content`, `router_filter_content`, `router_plan_content`, `router_match_semantic`, `router_rlm_process`) |
| RLM | `rlm.py` | 1 (`router_rlm_process`) |
| Language | `language.py` | 1 (`language_tool_check`) |
| Brain | `brain.py` | 3 (`brain_search`, `brain_memory_read`, `brain_memory_write`) |
| Shield | `shield.py` | 1 (`shield_scan`) |
| Worker | `worker.py` | 2 (`worker_start_workflow`, `worker_execute_code`) |
| Zero | `zero.py` | 1 (`zero_scan_pii`) |
| Web | `web_search.py` | 1 (`router_web_search`) |

### Key files
- **`compiler/types.py`** — `ToolBindingConfig`, `NodeConfig`, `NodeMeta`, `CompilerNodeSpec` (single source of truth for types)
- **`compiler/config_resolver.py`** — `resolve_node_config()` with `_merge_layer()` for deep `tool_config` merge
- **`compiler/builder.py`** — `build_from_template()`, `build_local_graph()`, override merging
- **`compiler/template_loader.py`** — `TemplateDefinition`, `TemplateConfig` (frozen, extra=forbid), edge normalisation
- **`compiler/platform_registry.py`** — `PlatformToolRegistry` singleton, `ToolRegistration` dataclass
- **`compiler/validation.py`** — `_SELF_HOSTED_PREFIXES` for router_/language_ tools
- **`compiler/platform_tools/__init__.py`** — `register_all_platform_tools()` wires all 29 bindings

### Dispatcher (graph routing)
`dispatcher.py` → `builtin_graphs` dict maps names to template builders:
```python
builtin_graphs = {
    "rag_retrieval": lambda: build_from_template("retrieval_augmented"),
    "sql_analytics": lambda: build_from_template("retrieval_augmented"),
    "gardener": lambda: build_from_template("gardener"),
    "enricher": lambda: build_from_template("enricher"),
    "news_pipeline": lambda: build_from_template("news_pipeline"),
    "rlm_bulk_matcher": lambda: build_from_template("rlm_bulk_matcher"),
    "dispatcher": build_dispatcher_graph,
}
```

## Plugin System (IMPORTANT)

Plugins extend Router capabilities (tools, providers, connectors, transformers) **without modifying core code**. They are complementary to manifest-driven graphs — manifests define *what graphs to run*, plugins define *what the Router can do*.

### How it works
1. Router scans `[plugins].paths` directories from `settings.toml` at startup
2. Each plugin subdirectory must contain `plugin.yaml` (Pydantic-validated `PluginManifest`)
3. Router creates a `PluginContext` scoped to the plugin's declared `capabilities`
4. Router imports `entry_point` and calls `on_load(ctx: PluginContext)`
5. Plugin registers via `ctx.register_tool()`, `ctx.register_provider()`, etc.

### Capability enforcement
`PluginContext` gates every registration call against declared capabilities:
```python
# If plugin declares capabilities: [tools] but tries to register a graph:
ctx.register_graph("my-graph", builder)  # → PermissionError: lacks 'graphs' capability
```

### Available capabilities
| Capability | Method | What it registers |
|:-----------|:-------|:------------------|
| `tools` | `ctx.register_tool(instance)` | LLM function-calling tools |
| `providers` | `ctx.register_provider(name, cls)` | LLM provider backends |
| `connectors` | `ctx.register_connector(name, cls)` | Data source adapters |
| `transformers` | `ctx.register_transformer(name, cls)` | Processing stages |
| `graphs` | `ctx.register_graph(name, builder)` | Graph state machines |

### Key files
- **`core/plugins.py`** — `PluginManifest`, `PluginContext`, `load_plugin()`, `load_manifest()`, `get_loaded_plugins()`, `reset_plugins()`
- **`core/registry.py`** — `scan()` function that discovers plugins in configured paths
- **`tests/unit/test_plugins.py`** — Full test coverage for manifest validation, capability enforcement, loading lifecycle

## Model Registry (MANDATORY)

```python
from contextunity.router.modules.models import model_registry
from contextunity.router.core import get_core_config

config = get_core_config()
model = model_registry.get_llm_with_fallback(
    key=config.models.default_llm,
    fallback_keys=config.models.fallback_llms,
    strategy="fallback",
    config=config,
)
```

### Error Handling for Fallback
Providers MUST convert SDK errors to typed exceptions:
```python
from ..types import ModelQuotaExhaustedError, ModelRateLimitError
# QuotaExhausted → immediate fallback, RateLimited → fallback with delay
```

### Reasoning Models (gpt-5, o1, o3)
```python
if is_reasoning_model:
    bind_kwargs = {"max_completion_tokens": 8000}  # Temperature must be 1
else:
    bind_kwargs = {"max_tokens": 2000, "temperature": 0.7}
```

### Model Resolution (3-level hierarchy)
Models resolve: `per-node model` → `graph defaults.model` → `CU_ROUTER_DEFAULT_LLM`.

```yaml
# In template YAML:
defaults:
  model: openai/gpt-4o              # Level 2: graph default
nodes:
  - name: classify
    model: vertex/gemini-2.5-flash   # Level 1: per-node override
  - name: generate
    # no model → uses graph default (openai/gpt-4o)
    # if graph default also empty → CU_ROUTER_DEFAULT_LLM (Level 3)
```

Secret refs follow the same chain: `node.model_secret_ref` → `config.default_model_secret_ref` → `RouterConfig`.

## Model Type Hierarchy

```
BaseModel (Identity: provider, model_name, model_key, _provider_info)
├── BaseLLM (Text generation: generate(), stream(), retry loop)
│   ├── OpenAILLM, AnthropicLLM, VertexLLM, GroqLLM, ...
│   └── FallbackModel (orchestrator: budget_usd, candidate sequencing)
└── BaseEmbeddings (Vector: embed_text(), embed_batch())
```

## Retry & Cost Governance

### Three-tier retry hierarchy
```yaml
# In contextunity.project.yaml:
policy:
  models:
    retry:                    # Tier 1: Global defaults
      max_attempts: 2
      backoff: exponential
    llm:
      retry:                  # Tier 2: Per-type override
        retry_on: [rate_limit, timeout, network, response_format]
        max_attempts: 3

# Per-node (in graph nodes):
nodes:
  - name: planner
    config:
      retry:                  # Tier 3: Per-node override (highest priority)
        max_attempts: 3
        retry_on: [rate_limit, timeout, network, response_format]
```

### Error taxonomy
| Error | Retryable | Fallbackable | Trigger |
|-------|-----------|--------------|------|
| `ConnectionError` / 5xx | ✅ | ✅ | `network` |
| `ModelTimeoutError` | ✅ | ✅ | `timeout` |
| `ModelRateLimitError` | ✅ | ✅ | `rate_limit` |
| `ModelResponseFormatError` | ✅ (opt-in) | ✅ | `response_format` |
| `ModelQuotaExhaustedError` | ❌ | ✅ | — |
| `ModelBudgetExceededError` | ❌ | ❌ (hard stop) | — |

### Per-node cost budget (`budget_usd`)
Set `budget_usd` in `models` policy to cap total cost across all model candidates (primary + fallbacks + retries). When exceeded → `ModelBudgetExceededError` (hard stop, no fallback).

```yaml
policy:
  models:
    budget_usd: 0.50       # Hard cap per-node
    llm:
      default: openai/gpt-5-mini
      fallback: [vertex/gemini-2.5-flash]
```

### RLM (Recursive Language Models)
RLM wraps any base LLM with a REPL environment for massive context (50k+ items). The `rlm/` prefix triggers the wrapper:
- `rlm/gpt-5-mini` — GPT-5-mini with REPL recursion
- `rlm/claude-sonnet` — Claude with REPL recursion
- `rlm/gemini-2.5-flash` — Gemini with REPL recursion

**RLM is task-agnostic** — not just product matching. Use for bulk dedup, taxonomy classification, large-scale analysis.

**Direct Python API** (inside a graph node):
```python
model = model_registry.create_llm(
    "rlm/gpt-5-mini",
    config=config,
    environment="docker",         # local | docker | modal | prime
    verbose=True,
)

# Pass data as REPL variables — NOT in prompt context
result = await model.generate(
    ModelRequest(
        system="You are a product matching expert...",
        parts=[TextPart(text=matching_prompt)],
        temperature=0.3,
        max_output_tokens=50000,
    ),
    custom_tools={
        "supplier_products": supplier_list,  # 50k items as Python variable
        "site_products": site_list,          # 10k items as Python variable
    },
)
```

**Via YAML template** (platform tool binding):
```yaml
nodes:
  - name: rlm_process
    type: tool
    tool_binding: router_rlm_process
    model: rlm/gpt-5-mini
    config:
      output_mode: direct
      tool_config:
        rlm_environment: docker
        max_iterations: 15
        max_timeout: 300
```

**In multi-graph manifest** (consumer project), attach toolkit classes and optional per-graph overrides — federated handlers come from templates + toolkits, not a graph-level map:
```yaml
router:
  graph:
    rlm_bulk_matcher:
      template: "yaml:rlm_bulk_matcher"
      toolkits:
        - MatcherTools
      overrides:
        defaults:
          model: rlm/gpt-5-mini
```

## Security Architecture

### Token as Single Point of Truth (SPOT)
Identity fields (`user_id`, `tenant_id`) are **never** in request payloads. `ContextToken` is the exclusive source.

### SecureNode Wrapping (Graph Compiler)
Every compiled node is wrapped via `make_secure_node()`:
1. Token extraction from state
2. Scope verification against tool's `required_scopes`
3. Token attenuation — scoped-down permissions per-node
4. Execution with attenuated token
5. Error boundary — typed `PlatformServiceError`

### Worker Callbacks and ExecuteNode (Isolated Execution)
Worker processes (like Temporal workflows) running remote jobs can offload single node execution back to Router over gRPC using `ExecuteNode`.
To prevent executing arbitrary nodes randomly:
1. Manifests MUST explicitly expose individual safe nodes in the graph's `router_callbacks: ["my_node_name"]` array.
2. The caller token MUST have `router:execute_node` scope and valid `project_id` bindings.
3. Node configuration is verified against exact snapshot parameters bound at graph compilation.

### Config Immutability (Security by Construction)
All platform tool configs enforce:
- `frozen=True` — prevents runtime mutation
- `extra="forbid"` — rejects unknown fields (blocks injection)
- Bounded fields (`ge`, `le`) — prevents resource exhaustion

### Three-Layer Registration Security
| Layer | Check | Implementation |
|-------|-------|---------------|
| **A** | `project_id ∈ token.allowed_tenants` | Token tenant binding |
| **B** | `tools:register:{project_id}` permission | `has_registration_access()` |
| **C** | Redis project ownership record | `verify_project_owner()` |

### SecureTool
Every registered tool is wrapped in `SecureTool` with `bound_tenant` enforcement. Tools require `tool:{name}` permission.

### Shield Pre-LLM Guard
Dispatcher calls `self._guard.check_input()` before every LLM call (Enterprise). Uses SPOT pattern — end-user token propagated to Shield.

## Configuration

| Variable | Description |
|----------|-------------|
| `ROUTER_PORT` | gRPC server port (default 50050) |
| `REDIS_URL` | Service discovery and persistence |
| `CU_ROUTER_DEFAULT_LLM` | Baseline LLM (e.g. `openai/gpt-5-mini`) |
| `CU_ROUTER_FALLBACK_LLMS` | Comma-separated global fallback chain |
| `CU_BRAIN_GRPC_URL` | Override for Brain host |
| `CU_SHIELD_GRPC_URL` | Override for Shield host |

## Golden Paths

### Adding a New LLM Provider
1. Create `modules/models/llm/newprovider.py` — subclass `BaseLLM`, implement `_generate()` and `_stream()`
2. Call `super().__init__(provider="newprovider", model_name=name)` — auto-wires identity, cost estimation, ProviderInfo
3. **CRITICAL**: Add to `BUILTIN_LLMS` in `modules/models/registry.py`
4. Add config section in `core/config/sections/`
5. Set `max_retries=0` in SDK — `BaseLLM.generate()` handles retries natively
6. Convert SDK errors to typed exceptions (`ModelRateLimitError`, `ModelQuotaExhaustedError`)
7. Add tests: `tests/unit/test_newprovider_llm.py`

### Adding a Graph Template
1. Create YAML in `cortex/templates/my_template.yaml`
2. Define nodes with `type: tool` + `tool_binding: router_*`, `type: tool` + `tool_binding: federated:*`, `type: agent`, or `type: llm`
3. Define edges with `from_node`/`to_node` (v1alpha6 format)
4. Place tool-specific config under `tool_config:` in each node's `config:` block
5. Add template name to `builtin_graphs` in `dispatcher.py`
6. Tests: template loads via `load_template()`, graph compiles via `build_from_template()`

### Adding a Platform Tool
1. Create executor: `async def _my_executor(state: dict[str, Any], config: MyConfig) -> dict[str, Any]`
2. Create Pydantic config: `class MyConfig(BaseModel, frozen=True)` with `extra="forbid"`
3. Register in `register_router_*_tools(registry)` with `required_scopes=["router:execute"]`
4. Wrap exceptions in `PlatformServiceError` — no bare `except Exception`
5. Tests: config validation (frozen, forbid, bounds), registration, scope enforcement

### Adding a Cortex Graph (legacy imperative — deprecated for new graphs)
1. Create `cortex/graphs/mygraph/` with `graph.py`, `state.py`, `steps.py`
2. Define `GraphConfig(BaseModel)` with Pydantic validation
3. Create node factories: `make_*(model_key, ...)` closures
4. Register via `@register_graph("mygraph")` or dispatcher config
5. Add tests using mock gRPC streams

### Adding a Config Section
1. Create Pydantic `BaseSettings` in `core/config/sections/`
2. Wire into `RouterConfig` composition
3. Add env var aliases

### Writing a Plugin
1. Create a directory: `my-plugin/`
2. Write `plugin.yaml` with `name`, `version`, and `capabilities` list
3. Write `plugin.py` with `def on_load(ctx: PluginContext) -> None:`
4. Register via `ctx.register_tool()` / `ctx.register_provider()` / etc.
5. Add the parent directory to `[plugins].paths` in `settings.toml`
6. Tests: use `reset_plugins()` to clean registry between tests

### Adding a Core Router Tool
1. Create tool function in `modules/tools/`
2. Register via `@tool_registry.register`
3. Ensure `SecureTool` wrapping with proper permissions

### Adding a Federated Toolkit (External Projects)
1. Subclass `FederatedToolkit` (`from contextunity.core.sdk.toolkit import FederatedToolkit`)
2. Decorate async methods with `@tool(timeout=x, retries=y)`
3. For singleton DB connections, use `class MyToolkit(FederatedToolkit, stateful=True):`
4. Access BiDi runtime context inside methods via `self.ctx`
5. Attach to `contextunity.project.yaml` via `router.toolkits` or `router.graph.<name>.toolkits`

## Agent Wrapper Contract
- Node functions MUST return `dict` (partial state update)
- Async steps MUST be `await`ed — returning coroutine crashes LangGraph
- Platform tool executors follow `(state: dict[str, Any], config: ConfigModel) -> dict[str, Any]`

## Further Reading
- [Astro Docs: ContextRouter](../../website/src/content/docs/router/)
- [Graph Compiler & Templates](../../website/src/content/docs/router/graph-compiler.md)
- [Plugin System & PluginContext API](../../website/src/content/docs/router/yaml-plugins.md)
- [Router Operations Skill](../../.agents/skills/contextunity-router-internals/SKILL.md)


# ==========================================================================
# FILE: services/shield/AGENTS.md
# ==========================================================================

# ContextShield — Agent Instructions

Security layer: AI Firewall, Policy Engine, PKI & token signing, compliance auditing, gRPC service, and secret management.

**License**: Paid Commercial Enterprise Service 🔒

## Entry & Execution
- **Workspace**: `services/shield/`
- **Run**: `uv run python -m contextunity.shield`
- **Tests**: `uv run --package contextunity-shield pytest`
- **Lint**: `uv run ruff check .`

## Code Standards
You MUST adhere to [Code Standards](../../.agents/skills/code-quality/SKILL.md): 400-line limit, Pydantic strictness, `mise` sync, Ruff compliance.

## Architecture

```
src/contextunity/shield/
├── __main__.py              # CLI entrypoint
├── cli.py                   # contextshield CLI commands
├── config.py                # ShieldConfig (Pydantic)
├── schemas.py               # Request/response schemas
│
├── firewall/                # AI Firewall subsystem
│   ├── shield.py            # Shield orchestrator + ShieldResult
│   ├── validators.py        # InjectionValidator, JailbreakValidator
│   ├── pii.py               # PIIValidator (pattern + Presidio)
│   └── rag.py               # RAGContextValidator (poisoning detection)
│
├── signing/                 # Cryptographic backends
│   ├── __init__.py          # Ed25519Backend re-export
│   └── kms.py               # Cloud KMS/HSM backend
│
├── secrets/                 # Secret management
│   ├── backend.py           # SecretBackend protocol
│   ├── env_store.py         # Environment-based secrets
│   ├── factory.py           # Backend factory
│   └── models.py            # Secret models
│
├── db/                      # Shield database (SQLite)
│   ├── core.py              # Connection + migrations
│   ├── models.py            # ProjectKeyRecord, ProjectPolicy
│   ├── pki.py               # PKI mixin (project create, admin tokens)
│   ├── policy.py            # Policy mixin (get/update policy)
│   └── revocation.py        # Token revocation store
│
├── service/                 # gRPC service
│   ├── server.py            # gRPC server setup
│   ├── shield_service.py    # ShieldServiceServicer
│   ├── interceptors.py      # ShieldPermissionInterceptor
│   └── handlers/
│       ├── pki.py           # PKI gRPC handler (project-create, admin tokens)
│       └── secrets.py       # PutSecret/GetSecret handler
│
├── policy.py                # PolicyEngine, declarative ABAC
├── delegation.py            # DelegationChain, attenuation
├── revocation.py            # RevocationStore (Redis O(1) lookup)
├── middleware.py             # ShieldMiddleware (Router pre-LLM guard)
├── admin.py                 # AdminClient (remote gRPC policy mgmt)
├── audit.py                 # AuditTrail (JSON-lines events)
├── compliance.py            # SOC 2 / GDPR / HIPAA / PCI DSS
├── telemetry.py             # OpenTelemetry integration
└── tls.py                   # gRPC TLS helpers
```

## Strict Boundaries
- **Secure by Default**: Default deny, fail-closed. No opt-out.
  - **⚠️ Note**: Router's `shield_check.py` uses **fail-open** when Shield is unreachable (open-source availability trade-off). Enterprise deployments MUST configure fail-closed via project policy.
- **Token-Centric**: ALL authorization flows through `ContextToken`. No payload identity.
- **Declarative Policies**: Rules in YAML/config, not hardcoded logic.
- **Audit Everything**: Every shield check, policy decision, and compliance scan is recorded.
- **Shield DETECTS, Router MASKS**: PII detection → Shield. PII masking → `contextunity.router.cortex.privacy`.
- **Sub-millisecond Regex**: Any change to validators must preserve <1ms latency for regex fallback.
- **PII Rules from YAML**: `firewall/rules/pii.yaml` — no Python deploy needed for rule updates.
- **Project ID Format**: `[a-z0-9][a-z0-9_-]{0,62}` — no colons (admin token delimiter).

## gRPC Service RPCs

| RPC | Description |
|-----|-------------|
| `Scan` | Firewall check (injection/jailbreak/PII) |
| `GetStats` | Service statistics |
| `SyncProjectPolicy` | Admin-authenticated policy management |
| `IssueSessionToken` | Project auth → Shield-signed session token |
| `GetProjectPublicKey` | Fetch project Ed25519 public key |
| `RotateProjectKey` | Rotate Ed25519 keypair for project |
| `PutSecret` | Store project secret (API keys) |
| `GetSecret` | Retrieve project secret |
| `ListSecrets` | List stored secrets |
| `RotateSecret` | Rotate a secret |
| `Encrypt` | Encrypt data |
| `Decrypt` | Decrypt data |

> **Unimplemented RPCs**: `EvaluatePolicy`, `CheckCompliance`, `RecordAudit`, `MintToken`, `VerifyToken`, `RevokeToken` are defined in `shield.proto` but have **no implementation** — gRPC returns `UNIMPLEMENTED`. See [Future Enterprise RPCs](../../docs/plans/shield/low_future_enterprise_rpcs.md).

> **Security note**: `_validate_tenant_access()` is **fail-closed** and MUST be awaited — it is async because `grpc.aio` `context.abort()` returns a coroutine. Missing token → `UNAUTHENTICATED`; missing or unauthorized `tenant_id` → `PERMISSION_DENIED`.

## Admin Token Architecture
Admin tokens decouple project operations from `SHIELD_MASTER_KEY`:
- **Format**: `shield-admin:{project_id}:{base64_secret}` → stored as SHA-256 hash
- **Generated**: at `project-create` or `admin-create`
- **Remote use**: `--admin-token` flag on `contextshield project-policy`
- **Local use**: auto-loads `SHIELD_MASTER_KEY` from `.env`

## Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `SHIELD_MASTER_KEY` | — | Fernet key — encrypts private keys at rest |
| `SHIELD_DB_PATH` | `data/shield.db` | SQLite PKI database path |
| `SHIELD_ENCRYPTION_KEY` | — | Fernet key for PII mapping store |
| `SHIELD_SECRET_BACKEND` | `env` | Secret backend: `env`, `postgres`, `vault` |
| `SHIELD_AUDIT_LOG_PATH` | — | JSON-lines audit log path |
| `CU_SHIELD_GRPC_URL` | `localhost:50054` | gRPC service address |

Production: `systemd-creds` via `_read_credential()` — checks `CREDENTIALS_DIRECTORY` first, falls back to `.env`.

## Golden Paths

### Adding a Firewall Validator
1. Create `firewall/myvalidator.py` implementing `BaseValidator`
2. Return `ShieldResult` with `blocked`, `reason`, `severity`
3. Register in `Shield.__init__()` validator list
4. Maintain <1ms latency for regex path
5. Add tests in `tests/test_firewall.py`

### Adding a Policy Condition
1. Create condition class in `policy.py` extending `BaseCondition`
2. Implement `evaluate(token, context)` → `bool`
3. Wire into `PolicyEngine` condition registry
4. Add YAML schema support if declarative

### Adding a gRPC RPC
1. Add to `shield.proto` in `packages/core/protos/` — append only
2. Run `uv run python scripts/build_protos.py`
3. Implement handler in `service/shield_service.py` or `service/handlers/`
4. Add to `RPC_PERMISSION_MAP` in interceptors
5. Add conformance test

### Managing a Project (CLI)
```bash
# Create project (generates Ed25519 keypair + admin token)
contextshield project-create my-project --services "brain,router"

# List all projects
contextshield project-list

# Policy management (remote — with admin token)
contextshield project-policy my-project \
  --admin-token "shield-admin:my-project:Token..." \
  --set "brain:read,brain:write,router:execute"

# Policy management (local — auto-loads SHIELD_MASTER_KEY from .env)
contextshield project-policy my-project --set "brain:read,brain:write"

# Admin token rotation
contextshield admin-create my-project

# Admin token revocation
contextshield admin-delete my-project

# Key rotation (Ed25519 keypair)
contextshield project-rotate my-project

# HMAC-only rotation
contextshield project-reset-hmac my-project

# Delete project
contextshield project-delete my-project

# Rotate master encryption key
contextshield rotate-master-key

# Create special 'contextview' project for Dashboard
contextshield create-view

# Start gRPC service
contextshield serve
```

## Further Reading
- [Astro Docs: ContextShield](../../website/src/content/docs/shield/)
- [Shield Policy Skill](../../.agents/skills/enforce-security-model/SKILL.md)
- [Security Model Skill](../../.agents/skills/enforce-security-model/SKILL.md)


# ==========================================================================
# FILE: services/view/AGENTS.md
# ==========================================================================

# ContextView — Agent Instructions

Observability Dashboard: Django admin UI, gRPC AdminService, MCP diagnostic tools, trace inspection, memory browsing, and system analytics.

**License**: Paid Commercial Enterprise Service 🔒

## Entry & Execution
- **Workspace**: `services/view/`
- **Run**: `uv run python manage.py runserver 0.0.0.0:8300` (or `mise run view`)
- **Migrate**: `uv run python manage.py migrate`
- **Tests**: `uv run --package contextunity-view pytest`
- **Lint**: `uv run ruff check .`

## Code Standards
You MUST adhere to [Code Standards](../../.agents/skills/code-quality/SKILL.md): 400-line limit, Pydantic strictness, `mise` sync, Ruff compliance.

## Architecture

```
src/contextunity/view/
├── __init__.py
├── apps.py                  # Django app config
├── admin.py                 # Django admin registration
├── models.py                # Agent model (Django ORM)
│
├── api/                     # Client SDK
│   ├── admin_client.py      # AdminClient (gRPC wrapper)
│   └── admin_token.py       # Admin token management
│
├── service/                 # gRPC AdminService
│   ├── admin_service.py     # AdminService (18+ RPCs)
│   ├── server.py            # gRPC server setup
│   └── interceptors.py      # ViewPermissionInterceptor (admin:read/write)
│
├── core/
│   ├── brain_token.py       # Brain token utilities
│   └── endpoints.py         # Service endpoint helpers
│
├── data/                    # Data access layer
│   ├── brain_client.py      # BrainDataClient (gRPC → Brain)
│   ├── multi_brain_client.py # Multi-tenant Brain client
│   ├── aggregations.py      # Data aggregation helpers
│   ├── async_helpers.py     # Async utilities
│   └── brain_db/            # Database query helpers
│       ├── agents.py        # Agent queries
│       ├── analytics.py     # Analytics queries
│       ├── episodes.py      # Episode queries
│       ├── knowledge.py     # Knowledge queries
│       ├── traces.py        # Trace queries
│       ├── schemas.py       # Query schemas
│       └── helpers.py       # DB helpers
│
├── dashboard/               # Django template views
│   ├── apps.py              # Dashboard app config
│   ├── urls.py              # URL routing
│   ├── templatetags/
│   │   └── brain_filters.py # Custom template filters
│   └── views/
│       ├── index.py         # Dashboard homepage
│       ├── agents.py        # Agent management views
│       ├── charts.py        # Chart data endpoints
│       ├── events.py        # Event log views
│       ├── memory.py        # Memory browsing views
│       └── traces/
│           ├── search.py    # Trace search/list
│           └── detail.py    # Trace detail view
│
├── mcp/                     # MCP diagnostic tools
│   └── server.py            # FastMCP server (7+ tools)
│
├── analytics/               # System analytics
│   ├── analytics_agent.py   # Analytics aggregation
│   └── error_detector.py    # Error pattern detection
│
├── healing/                 # Self-healing
│   ├── service_healer.py    # Automated service recovery
│   └── code_fixer.py        # Code fix suggestions
│
├── monitoring/
│   └── notification_handler.py  # Notification logic
│
├── management/commands/
│   └── seed_agents.py       # Seed default agent configs
│
└── migrations/              # Django migrations
```

## Strict Boundaries
- **Django Templates ONLY**: No heavy frontend frameworks (React/Vue). Use standard Django template rendering with partial includes (`_design_components.html`).
- **AdminService proto**: Changes to gRPC definitions must map to `packages/core/protos/admin.proto`. Proto is append-only.
- **Two-Layer Security**: `ViewPermissionInterceptor` (RPC-level) + `_require_admin()` (handler-level defense-in-depth).
- **Read/Write Split**: `admin:read` for queries, `admin:write` for mutations (UpdateAgentPermissions, TriggerSelfHealing, etc.).
- **Data Sources**: Agent configs → Django DB. Traces/episodes/facts → Brain via `BrainDataClient`. Health → direct gRPC to services.

## gRPC AdminService RPCs

| Category | RPCs |
|----------|------|
| **Agents** | ListAgents, GetAgentConfig, UpdateAgentPermissions, UpdateAgentTools, GetAgentActivity |
| **Traces** | GetTraceDetails, SearchTraces, GetTraceChainOfThought, GetTraceLangfuse |
| **Memory** | GetMemoryStats, GetMemoryLayerStats, BrowseMemory |
| **Health** | GetServiceHealth, GetServiceMetrics, CheckServiceConnectivity |
| **Analytics** | GetSystemAnalytics, GetErrorAnalytics |
| **Healing** | DetectSystemErrors, TriggerSelfHealing, GetHealingStatus |

## MCP Tools (7 tools)

| Tool | Description |
|------|-------------|
| `get_recent_traces` | Recent agent execution traces |
| `get_trace_stats` | Trace statistics per tenant |
| `get_episode_stats` | Episode/memory statistics |
| `get_recent_episodes` | Recent memory episodes |
| `list_agents` | List all agent configurations |
| `get_agent_detail` | Get agent config by ID |
| `brain_search` | Semantic search in Brain |

## Configuration

| Variable | Description |
|----------|-------------|
| `DJANGO_SETTINGS_MODULE` | `config.settings` |
| `CU_BRAIN_GRPC_URL` | Brain gRPC endpoint |
| `LANGFUSE_HOST` | Langfuse instance URL |
| `LANGFUSE_PROJECT_ID` | Langfuse project ID |

## Golden Paths

### Adding a Dashboard View
1. Create view in `dashboard/views/myview.py`
2. Add URL pattern in `dashboard/urls.py`
3. Create template in `templates/dashboard/myview.html`
4. Use template includes for modularity (partial `_*.html` files)
5. No React/Vue — Django templates only

### Adding an AdminService RPC
1. Add to `admin.proto` in `packages/core/protos/` — append only
2. Run `uv run python scripts/build_protos.py`
3. Implement handler in `service/admin_service.py`
4. Add permission to `RPC_PERMISSION_MAP` in `service/interceptors.py`
5. Add `_require_admin()` call in handler for defense-in-depth

### Adding an MCP Tool
1. Add tool function in `mcp/server.py` with `@mcp.tool()` decorator
2. Use `BrainDataClient` or Django ORM for data access
3. Return structured data (dicts/lists)

### Seeding Agent Configs
```bash
uv run python manage.py seed_agents
```

## Further Reading
- [Astro Docs: ContextView](../../website/src/content/docs/view.mdx)
- [View Operations Skill](../../.agents/skills/contextunity-view-internals/SKILL.md)
- [View Template Debug Skill](../../.agents/skills/django-template-debug/SKILL.md)


# ==========================================================================
# FILE: services/worker/AGENTS.md
# ==========================================================================

# ContextWorker — Agent Instructions

Action layer: Temporal workflow execution, gRPC service, schedule registration, local tool execution, Router graph orchestration, and module registry.

## Entry & Execution
- **Workspace**: `services/worker/`
- **Run gRPC**: `uv run python -m contextunity.worker`
- **Run Temporal**: `uv run python -m contextunity.worker --temporal`
- **Tests**: `uv run --package contextunity-worker pytest`
- **Lint**: `uv run ruff check .`

## Code Standards
You MUST adhere to [Code Standards](../../.agents/skills/code-quality/SKILL.md): 400-line limit, Pydantic strictness, `mise` sync, Ruff compliance.

## Architecture

```
src/contextunity/worker/
├── __main__.py              # Entrypoint
├── cli.py                   # CLI commands (Typer)
├── config.py                # WorkerConfig (Pydantic settings)
├── service.py               # gRPC WorkerService (StartWorkflow, GetTaskStatus, RegisterSchedules, ExecuteCode)
├── server.py                # gRPC server setup
├── schedules.py             # Temporal schedule CRUD + CLI
├── schemas.py               # Request/response schemas
├── interceptors.py          # gRPC interceptors
│
├── core/
│   ├── registry.py          # WorkerRegistry, ModuleConfig, plugin discovery
│   ├── worker.py            # Temporal client setup, worker creation
│   ├── worker_sdk.py        # Worker SDK helpers
│   └── brain_token.py       # Brain token utilities
│
├── engines/                 # Execution backends
│   ├── base.py              # BaseEngine protocol
│   ├── temporal_engine.py   # Temporal workflow engine
│   └── huey_engine.py       # Huey task queue engine
│
└── jobs/
    ├── orchestrator.py      # Generic local-tool / Router-graph orchestration
    └── retention.py         # Retention helpers (invoked explicitly)
```

## Strict Boundaries
- **Infrastructure ONLY**: Worker provides Temporal execution, schedule registration, workflow lifecycle management, and gRPC service. NO business logic.
- **Business logic belongs outside Worker**: domain packages register their own workflows and schedules via `WORKER_MODULES` or explicit RPC calls.
- **ContextUnit Protocol**: All gRPC communication uses `ContextUnit` envelope.
- **Config-First**: Use `WorkerConfig`. No direct `os.environ`.
- **Temporal Determinism**: No `datetime.now()`, no raw threading in workflows. Use `workflow.now()`.

## Execution Engines
Worker supports pluggable execution backends via `engines/`:
- **`TemporalEngine`** — Durable Temporal workflows (production)
- **`HueyEngine`** — Lightweight Huey task queue (simpler deployments)

Both implement `BaseEngine` protocol. Selected via configuration.

## Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `TEMPORAL_HOST` | `localhost:7233` | Temporal server address |
| `TEMPORAL_NAMESPACE` | `default` | Temporal namespace |
| `WORKER_PORT` | `50052` | gRPC server port |
| `CU_BRAIN_GRPC_URL` | `localhost:50051` | Brain gRPC endpoint |
| `WORKER_MODULES` | `` | Extra worker module import paths |
| `WORKER_ENGINE` | `temporal` | Execution backend (`temporal` or `huey`) |
| `LOG_LEVEL` | `INFO` | Log level |

## Dual-Mode Operation

| Mode | Command | Purpose |
|------|---------|---------|
| gRPC Service | `python -m contextunity.worker` | Receives workflow triggers from other services |
| Temporal Worker | `python -m contextunity.worker --temporal` | Executes registered workflows and activities |
| Specific Modules | `python -m contextunity.worker --temporal --modules orchestrator` | Run only selected modules |

## Module Registry

```python
from contextunity.worker.core.registry import WorkerRegistry

registry = WorkerRegistry()
registry.register(
    name="sync",
    queue="tenant-a-tasks",
    workflows=[SyncWorkflow],
    activities=[sync_records],
)
```

At startup with `--temporal`, the registry discovers modules from installed packages via `discover_plugins()`.


## Golden Paths

### Adding a Temporal Workflow
1. Create `workflows/myworkflow.py` with `@workflow.defn` class and `@activity.defn` functions
2. Use `@dataclass` for input/output (Temporal serialization)
3. Register the workflow class and its activities in `WorkerRegistry` with a module name and queue
4. Start or target that queue through `StartWorkflow`
5. Add tests using `WorkflowEnvironment.start_time_skipping()`

### Adding Orchestrated Tool Execution
1. Register the tool in the project process with `@federated_tool(...)` or a `FederatedToolkit`
2. Ensure the Worker runtime imports that module so the tool is present in `ToolRegistry`
3. Invoke `ExecuteToolWorkflow` through `StartWorkflow` with the target tool name and tenant
4. Add a test that exercises the tool through `contextunity.worker.execute_federated_tool`

### Adding a Schedule
1. Build a `ScheduleConfig` in the caller or project manifest
2. Send it through `RegisterSchedules` or call `create_schedule(...)`
3. Manage with `python -m contextunity.worker.schedules list|pause|unpause|delete`

### Testing Workflows
```python
from temporalio.testing import WorkflowEnvironment
async def test_my_workflow():
    async with WorkflowEnvironment.start_time_skipping() as env:
        async with Worker(env.client, task_queue="test", workflows=[MyWorkflow], activities=[...]):
            result = await env.client.execute_workflow(MyWorkflow.run, input, task_queue="test")
            assert result.processed > 0
```

## Further Reading
- [Astro Docs: ContextWorker](../../website/src/content/docs/worker/)
- [Worker Operations Skill](../../.agents/skills/contextunity-worker-internals/SKILL.md)


# ==========================================================================
# FILE: services/workshop/AGENTS.md
# ==========================================================================

# ContextWorkshop — Agent Instructions

Developer Experience (DX) Platform: project scaffolding, MCP-based dev tools, documentation ingestion, CI/CD pipeline generation, and code compilation.

**Status**: Active — MCP server and compiler implemented, deployment generation in progress.

## Entry & Execution
- **Workspace**: `services/workshop/`
- **Run**: `uv run python -m contextunity.workshop`
- **Tests**: `uv run --package contextunity-workshop pytest`
- **Lint**: `uv run ruff check .`

## Code Standards
You MUST adhere to [Code Standards](../../.agents/skills/code-quality/SKILL.md): 400-line limit, Pydantic strictness, `mise` sync, Ruff compliance.

## Architecture

```
src/contextunity/workshop/
├── __main__.py              # Entrypoint
├── cli.py                   # CLI commands (Typer)
├── config.py                # WorkshopConfig (Pydantic settings)
│
├── mcp/                     # MCP diagnostic & dev tools
│   ├── server.py            # FastMCP server
│   └── tools/
│       ├── devtools.py      # Developer tooling
│       ├── ingestion.py     # Documentation ingestion
│       ├── docs.py          # Docs generation tools
│       └── schemas.py       # Tool schemas
│
├── compiler/                # Code generation
│   ├── parser.py            # Template/manifest parsing
│   └── codegen.py           # Code generation engine
│
└── cicd/gcloud/             # CI/CD templates (GCloud)
```

## Strict Boundaries
- **DX ONLY**: Workshop provides scaffolding, tooling, and templates. NO business logic.
- **ContextUnit Protocol**: All gRPC communication uses `ContextUnit` envelope.
- **Config-First**: Use `WorkshopConfig`. No direct `os.environ`.

## Golden Paths

### Adding an MCP Tool
1. Create tool function in `mcp/tools/` with `@mcp.tool()` decorator
2. Import and register in `mcp/server.py`
3. Add tests in `tests/test_mcp.py`

### Adding a CI/CD Template
1. Create template in `cicd/<platform>/`
2. Update compiler to reference new template
3. Document in README.md

## Further Reading
- [Astro Docs: Workshop Roadmap](../../website/src/content/docs/roadmap/workshop.md)
- [Workshop Operations Skill](../../.agents/skills/contextunity-workshop-internals/SKILL.md)
- [Deploy Operations Skill](../../.agents/skills/manage-deployments/SKILL.md)
