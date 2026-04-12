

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
│   └── django-grid/        # AG Grid extensions for Django
├── services/               # Core services (uv workspace members)
│   ├── brain/              # Knowledge — vector store, taxonomy, entity memory
│   ├── router/             # Reasoning — AI gateway, agent orchestrator, RAG
│   ├── worker/             # Action — Temporal/Huey job runner
│   ├── shield/             # Security — AI Firewall, policy engine, PII masking
│   ├── zero/               # Privacy — anonymization, dynamic personas
│   ├── view/               # Frontend — observability dashboard, Langfuse tracing
│   ├── spatial/            # Outer-world interactions (Voice, Geo, VR) [Planned]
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
  - `router` — Reasoning: LangGraph agents, LLM routing, RAG.
  - `worker` — Executor: Temporal/Huey workflows, agent registry.
  - `shield` — Security: AI Firewall, compliance, policy engine.
  - `zero` — Privacy: PII anonymization, proxy service.
  - `view` — Observability Dashboard: Django admin UI, MCP server.
- **`docs/`** — Canonical documentation site (Astro), including implementation plans under `docs/plans/`.
- **`docs/plans/`** — Single source of truth for features and execution logic.

## The Two-File Doctrine

ContextUnity strictly enforces the **Two-File Doctrine** for module-level documentation:
1. **`README.md`**: Human-readable overview, quick-start, and architecture.
2. **`AGENTS.md`**: AI-readable instructions, strict boundaries, and execution paths.

All extended architectural and technical documentation is maintained in the canonical Astro site (`docs/website/`).

## Agent Governance & Control

### Agent Runtime (`.agent/`)
**MANDATORY RULE**: Agents MUST actively use, consult, and continuously write to `.agent/backlog.md`, `.agent/lessons.md`, and `.agent/todo.md` throughout their execution cycle to preserve context across sessions.

- `skills/`: Standard Operational Procedures (how to do X). Use `view_file` to read `SKILL.md` when relevant.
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
# FILE: .agent/skills/agent_quality/SKILL.md
# ==========================================================================

---
name: agent-quality-rules
description: Use continuously when writing or reviewing code. Dictates self-review standards, Object-Oriented principles (SOLID), Technical Debt tracking, and architectural boundaries (Separation of Concerns).
---

# Agent Quality & Review Standards

These rules define code quality gates, technical debt management, and the self-improvement loop.

## 1. Code Review Standards (MANDATORY self-review)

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

### ContextUnity Specific Code Laws
- [ ] 🔴 **MUST ADHERE**: To perfectly align with ContextUnity's architecture, verify all rules exactly as specified in `[Code Standards](code-standards.md)`.

## 2. Technical Debt Management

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

## 3. Self-Improvement Loop (Lessons Learned)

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

## 4. Core Principles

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

## 5. Change Complexity Assessment

Before starting any change, classify it:

| Complexity | Criteria | Required Steps |
|-----------|----------|----------------|
| **Trivial** | 1 file, < 10 lines, no behavior change | Just do it |
| **Simple** | 1-2 files, clear scope, tests exist | Do + verify tests |
| **Medium** | 3-5 files, may affect other modules | Plan → Do → Test → Review |
| **Complex** | 6+ files OR proto changes OR cross-service | Full plan → User approval → Do → Test → Verify all services |
| **Critical** | Security, data migration, schema changes | Full plan → Risk analysis → User approval → Do → Test → Verify → Document |

## 6. Communication Standards

### After Each Step
- **What was done**: 1-2 sentences
- **What's next**: upcoming step
- **Blockers**: if any

### After Task Completion
- **Summary**: what changed and why
- **Files modified**: list with brief description
- **Tests**: pass/fail status
- **Follow-ups**: anything for `.agent/backlog.md`

### When Uncertain
- **ASK** — don't guess architectural decisions
- Present **2-3 options** with pros/cons
- Recommend one option with reasoning

## 7. Architecture & Business Logic Constraints

### Separation of Concerns
- **Async First**: Use `async`/`await` for all I/O bound operations.
- **Idempotency**: All write operations MUST be safe to retry.
- **Registry-First**: Use decorators for component registration; avoid manual wiring.
- **Lazy Imports**: Import heavy dependencies inside methods to keep the kernel lightweight.
- **Separation of Concerns**: Strictly separate Business Logic (Steps), Orchestration (Nodes/Graphs), and Infrastructure (Providers).

### No Business Logic in Packages
Do NOT hardcode business constraints into `cu.core`, `cu.brain`, etc.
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
# FILE: .agent/skills/brain_connection/SKILL.md
# ==========================================================================

---
name: brain_connection
description: How to connect to cu.brain via gRPC from any component
---

# Brain gRPC Connection Skill

## Overview

All ContextUnity components use `BrainClient` from `cu.core` to access Brain. **Direct DB access is forbidden!**

## Prerequisites

1. `cu.core` installed as dependency (or `ai` optional extra for projects)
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
cd services/core
./compile_protos.sh
```


# ==========================================================================
# FILE: .agent/skills/brain_ops/SKILL.md
# ==========================================================================

---
name: Brain Operations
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
# FILE: .agent/skills/code_standards/SKILL.md
# ==========================================================================

---
name: code-standards
description: Use constantly during all coding tasks to ensure strict adherence to ContextUnity's 400-Line code scale, Pydantic type hardening, uv/mise toolchain execution, and exception propagation.
---

# Code Standards

All ContextUnity code must strictly adhere to these professional, high-grade coding standards. These are mandatory constraints for all agents and developers.

## 1. 400-Line Code Scale
Files must never exceed **400 lines**. If a file grows beyond this limit, immediately split it into modular sub-packages.
- **Do not** use generic `helpers/` or `utils/` directories. 
- Break large domains into explicit functional components (e.g., `cortex/steps/` for graph logic, `modules/providers/` for infrastructure).

## 2. Hardened Typisation & Contracts
- **NO `Any`**. `typing.Any` is strictly forbidden across service boundaries.
- **ContextUnit Protocol**: All inter-service gRPC communication MUST use the `ContextUnit` envelope. Do not invent domain-specific protobuf messages.
- **Pydantic vs TypedDict**: Use explicit Pydantic models for runtime validation of internal entities. Use `TypedDict` for lightweight, JSON-shaped API responses and state objects.

## 3. Toolchain & Environment
- **Use `uv` for execution**: Ensure that all linting, formatting, and testing rely on `uv` (`uv run ruff check .`, `uv run ruff format .`, `uv run pytest`).
- **`mise` for tasks**: Use `mise run` for orchestrated project tasks (like proto compilation) defined in `.mise.toml`.
- **Zero Warnings**: Code MUST pass strict ruff compliance before any commit.

## 4. Professional High-Grade Code
- **Centralized Error Handling**: Never subclass a bare `Exception`. All service exceptions MUST inherit from `contextcore.exceptions.ContextUnityError`.
- **Structural Verify**: Always verify against existing ecosystem patterns. If there is an established way to do something (e.g., using `@register_graph`), use it.
- **Security & Observability First**:
  - Never use raw `os.environ`; always use `SharedConfig` or `SharedSecurityConfig`.
  - Always enforce `ContextToken` interceptor scopes at service boundaries.
  - Never use standard `logging`. Always use `get_context_unit_logger` for `trace_id` propagation and `safe_log_value` for secret redaction.

# ==========================================================================
# FILE: .agent/skills/commerce_ops/SKILL.md
# ==========================================================================

---
name: Commerce Operations
description: Manage cu.commerce PIM, harvester, taxonomy, and product matching.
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
uv run --package cu.commerce pytest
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

Commerce RPCs defined in `services/core/protos/commerce.proto`.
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
# FILE: .agent/skills/contextcore/SKILL.md
# ==========================================================================

---
name: context_core
description: The Kernel of ContextUnity. Type system architecture, ContextUnit Protocol, and service contracts.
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
- **Shield firewall** — auto-activates when `cu.shield` is installed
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
sed -i 's/^import \([a-z_]*\)_pb2 as/from . import \1_pb2 as/' src/cu.core/*_pb2_grpc.py
```


# ==========================================================================
# FILE: .agent/skills/deploy_ops/SKILL.md
# ==========================================================================

---
name: Deploy Operations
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
# FILE: .agent/skills/documentation_standard/SKILL.md
# ==========================================================================

---
name: Documentation Standard
description: How to shape, normalize, and maintain ContextUnity documentation artifacts across humans and AI agents.
---

# Documentation Standard

## Goal
Continuously shape, normalize, and maintain all ContextUnity documentation artifacts (Astro docs, READMEs, plans, AGENTS.md, skills) into a coherent, discoverable, and version-aligned system.

## Core Responsibilities

### 1. Structure Enforcement
Every ContextUnity service follows this canonical layout:
```text
services/<service>/
  README.md         # Human-friendly quickstart (< 1 min read)
  AGENTS.md         # AI-operational contract & topology constraints
  src/              # Code
  tests/            # Tests
```
*Service-level `*-fulldoc.md` and legacy `CONTRIBUTING.md` files are strictly DEPRECATED. Their content must be distributed to the Astro site (`docs/website/`), `README.md`, and `AGENTS.md`.*

### 2. Information Hierarchy & Audience Layering
- **Global/Human**: `docs/website/src/content/docs/` (Astro site — guides, API reference, architecture)
- **Service/Human**: `services/<service>/README.md` (quickstart, what/why/how-to-run)
- **AI Agents**: `services/<service>/AGENTS.md` (local context), `.agent/skills/` (execution playbooks)
- **Operations**: `docs/plans/` (roadmaps, active tasks)

### 3. Canonical Document Models

**README.md** — answers in under 1 minute:
- What is this service?
- How to install/run it locally?
- Core configuration (env vars table)
- Links to full Astro documentation & AGENTS.md

**AGENTS.md** — laconic, exact, actionable:
- **Role**: One-line purpose
- **Entry & Execution**: How to run, test (`uv run pytest`), lint (`uv run ruff check .`)
- **Code Standards**: Link to `.agent/skills/code_standards/SKILL.md` (400-line limit, Pydantic, Ruff)
- **Boundaries**: Hard rules (e.g., "Use ContextUnit", "No direct DB access")
- **Golden Paths**: Step-by-step workflows (adding tables, adding gRPC methods, etc.)
- **Config Table**: Essential env vars with descriptions

### 4. Drift Detection & Validation
- **Source-First (HARD RULE)**: NEVER write directory trees, CLI commands, import paths, or module references from memory or from legacy docs. Always verify against real source with `find`/`ls`/`grep` first. Legacy fulldocs are frequently stale.
- **Fact-Checking (Non-Negotiable)**: Never document planned features as reality. Verify via `grep`/`list_dir` before asserting existence.
- **CLI Flags**: Check actual CLI code (`cli.py`, `__main__.py`) for real flag names — fulldocs often have outdated flags (e.g., `--permissions` vs `--set`, `--services`).
- **Public Sandbox Safety**: Do NOT leak client-specific implementations (CONTEXTMED, Pink Pony, etc.) into public docs.
- **Broken Links**: Detect references to deleted files (e.g., `rules/code-standards.md`, `*-fulldoc.md`).
- **Stale Paths**: Fix outdated source paths (e.g., `src/cu/brain/` → `src/contextunity/brain/`).
- **Phantom Directories**: Watch for directories that exist in fulldoc but were never implemented or were moved to a different service (e.g., `subagents/` documented in Worker but actually lives in Router).

### 5. Code-to-Docs Roadmap Synchronization
When checking off a plan from `docs/plans/`:
- Update `docs/website/src/content/docs/core/roadmap.md`
- Update the target Astro component page
- Verify no client names or hallucinated features leaked

### 6. Execution Workflow

**Step 0 — Verify Source (MANDATORY FIRST STEP)**:
Before writing or rewriting any documentation, audit the actual codebase:
```bash
# Get real directory tree
find services/<svc>/src/ -type f -name '*.py' ! -path '*__pycache__*' | sort

# Get real CLI commands
grep -n '@app.command\|def.*command' services/<svc>/src/**/cli.py

# Get real mise tasks
cat services/<svc>/.mise.toml
```
Compare the output against existing docs. Document ONLY what exists.

**Step 1 — Discover**: Scan for `*-fulldoc.md` blobs, stale references, and unsynced plans.

**Step 2 — Normalize**:
- Deep technical content → Astro site pages (`docs/website/src/content/docs/<service>/`)
- AI constraints and golden paths → `AGENTS.md`
- Quickstart and config → `README.md`
- Delete the legacy file

**Step 3 — Link**: README links to AGENTS.md and Astro site. AGENTS.md links to code standards skill.

**Step 4 — Validate**:
- README readable in < 1 minute?
- AGENTS.md strictly directive?
- All directory trees match real `find` output?
- All CLI commands match real `cli.py` / `.mise.toml`?
- All import paths match real source files?
- No broken links to deleted rules/ or fulldoc files?



# ==========================================================================
# FILE: .agent/skills/gardener_ops/SKILL.md
# ==========================================================================

---
name: Gardener Operations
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
services/router/src/cu.router/cortex/graphs/commerce/gardener/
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
# FILE: .agent/skills/image_pipeline/SKILL.md
# ==========================================================================

---
name: Image Pipeline
description: Unified image processing and storage via Django Storage Backend → R2/S3. Covers DealerProduct, Oscar Product, Wiki Brand/Technology, and Category images.
---

# Image Pipeline

## Architecture

All images in cu.commerce flow through **one mechanism**:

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
# FILE: .agent/skills/llm_context/SKILL.md
# ==========================================================================

---
name: LLM Context Collection
description: Assembles key ContextUnity documentation into 5 consolidated markdown files for optimized LLM context injection.
---

# LLM Context Collection

Collects and compiles `.md` documentation files from the ContextUnity monorepo into 5 large monolithic files. The output is highly optimized for LLM context consumption (Gemini context caching, Claude project files, etc.) without hitting file count limits.

## Quick Run

// turbo
1. Run the collection script:
```bash
./scripts/collect-llm-context.sh
```

## Output

- **Directory**: `docs/contextunity-llm-context/`
- **Format**: 5 monolithic Markdown files containing concatenated contents.

## What's Included

The script generates exactly these 5 files:
1. `01_docs.md` — All `.md` files in `docs/` (excluding `website/` and output directories).
2. `02_website_docs.md` — All frontend website docs from `docs/website/src/content/docs`.
3. `03_rules_skills_agents.md` — Root `README.md`, `AGENTS.md`, active `rules/`, `.agent/skills/`, and service-specific `AGENTS.md`.
4. `04_plans_active.md` — All `.md` files in `plans/` (excluding `done/` folders).
5. `05_plans_done.md` — All `.md` files in `plans/**/done/`.

## When to Use

- Before uploading context to an LLM provider (e.g. creating a new Claude project or Gemini tuning).
- When updating project files in Claude/Gemini.
- After significant architecture or documentation changes.


# ==========================================================================
# FILE: .agent/skills/namespace_vigilance/SKILL.md
# ==========================================================================

---
description: ContextUnity Namespace Vigilance — rules for PEP 420 namespaces and PyPI packages
---

# ContextUnity Namespace Vigilance

When working with packages, modules, or services in ContextUnity, you must adhere strictly to the following naming conventions to preserve the PEP 420 namespace structure and avoid corrupting downstream schemas or deployments.

## 1. Naming Conventions

*   **Internal Python Name**: All services and packages must use the `cu.*` namespace (e.g., `cu.core`, `cu.commerce.api`, `cu.view.dashboard`).
    *   **Prohibited**: `cu.commerce`, `cu.core`, `src.tasks`, `src.mcp`.
*   **PyPI Package Name**: All build artifacts published to PyPI must use the `contextunity-*` prefix (e.g., `contextunity-core`, `contextunity-commerce`).
    *   **Prohibited**: `cu.core`, `cu.core`.
*   **Django App Names**: Any AppConfig must define `name` strictly matching its python path: `name = 'contextunity.commerce.pim'`.

## 2. Django Migration / Schema Protection

**CRITICAL**: When migrating legacy apps (which were formerly standalone services) to the `cu.*` namespace, the *database tables must not be implicitly renamed*. 
If you rename `src.wiki` to `cu.commerce.wiki`, Django will attempt to look for a table named `wiki_...` instead of `src_wiki_...`.

**Solution**: You must explicitly set `label` in the `AppConfig` to match the legacy string value.

```python
from django.apps import AppConfig

class PIMConfig(AppConfig):
    name = "contextunity.commerce.pim"
    label = "src_api"  # PRESERVED LEGACY DB PREFIX
```

## 3. Tool Registration & Settings

*   **Federated Tools**: MCP sub-servers are no longer bundled. Instead, expose tools as plain async functions decorated with `@federated_tool(str)` from `cu.core.sdk.registry`. Let the consumer router handle transport.
*   **Configuration decoupling**: Shared packages (`packages/commerce`) must NEVER rely on `os.getenv` or `os.environ` for structural settings. All variables must be sourced either via explicitly documented parameters, or `getattr(settings, "...", ...)` when deployed as a Django App.

Failure to follow these protocols will break both integration downstream and `test-architecture` pipelines.


# ==========================================================================
# FILE: .agent/skills/new_project/SKILL.md
# ==========================================================================

---
name: New ContextUnity Project
description: How to create a new project that uses ContextUnity services correctly
---

# Creating a New ContextUnity Project

This skill guides you through creating a project that integrates with ContextUnity services (Router, Brain, Shield, Zero).

> **Golden reference**: `services/core/src/cu.core/manifest/examples/` — canonical manifest example.

## Architecture Overview

```
┌──────────────────┐     gRPC RegisterManifest   ┌──────────────────┐
│  Your Project    │───────────────────────────→ │ cu.router     │ (AI dispatch)
│  (Django / CLI)  │                              │ - graph execution │
│                  │     BiDi ToolExecutorStream  │ - tool routing    │
│ cu.core SDK  │←──────────────────────────→ │                   │
│                  │                              │ cu.brain      │ (traces + memory)
│ One call:        │                              │ cu.shield     │ (secrets)
│ register_and_start()                            │ cu.zero       │ (PII)
└──────────────────┘                              └──────────────────┘
```

Projects are **consumers** — they use Router for AI orchestration via gRPC.
They live in `~/Projects/cu-projects/<name>/`, **not** inside the monorepo.

### How It Works

1. Project has `contextunity.project.yaml` — declares graph, nodes, tools, secrets
2. The infrastructure operator runs `cu.core admin sync-policy` to read the manifest, extract required tools, and save them to Shield's database via gRPC. (In the future, this will be handled via the cu.view UI).
3. `ProjectBootstrapConfig.from_env()` validates env (service URLs). `project_id` comes from manifest at bootstrap.
4. On startup, `register_and_start(config=...)` reads the manifest, resolves secrets, validates service URLs, sends `RegisterManifest` gRPC to Router, opens BiDi stream. It then receives an Ed25519-signed `SessionToken` from Shield *with* those authorized capabilities.
5. Secret flow depends on Shield mode:
   - **Shield ON** (production): secrets → Shield via gRPC, never in bundle
   - **Shield OFF** (dev/staging): secrets inline in bundle + WARNING
5. Secrets, DSN, and domain logic **never leave the project process**

### Core Package Structure

```
cu.core/
├── manifest/             ← Declarative Layer (no env access)
│   ├── models.py         ← ContextUnityProject Pydantic schema
│   ├── generators.py     ← ArtifactGenerator (manifest → bundle)
│   └── examples/         ← Canonical manifest + docs
│
├── sdk/                  ← Runtime Layer
│   ├── config.py         ← ProjectBootstrapConfig (env → validated config)
│   ├── bootstrap.py      ← register_and_start() entry point
│   ├── stream.py         ← BiDi transport (pure, no tools)
│   ├── router_client.py  ← RouterClient (execute_tool, execute_agent)
│   └── brain/            ← BrainClient (semantic search, traces)
│
└── config.py             ← SharedConfig (service-level config)
```

## Project Types

### Type A: Django Web App (like CONTEXTMED)

```
cu-projects/my_project/
├── contextunity.project.yaml   # ← Source of truth for integration
├── src/
│   ├── my_project/             # Django project package
│   │   ├── settings.py
│   │   ├── urls.py
│   │   └── wsgi.py
│   ├── chat/                   # AI chat app
│   │   ├── apps.py             # register_and_start() — ~30 lines
│   │   ├── views.py            # Dispatch endpoint
│   │   ├── prompts.py          # System prompts + DB schema
│   │   └── templates/chat/
│   ├── core/
│   └── manage.py
├── pyproject.toml
├── example.env
└── uv.lock
```

### Type B: Standalone Agent (CLI / Temporal worker)

```
cu-projects/my_agent/
├── contextunity.project.yaml
├── src/my_agent/
│   ├── __init__.py
│   ├── __main__.py           # bootstrap_standalone() in main()
│   ├── tools.py              # @federated_tool definitions
│   ├── prompts.py
│   └── workflows/
├── pyproject.toml
└── example.env
```

---

## Step 1: contextunity.project.yaml

Copy from `services/core/src/cu.core/manifest/examples/contextunity.project.yaml` and adapt:

```yaml
apiVersion: "contextunity/v1alpha1"
kind: "ContextUnityProject"

project:
  id: "my-project"
  name: "My Project"
  tenant: "my-project"

services:
  router: { enabled: true }
  brain: { enabled: true }     # Traces
  shield: { enabled: true }    # Secret management

router:
  graph:
    id: "my-project"
    template: "sql_analytics"
    nodes:
      - name: "planner"
        type: "llm"
        model: "openai/gpt-5-mini"
        model_secret_ref: "MY_PLANNER_KEY"
        prompt_ref: "src/chat/prompts.py::PLANNER_PROMPT"
        pii_masking: true

      - name: "tool_execution"
        type: "tool"
        tool_binding: "my_sql_tool:execute" # EXECUTION CAPABILITY

      - name: "verifier"
        type: "llm"
        model: "openai/gpt-5-mini"
        model_secret_ref: "MY_VERIFIER_KEY"
        prompt_ref: "src/chat/prompts.py::VERIFIER_PROMPT"
        pii_masking: true

    edges:
      - from: "planner"
        to: "tool_execution"
      - from: "tool_execution"
        to: "verifier"
    config:
      max_retries: 2

  tools:
    - name: "my_sql_tool"
      type: "sql"
      execution: "federated"
      config:
        read_only: true
        max_rows: 500

  policy:
    ai_model_policy:
      default_ai_model: "openai/gpt-5-mini"
    tracing_enabled: true

secrets:
  - owner: "project"
    resolver: "env"
    keys: ["DATABASE_URL"]
```

Key principles:
- Each LLM node carries its own `model`, `model_secret_ref`, `prompt_ref`, `pii_masking`
- Tools bindings MUST have a suffix (`:schema`, `:execute`, or `:read`) to enforce capability isolation.
- Tools with `execution: federated` run in **your** process — DSN never leaves
- `model_secret_ref` declares the env var name, `ProjectBootstrapConfig.resolve_secrets()` validates & resolves

---

## Step 2: pyproject.toml

```toml
[project]
name = "my_project"
version = "0.1.0"
requires-python = ">=3.13"
dependencies = [
    "django>=5.1",
    "psycopg[binary]>=3.2.0",
    "pydantic>=2.6.0",
]

[project.optional-dependencies]
ai = [
    "contextunity.core",    # ContextUnity kernel — gRPC stubs + SDK
]

[build-system]
requires = ["setuptools>=61.0"]
build-backend = "setuptools.build_meta"

[tool.setuptools.packages.find]
where = ["src"]

[tool.uv.sources]
cu.core = { path = "../../contextunity/services/core", editable = true }
```

Install: `uv sync --extra ai`

---

## Step 3: example.env

```bash
# ── Database ──────────────────────────────────────────────────────
DATABASE_URL=postgres://user:password@localhost:5432/mydb

# ── Django ────────────────────────────────────────────────────────
SECRET_KEY=dev-insecure-key-change-in-production
DEBUG=True
ALLOWED_HOSTS=localhost,127.0.0.1

# ── ContextUnity SDK Config ──────────────────────────────────────
# ProjectBootstrapConfig reads these automatically via from_env()
# project_id comes from manifest (project.id), NOT from env
CU_PROJECT_SECRET=your_32_byte_base64_secret_here  # REQUIRED: HMAC signing
CU_ROUTER_GRPC_URL=localhost:50050

# Shield (required when services.shield.enabled: true in manifest)
CU_SHIELD_GRPC_URL=localhost:50054

# Brain (required when services.brain.enabled: true in manifest)
CU_BRAIN_GRPC_URL=localhost:50051

# ── LLM API Keys (resolved from env → Shield or inline) ─────────
# These env var names must match model_secret_ref in the manifest
MY_PLANNER_KEY=sk-...
MY_VERIFIER_KEY=sk-...

# ── Observability ────────────────────────────────────────────────
REDIS_URL=redis://localhost:6379/0
LANGFUSE_PUBLIC_KEY=
LANGFUSE_SECRET_KEY=
```

---

## Step 4: Bootstrapping the Project

The SDK provides ready-made bootstrap helpers that automatically discover your `contextunity.project.yaml` and handle graph registration.

### For Django Projects (Type A)

```python
# chat/apps.py
from django.apps import AppConfig
import sys
import os

class ChatConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "chat"

    def ready(self):
        # 1. Avoid double execution in Django's runserver watcher process
        is_runserver = "runserver" in sys.argv
        is_gunicorn = "gunicorn" in os.environ.get("SERVER_SOFTWARE", "")
        
        if is_gunicorn or (is_runserver and os.environ.get("RUN_MAIN") == "true"):
            # 2. Import your tools module BEFORE bootstrapping so the registry picks them up!
            import chat.tools
            
            # 3. Call the SDK bootstrap helper
            from contextunity.core.sdk.bootstrap import bootstrap_django
            bootstrap_django()
```

### For Standalone / CLI Projects (Type B)

```python
# src/my_agent/__main__.py
import asyncio
import my_agent.tools  # 1. Triggers @federated_tool registration

from contextunity.core.sdk.bootstrap import bootstrap_standalone

async def main():
    # 2. Safe, idempotent standalone bootstrap
    bootstrap_standalone()
    
    # 3. Rest of your CLI app...
    print("Agent started...")
    
if __name__ == "__main__":
    asyncio.run(main())
```

That's it. No manual gRPC boilerplate, no `prompt_map` dictionaries — the SDK handles manifest resolution and Graph API deployment automatically.

---

## Step 5: Defining Federated Tools

Tools execute **in your project**, not in the Router. All you need is the `@federated_tool` decorator.

```python
# chat/tools.py (or my_agent/tools.py)
from contextunity.core.sdk.tools import federated_tool
from contextunity.core.sdk import FederatedToolCallContext

@federated_tool("my_sql_tool")
async def execute_safe_query(sql: str, ctx: FederatedToolCallContext) -> dict:
    """All tools execute within your project process.
    The SDK automatically connects them to the Router via gRPC BiDi stream.
    """
    assert ctx.caller_tenant
    
    # ... project specific DB logic ...
    return {"status": "ok", "rows": []}
```

## Step 6: Calling Router from the Project (Initiating AI Requests)

When your Django views or background tasks need to start an AI agent, use the SDK's native `SyncRouterClient` or `RouterClient`. It encapsulates all gRPC channel lifecycle, `ContextToken` minting, and ecosystem tracing (Langfuse).

```python
# chat/views.py (or similar inside your project)
from django.http import StreamingHttpResponse
from contextunity.core.sdk.clients.router import SyncRouterClient
from contextunity.core.sdk.streaming.heartbeat import stream_with_heartbeat
from django.conf import settings

def chat_send(request):
    messages = [{"role": "user", "content": "Analyze my data"}]
    user_id = str(request.user.id) if request.user.is_authenticated else "anonymous"

    def _grpc_gen():
        # SyncRouterClient automatically mints a Client ContextToken, 
        # secures the gRPC channel, and resolves platform/tenant metadata.
        with SyncRouterClient() as client:
            yield from client.stream_agent(
                graph_name=settings.CU_AGENT_ID,
                payload={"messages": messages},
                metadata={"user_id": user_id}
            )

    def event_stream():
        """Yield SSE chunks for the browser."""
        # stream_with_heartbeat manages blocking gRPC streams and yields None 
        # every 2s to prevent Nginx/browser timeout.
        final_state = None
        
        for item in stream_with_heartbeat(_grpc_gen, timeout=2.0):
            if item is None:
                yield ": heartbeat\\n\\n"
                continue
                
            event_type, event_data, e_metrics = item

            if event_type == "progress":
                yield f"event: status\\ndata: {event_data.get('node')}\\n\\n"
            elif event_type == "result":
                final_state = event_data
            elif event_type == "done":
                # Router sent explicit completion
                break
            elif event_type == "error":
                yield f"data: {{'error': '{event_data}'}}\\n\\n"
                return
                
        # Generator finished successfully, emit final payload
        if final_state:
            yield f"data: {final_state}\\n\\n"

    return StreamingHttpResponse(event_stream(), content_type="text/event-stream")
```

Because `SyncRouterClient` automatically handles AuthBackend resolution (HMAC vs Shield Session Tokens), the `user_id` injection, and the PII processing scope, the SDK client stays perfectly Clean and framework-agnostic.

---

## Step 7: prompts.py

```python
DB_SCHEMA = """
## Tables
- users (id, name, email, created_at)
- orders (id, user_id → users.id, total, status, created_at)
"""

PLANNER_PROMPT = f"""You are a data analyst assistant.
You have access to a PostgreSQL database.

{DB_SCHEMA}

Rules:
1. Use the SQL tool to run queries
2. Return results in a clear format
"""

VERIFIER_PROMPT = """You verify SQL query results for accuracy."""
```

---

## What register_and_start() Does

1. Accepts `ProjectBootstrapConfig` (validated env config) or legacy params
2. Validates service URLs: if manifest says `shield: enabled: true` → `shield_url` required
3. Reads `contextunity.project.yaml`
4. Resolves `prompt_ref` automatically by parsing module paths (e.g. `src/chat/prompts.py::PLANNER`)
5. Resolves `model_secret_ref` via `config.resolve_secrets(manifest)` — validated, not raw os.getenv
6. Compiles bundle via `ArtifactGenerator` (manifest → flat dict, no env access)
7. Routes secrets:
   - Shield ON: syncs to Shield via gRPC **before** registration. Fails → CRITICAL, abort.
   - Shield OFF: inline in bundle + WARNING
8. Sends compiled bundle to Router via `RegisterManifest` gRPC
9. Opens BiDi `ToolExecutorStream` in background daemon thread
10. Routes tool execution requests to the functions decorated with `@federated_tool`
11. Handles reconnection with exponential backoff (5-30s)
12. Heartbeats every 30s to keep stream alive

### Secret Flow

```
                    ┌─────────────────────────┐
                    │ contextunity.project.yaml│
                    │   model_secret_ref:      │
                    │     MY_PLANNER_KEY       │
                    └────────────┬─────────────┘
                                 │
              ProjectBootstrapConfig.resolve_secrets()
              reads os.environ["MY_PLANNER_KEY"] → "sk-..."
                                 │
                    ┌────────────┴─────────────┐
                    │                          │
            Shield ON (prod)           Shield OFF (dev)
                    │                          │
          _put_secrets_to_shield()     bundle["secrets"] = {...}
          gRPC PutSecret to Shield     WARNING in logs
          bundle has NO secrets        Router stores in memory
                    │                          │
           If fails → CRITICAL         ──────────────────────
           abort bootstrap
```

---

## Common Mistakes

| Mistake | Fix |
|---------|-----|
| API keys in gRPC payloads | Use `model_secret_ref` → resolved by `ProjectBootstrapConfig` |
| Raw `os.getenv()` for SDK params | Use `ProjectBootstrapConfig.from_env()` |
| SQL executor in SDK | SDK is pure transport — tool logic lives in **your** project |
| Manual stream_executor.py | Removed — `register_and_start()` handles BiDi lifecycle |
| Missing `tool_handler` | Always pass `tool_handler=` if you have federated tools |
| `dict(response.payload)` | Use `MessageToDict(response.payload)` for nested protobuf |
| Hardcoded project names in Core | Core is project-agnostic — project identity via config/manifest |
| Shield fails silently | Shield ON + sync fail → CRITICAL abort. No silent fallback. |
| Missing cu.shield `project-sync` | The project starts, but receives `PERMISSION_DENIED` logs when attempting to use tools. Solution: The operator must manually run `cu.core admin sync-policy` to authorize the project's new tools. |

---

## Testing Checklist

- [ ] `uv sync --extra ai` installs cu.core
- [ ] `.env` has all required vars: `CU_PROJECT_SECRET`, `CU_ROUTER_GRPC_URL`, LLM keys
- [ ] `ProjectBootstrapConfig.from_env()` validates without errors
- [ ] `contextunity.project.yaml` validates: `ContextUnityProject.model_validate(yaml.safe_load(f))`
- [ ] Router logs `Registered | tools=[...] graph=...` on startup
- [ ] BiDi stream logs `Ready (session #1) | tools=[...]`
- [ ] Dispatch returns tool-executed results
- [ ] No API keys in gRPC payloads — all via Shield or inline bundle
- [ ] Reconnection works (stop/start Router)
- [ ] Shield ON: keys visible in Shield, NOT in bundle
- [ ] Shield OFF: WARNING in logs about inline secrets


# ==========================================================================
# FILE: .agent/skills/no_business_logic/SKILL.md
# ==========================================================================

---
name: no_business_logic
description: Use continuously when building packages in ContextUnity to enforce the absolute boundary between platform infrastructure (cu.*) and domain logic (projects/*).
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
# FILE: .agent/skills/planning/SKILL.md
# ==========================================================================

---
name: Planning Mode
description: How to enter planning mode and manage task execution plans
---

# Planning Mode Skill

Use this skill when a task has 3+ steps and requires structured execution.

## When to Activate

Automatically activate when:
- The request involves multiple files or services
- The request requires sequential steps with dependencies
- The request involves refactoring, migration, or architecture changes
- The user explicitly asks for a plan

## Planning Procedure

### Step 1: Analyze Scope

Before writing a plan, gather information:

```
1. What files/services are affected?
2. What are the dependencies between changes?
3. What tests exist for the affected code?
4. What is the blast radius? (Low/Medium/High)
5. Are there relevant KIs or lessons.md entries?
```

### Step 2: Write Plan to .agent/todo.md

Create or update `.agent/todo.md`:

```markdown
## Task: <Descriptive Title>
Date: 2026-02-14
Status: 🔄 In Progress
Complexity: Simple | Medium | Complex | Critical
Blast Radius: Low (1 service) | Medium (2-3) | High (4+)

### Context
Brief description of why this task exists and what it aims to achieve.

### Pre-flight Checks
- [ ] Read relevant KIs
- [ ] Check .agent/lessons.md for related learnings
- [ ] Identify affected test suites
- [ ] Assess regression risk

### Steps
- [ ] Step 1: <description>
  - Files: `path/to/file.py`
  - Risk: low
- [ ] Step 2: <description>
  - Files: `path/to/other.py`
  - Depends on: Step 1
  - Risk: medium
- [ ] Step 3: Verify
  - Run: `uv run pytest tests/`
  - Check: services start correctly

### Risks & Mitigations
| Risk | Probability | Impact | Mitigation |
|------|------------|--------|------------|
| Breaking existing tests | Medium | High | Run full test suite before and after |
| Proto compatibility | Low | Critical | Add fields as optional only |

### Completion Criteria
- [ ] All tests pass
- [ ] Linting clean
- [ ] User acknowledged summary
```

### Step 3: Present Plan

Show the plan to the user with:
1. Summary of what will happen
2. Risk assessment
3. Estimated number of steps
4. Request for approval

### Step 4: Execute

Work through the plan step by step:
1. Check off completed items in .agent/todo.md
2. After each major step, provide brief status update
3. If a step fails, document why and adjust plan
4. If scope changes, update plan and re-confirm with user

### Step 5: Close

When all steps are done:
1. Mark task as ✅ Complete in .agent/todo.md
2. Provide completion summary
3. Move any discovered tech debt to .agent/backlog.md
4. Record lessons in .agent/lessons.md if applicable

## File Locations

| File | Purpose |
|------|---------|
| `.agent/todo.md` | Active task plans |
| `.agent/backlog.md` | Discovered tech debt and future work |
| `.agent/lessons.md` | Categorized learnings from mistakes |

## Integration with ContextUnity

### Service-level tasks
When working on a specific service, also check:
- `services/<name>/AGENTS.md` — service-specific context
- `services/<name>/tests/` — existing test coverage
- `.agent/skills/<name>_ops/SKILL.md` — operational procedures

### Cross-service tasks
For tasks touching multiple services:
1. Start with `tests/test_architecture_conformance.py` to understand constraints
2. Check `rules/service-integration-rules.md` for integration patterns
3. Plan proto changes FIRST (they affect everything downstream)


# ==========================================================================
# FILE: .agent/skills/project_registration/SKILL.md
# ==========================================================================

---
name: project_registration
description: How project registration works in ContextUnity, including differences between Open-Source (HMAC) and Enterprise (Shield/Ed25519) modes.
---

# ContextUnity Project Registration Flow

The registration flow bridges the gap between an independent project application (e.g. Django) and the central ContextUnity infrastructure (`cu.router`, `cu.shield`).

When a project starts, it has a local `contextunity.project.yaml` manifest. The goal of registration is to securely notify the infrastructure about the project's identity, its allowed tools, and graph configurations.

There are two primary operation modes dictating how this flow works:

---

## 1. Open-Source Mode (HMAC-based)

In environments without `cu.shield`, projects rely on a shared symmetric key (`CU_PROJECT_SECRET`).

**Flow:**
1. **Bootstrap:** Project application calls `register_and_start` via the SDK.
2. **Key Loading:** SDK reads `CU_PROJECT_SECRET` from the environment.
3. **Registration:** SDK sends a gRPC `RegisterManifest` stream to `cu.router`.
4. **Authentication:** `cu.router` receives `x-context-token`, verifies it using the HMAC secret configured in its own environment, and registers the project's manifest in memory.
5. **Execution:** All subsequent requests (like LLM execution tasks) are signed via HMAC.

⚠️ **Limitations:** This mode lacks token attenuation, strict policy enforcement, and auditability.

---

## 2. Enterprise Mode (Shield / Ed25519)

When `cu.shield` is deployed, the system transitions to a zero-trust, capability-based security model using asymmetric cryptography (Ed25519). 

### Phase A: Administrative Policy Sync (The Pre-requisite)
Changing `contextunity.project.yaml` is not enough. The project's policy MUST be synchronized with `cu.shield`'s database by an administrator.

**How it works seamlessly via Ansible:**
We use a dedicated ansible playbook (`shield_register.yml`) executed on the `cu-shield` host itself where TLS certificates and `SHIELD_MASTER_KEY` are securely available.
From the project repository, you simply run:
```bash
./deploy.sh shield_register_project
```
Under the hood, this mints a transient administrative token and runs `uv run python -m cu.core.cli.admin sync-policy /path/manifest.yaml` via gRPC (over TLS) to `cu.shield`, storing the 15+ permissions natively.

### Phase B: Runtime Registration Flow
Once the policy is synced, the project can start safely:
1. **Initial Bootstrap:** Project SDK calls `register_and_start`.
2. **Session Minting:** Because `services.shield.enabled` is `true` in the manifest, the SDK makes a gRPC call to `cu.shield` to `IssueSessionToken`.
3. **Token Issuance:** `cu.shield` checks its database (populated in Phase A), signs an Ed25519 Session Token, and returns it to the project.
4. **Router Registration:** The SDK sends `RegisterManifest` to `cu.router` using the new Session Token in the `authorization` header.
5. **Transitive Trust:** `cu.router` extracts the Ed25519 token (kid format: `project:session-vN`). It recognizes Enterprise mode, fetches the public key from `cu.shield` (if not cached), and verifies the signature. 
   *(Note: The legacy `x-context-token` is still sent for identity enrichment, but the interceptors intelligently bypass HMAC warnings in Enterprise mode due to transitive trust).*
6. **Execution:** Nodes inside `cu.router` generate properly attenuated child tokens for individual tools before executing them via bidirectional streams.

---

## Common Debugging Scenarios

### "No HMAC secret found for project" (Warning log on Router)
If you see this warning during Enterprise startup, it means the `cu.router` interceptor incorrectly fell back into the HMAC path instead of honoring the Ed25519 session token. Check that `cu.core/security/interceptors.py` properly identifies the `kid` version as `session` and applies transitive trust to the identity token.

### "sqlite3.OperationalError: attempt to write a readonly database"
**Symptom:** `sync-policy` fails on the Shield host.
**Fix:** The `shield.db` file (and its directory) belongs to `root` but `cu.shield` runs as the `contextunity` user. Fix permissions:
`chown contextunity:contextunity /opt/cu.shield/data/shield.db && chmod 660 /opt/cu.shield/data/shield.db`

### "Delegation violation: requested permissions exceed parent scope"
**Symptom:** AI Analyst fails suddenly while trying to call a tool (e.g. `tool:medical_sql:execute`).
**Cause:** The policy inside Shield database is outdated. It lacks the newly appended tool from the project manifest.
**Fix:** Run `./deploy.sh shield_register_project` to update the permissions in Shield, then **restart the project web service** to flush its cached session token.


# ==========================================================================
# FILE: .agent/skills/router_ops/SKILL.md
# ==========================================================================

---
name: Router Operations
description: Manage cu.router agents (LangGraph) and RAG pipeline.
---

# Router Operations Skill

Use this skill to manage reasoning agents, LLM routing, RAG pipeline, and plugin system.

## Architecture

```
services/router/src/cu.router/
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
│   │   ├── registry.py            # model_registry (MANDATORY)
│   │   └── llm/                   # OpenAI, Anthropic, Vertex, Perplexity, Groq, RLM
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

Manifest-based plugin system in `core/plugins.py`:

```
plugins/my-plugin/
├── plugin.yaml    # Manifest (name, version, capabilities)
└── plugin.py      # Entry point: on_load(ctx: PluginContext)
```

Capabilities: `tools`, `graphs`, `connectors`, `providers`, `transformers`.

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
- **Shield tools**: `shield_scan`, `policy_check`, `compliance_check`, `audit_log` (auto-registered if cu.shield installed)
- **Zero tools**: `anonymize_text`, `deanonymize_text`, `check_pii`, `apply_persona` (auto-registered if cu.zero installed)
- **Dual-mode**: local (package import) or gRPC (`CU_SHIELD_GRPC_HOST` / `CU_ZERO_GRPC_HOST`)

### Error Message Hygiene
- HTTP API (`api/dispatcher.py`) returns generic `"Internal server error"` — NEVER `str(e)`
- gRPC errors use sanitized messages; details logged server-side
- `validate_dispatcher_access` is called ONCE per RPC (after payload parsing, with tenant_id)

## Running Router

```bash
cd services/router

# Run as API server
uv run cu.router serve --host 0.0.0.0 --port 8000

# Run tests
uv run --package cu.router pytest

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

Router RPCs defined in `services/core/protos/router.proto`.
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

## Error Handling for Fallback
Providers MUST convert SDK errors to proper types so fallback orchestrator handles them correctly:
```python
from ..types import ModelQuotaExhaustedError, ModelRateLimitError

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

## Agent Wrapper Contract
- **Return type**: Node functions MUST return `dict` (partial state update).
- **Async steps**: If calling an async step, you MUST `await` it. Returning a coroutine object will crash LangGraph synchronization.

## Golden Path: Adding a New LLM Provider
1. **Create module**: `modules/models/llm/newprovider.py`
   - Implement `BaseModel` with `generate()` and `stream()` methods
   - Convert SDK errors to `ModelQuotaExhaustedError`/`ModelRateLimitError`
   - Use `@model_registry.register_llm("newprovider", "*")` decorator
2. **⚠️ CRITICAL: Add to BUILTIN_LLMS** in `modules/models/registry.py`:
   ```python
   BUILTIN_LLMS: dict[str, str] = {
       "newprovider/*": "contextrouter.modules.models.llm.newprovider.NewProviderLLM",
   }
   ```
   **Without this, the provider won't be found at runtime!**
3. **Add config**: Create settings in `core/config/sections/`
4. **Disable SDK retries**: Set `max_retries=0` in SDK — FallbackModel handles it natively.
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
# FILE: .agent/skills/security_model/SKILL.md
# ==========================================================================

---
name: security_model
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
python -m cu.core.cli.mint hmac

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

**Manifest-Driven Capability Stripping:** Inside cu.router's LangGraph, every node execution is wrapped. Before invoking the LLM, the router automatically attenuates the in-memory token to grant *only* the scopes declared for that specific node in `contextunity.project.yaml` (e.g., `shield:secrets:read:<tenant>/api_keys/SPECIFIC_KEY`), dropping all other privileges. This limits the blast radius of any prompt injection attack.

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
5. **cu.view**: Renders `📝 v:a1b2c3d4` badge in trace step headers.

### When signing is skipped

- Node has no `prompt_ref` (tool nodes, routing nodes) — nothing to sign

---

## Key Files

| File | Purpose |
|------|---------|
| `cu.core/signing.py` | AuthBackend, HmacBackend, SessionTokenBackend, get_signing_backend |
| `cu.core/tokens.py` | ContextToken, TokenBuilder |
| `cu.core/permissions/` | has_tool_access, Permissions constants |
| `cu.core/token_utils.py` | serialize_token, parse_token_string, verify_token_string |
| `cu.core/security/interceptors.py` | ServicePermissionInterceptor (per-project verification) |
| `cu.core/sdk/bootstrap/` | register_and_start, set_signing_backend, _sign_prompt_integrity |
| `cu.core/sdk/prompt_integrity.py` | compute_prompt_version, sign_prompt, verify_prompt |
| `cu.router/cortex/graphs/secure_node.py` | Runtime prompt verification + provenance injection |

---

## References

- `plans/security_asymmetric_isolation.plan.md` — implementation plan
- `docs/website/src/content/docs/core/security.md` — Security Integration (website source)
- `AGENTS.md` — Security section


# ==========================================================================
# FILE: .agent/skills/service_contracts/SKILL.md
# ==========================================================================

---
name: service_contracts
description: How to verify ContextUnity service API contracts, proto definitions, and cross-service compliance.
---

# Service Contracts Verification

This skill explains the ContextUnity service architecture and how to verify that
all API contracts, proto definitions, and cross-service integrations are consistent.

## Architecture Overview

ContextUnity is a monorepo with 8 services, all communicating via **ContextUnit** — the universal data envelope:

```
contextcore      — Kernel: types, tokens, protos, signing, discovery
contextbrain     — Knowledge Storage: vector search, graph, news engine
contextrouter    — Agent Orchestration: LangGraph, tools, dispatcher
contextcommerce  — PIM: harvester, gardener, product matching
contextworker    — Temporal-based background task runner
contextshield    — AI Firewall: policy engine, compliance, audit
contextzero      — Privacy Proxy: PII masking, personas, ephemeral encryption
contextview      — Admin Dashboard (Django/Wagtail)
```

## The ContextUnit Protocol

**Every** gRPC call uses `ContextUnit` (defined in `context_unit.proto`) as both request and response.
However, **DO NOT** construct protobuf messages directly.
Always use the Pydantic `ContextUnit` model from `contextcore.sdk`.

### The Golden Rule
1. Instantiate: `unit = ContextUnit(payload={...}, provenance=["..."])`
2. Serialize: `req = unit.to_protobuf(context_unit_pb2)`
3. Deserialize: `unit = ContextUnit.from_protobuf(resp)`

**Forbidden Pattern:**
`unit = context_unit_pb2.ContextUnit()` -> ❌ STRICTLY FORBIDDEN.

Domain data goes in `payload` (a `google.protobuf.Struct`).

### Proto ↔ Pydantic Mapping

| Proto field      | Pydantic field    | Type                |
|-----------------|-------------------|---------------------|
| `unit_id`       | `unit_id`         | UUID / string       |
| `trace_id`      | `trace_id`        | UUID / string       |
| `payload`       | `payload`         | Struct / dict       |
| `provenance`    | `provenance`      | repeated string     |
| `chain_of_thought` | `chain_of_thought` | CotStep[]      |
| `metrics`       | `metrics`         | UnitMetrics         |
| `security`      | `security`        | SecurityScopes      |
| `created_at`    | `created_at`      | Timestamp/datetime  |

## Service Protos

| Proto file       | Service           | Package           | RPCs |
|-----------------|-------------------|-------------------|------|
| `brain.proto`   | BrainService      | `cu.brain`    | 12   |
| `router.proto`  | RouterService     | `cu.router`   | 4    |
| `commerce.proto`| CommerceService   | `cu.commerce` | 7    |
| `worker.proto`  | WorkerService     | `cu.worker`   | 3    |
| `shield.proto`  | ShieldService     | `cu.shield`   | 8    |
| `zero.proto`    | ZeroService       | `cu.zero`     | 6    |
| `admin.proto`   | AdminService      | `contextunity`    | 14   |

## Key API Contracts to Verify

### 1. Shield Firewall API

The **actual** Shield API is:
```python
from contextunity.shield import Shield
shield = Shield()
result = shield.check(user_input="...", context="...")  # ← .check() NOT .scan()
result.allowed    # bool
result.blocked    # bool
result.flags      # list of Flag objects
result.severity   # Severity enum
result.latency_ms # float
```

⚠️ **Common Mistake**: Using `shield.scan()` instead of `shield.check()`.
The Router tools map this correctly: `shield_scan` tool → calls `shield.check()`.

### 2. SecurityGuard API

`contextcore.security.SecurityGuard` wraps Shield:
```python
guard = get_security_guard()
result = guard.check_input(user_input="...", context_text="...")
result.allowed   # bool
result.reason    # str
result.blocked   # property (not result.allowed)
```

### 3. ContextToken API

```python
from contextunity.core.tokens import ContextToken, TokenBuilder

token.has_permission("catalog:read")    # exact match
token.can_access_tenant("acme")         # True if empty allowed_tenants (admin)
token.can_read(security_scopes)         # against SecurityScopes
token.can_write(security_scopes)        # against SecurityScopes
token.is_expired()                      # checks exp_unix

builder = TokenBuilder()
builder.mint_root(user_ctx={}, permissions=[...], ttl_s=3600, allowed_tenants=[...])
builder.attenuate(token, permissions=[...])
builder.verify(token, required_permission="...")
builder.verify_unit_access(token, unit, operation="read"|"write")
```

### 4. Token Serialization Flow

```
ContextToken → serialize_token(token) → "kid.payload_b64.signature" → parse_token_string(str) → ContextToken
```

Backends: `UnsignedBackend` (dev), `Ed25519Backend` / `KmsBackend` (prod, from contextunity.shield).

### 5. Proto Exports

Generated stubs live in two locations:
- `cu/core/` — older stubs (brain, commerce, router, worker, context_unit)
- `cu/core/generated/` — newer stubs including shield and zero

**Both must be importable.** The `compile_protos.sh` script generates to `generated/`
and also copies to root for backward compatibility.

### 6. SecureTool Contract

Every tool in Router is wrapped in `SecureTool` (enforced at registration):

```python
from contextunity.router.modules.tools import SecureTool

# SecureTool enforces:
# - required_permission: token must have `tool:{name}` (auto-generated)
# - bound_tenant: tool only executes for its owning tenant
# - skip_auth: False by default — only mark_infra() can bypass
# - _enforce_permission() runs on EVERY _run()/_arun() call

# Key behaviors:
# - admin:all in token → bypasses tenant isolation (god-mode)
# - ImportError on contextcore.permissions → PermissionError (fail-closed)
# - No token → PermissionError (fail-closed)
```

⚠️ **Common Mistake**: Registering tools without `bound_tenant`. All tools registered via `RegisterTools` automatically get `bound_tenant=project_id`.

### 7. Registration Security Contract (Three-Layer)

When security is enabled, `RegisterTools` enforces:
- **Layer A**: `token.allowed_tenants` must include `project_id`
- **Layer B**: `has_registration_access(perms, project_id)` — project-specific or generic
- **Layer C**: Redis project registry — server-side ownership verification

Permission hierarchy:
- `tools:register:acme` — project-specific (preferred)
- `tools:register` — generic (admin use only)
- `admin:all` — superadmin bypass

`DeregisterTools` also enforces Layers A+B and cleans up stream secrets.

### 8. __init__.py Exports

Every module MUST export all public API in `__all__`.
Every public import MUST be listed in the parent `__init__.py`.
This is enforced by the contextcore-rules.md user rule.

### 9. Exception Hierarchy Contract

All service exceptions MUST inherit from `contextcore.exceptions.ContextUnityError`:

```python
from contextunity.core.exceptions import ContextUnityError

# ✅ Service-specific base:
class ContextbrainError(ContextUnityError): pass

# ✅ gRPC handlers from contextunity.core:
from contextunity.core.exceptions import grpc_error_handler

# ❌ NEVER: bare Exception, copy-paste of ErrorRegistry or gRPC handlers
```

Exception codes map to gRPC status codes via `get_grpc_status_code()` in `contextcore.exceptions`.

| Error Code | gRPC Status |
|------------|-------------|
| `SECURITY_ERROR` | `PERMISSION_DENIED` |
| `CONFIGURATION_ERROR` | `FAILED_PRECONDITION` |
| `RETRIEVAL_ERROR` | `NOT_FOUND` |
| `STORAGE_ERROR` / `DB_CONNECTION_ERROR` | `UNAVAILABLE` |
| `MODEL_ERROR` | `INTERNAL` |
| `INGESTION_ERROR` / `TRANSFORMER_ERROR` | `INVALID_ARGUMENT` |

## How to Run Contract Tests

```bash
# From workspace root:
uv run --project services/router pytest services/cu/router/tests/unit/test_service_contracts.py -v

# Exception contract tests:
uv run --project services/brain pytest services/cu/brain/tests/unit/test_exceptions_contract.py -v
uv run --project services/router pytest services/cu/router/tests/unit/test_exceptions_contract.py -v

# Individual service tests:
uv run --project services/zero pytest services/cu/zero/tests/ -v
uv run --project services/shield pytest services/cu/shield/tests/ -v
uv run --project services/core pytest services/cu/core/tests/ -v
```

## Common Contract Errors

1. **API mismatch**: Using `Shield.scan()` instead of `Shield.check()`
2. **Missing proto exports**: New protos not added to `cu/core/__init__.py`
3. **Payload field naming**: Proto Struct preserves snake_case, not camelCase
4. **Token tenant check**: Empty `allowed_tenants` means admin (all tenants), NOT blocked
5. **SecurityScopes empty**: Empty read/write scope means unrestricted, NOT denied
6. **ContextUnit.from_protobuf** vs direct pb2 access: Always use SDK models when possible
7. **Bare Exception subclass**: Service errors MUST inherit `ContextUnityError`, not `Exception`
8. **Copy-pasted gRPC handlers**: Import `grpc_error_handler` from `contextcore.exceptions`


# ==========================================================================
# FILE: .agent/skills/shield_policy/SKILL.md
# ==========================================================================

---
name: shield_policy
description: How to manage, synchronize, and debug cu.shield project policies, including permissions, token attenuation, and the SyncProjectPolicy CLI tool.
---

# cu.shield Policy Management

## When to Use This Skill

- You changed `contextunity.project.yaml` but the new permissions or tools are returning `PERMISSION_DENIED` or `Attenuation violation`.
- You need to register a new project's capabilities in the ContextUnity ecosystem.
- You are debugging token mismatches between what the project requests and what the Router allows.

---

## ⚠️ Core Concept: Zero-Trust Policy Sync

**Changing the `contextunity.project.yaml` manifest does NOT automatically update the project's permissions in the running system.**

By design in our Zero-Trust architecture, a project application (e.g., the Django backend) **cannot** unilaterally elevate its own privileges by altering its manifest and sending it to Shield. The policies enforced by `cu.shield` live inside `shield.db` and dictate what Session Tokens are issued to the project.

The policy must be **explicitly synchronized** by a top-level administrative process (like Ansible, a CI pipeline, or an administrator) using the `SHIELD_MASTER_KEY`.

---

## How to Synchronize a Project Policy

If you modified the permissions or `tools` in a project's `contextunity.project.yaml`, you must push these changes to Shield's database.

```bash
# 1. Point to the cu.shield gRPC service
export CU_SHIELD_GRPC_URL=localhost:50054

# 2. Provide the infrastructure master key (allows admin token minting)
export SHIELD_MASTER_KEY=your_base64_master_key_here

# 3. Run the synchronization command using cu.core admin CLI
uv run --package cu.core python -m cu.core.cli.admin sync-policy /path/to/project/contextunity.project.yaml
```

**Expected output:**
```
🔄 Syncing policy for 'contextmed' via gRPC to localhost:50054...
✅ Policy updated for 'contextmed'
```

### Applying the New Policy

After successfully syncing the policy, the running application might still be using a cached Session Token with the old permissions. 
**You must restart the project's application server (e.g., Django / FastAPI)** so that it abandons its cached session token and requests a fresh one from Shield.

---

## Troubleshooting

### "Attenuation violation: requested permissions exceed parent scope"
**Symptom:** The `cu.router` graph execution fails with an error that `['tool:my_new_tool']` exceeds the parent scope.
**Cause:** 
1. The tool `my_new_tool` was not present in the project's policy in `shield.db` when the Session Token was minted.
2. The `cu.router`'s `TokenBuilder` tries to strip privileges down for a specific node execution but notices the project's master token doesn't even possess the requested privilege.
**Fix:** Run `sync-policy` for the project and **restart the project's web service**.

### "Shield: SyncProjectPolicy denied — invalid token"
**Symptom:** The `sync-policy` command fails with a cryptographic verification error.
**Cause:** The `SHIELD_MASTER_KEY` provided in the environment variable does not match the key that `cu.shield` was started with, or `cu.shield` was started without the master key and is in an inconsistent PKI state.
**Fix:** Verify `SHIELD_MASTER_KEY` matches the `.env.services` or `services/shield/.env` configuration, and ensure Shield was started successfully.

### "gRPC connection failed: StatusCode.UNAVAILABLE"
**Symptom:** The Sync CLI cannot reach Shield.
**Cause:** Shield is not running or `CU_SHIELD_GRPC_URL` is configured incorrectly.
**Fix:** Ensure Shield is running (e.g., via `./infrastructure/scripts/start_contextunity_services.sh shield` or `uv run python -m cu.shield`) and the port matches the environment variable.

---

## Token Attenuation Internals

Tokens start with broad policies (e.g., `tool:*`) and are systematically stripped down to specific execution scopes (e.g., `tool:medical_sql`) just before a LangGraph node executes an LLM call.

- **Storage:** Shield parses the tool names from `contextunity.project.yaml` (stripping execution suffixes like `:execute`) and stores the base string in `shield.db`.
- **Validation:** When `cu.router` wraps a graph node, it takes the project's broad Token and attempts to build an "Execution Token". If the exact requested capability (or a wildcard prefix like `tool:*`) exists in the broad Token, the Execution Token is successfully minted with the reduced scope.


# ==========================================================================
# FILE: .agent/skills/spatial_ops/SKILL.md
# ==========================================================================

---
name: spatial_ops
description: Architectural rules and constraints for ContextSpatial (Audio, VR, AR, and Vision Recognition engines).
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
# FILE: .agent/skills/verification/SKILL.md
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
Any change to `protos/` files affects ALL downstream services. See `cu.core-rules.md`.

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
# FILE: .agent/skills/view_ops/SKILL.md
# ==========================================================================

---
name: View Operations
description: Manage cu.view admin dashboard, MCP server, agent configs, and observability.
---

# View Operations Skill

Use this skill to manage the cu.view admin dashboard, MCP tools, agent configurations, and service observability.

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

## Running cu.view

```bash
cd services/view

# Django dev server
uv run python src/manage.py runserver

# MCP server (stdio mode — for Cursor/Claude Desktop)
uv run python -m contextunity.mcp.server

# MCP server (SSE mode — for web clients)
uv run python -m contextunity.mcp.server --sse --port 8101

# Run tests
uv run --package cu.view pytest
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
# FILE: .agent/skills/view_template_debug/SKILL.md
# ==========================================================================

---
name: View Template Debug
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
# FILE: .agent/skills/worker_ops/SKILL.md
# ==========================================================================

---
name: Worker Operations
description: Manage cu.worker Temporal workflows, schedules, and agent registry.
---

# Worker Operations Skill

Use this skill to manage Temporal workflows, schedules, and the agent registry.

## Architecture

```
services/worker/src/cu.worker/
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
python -m cu.worker

# Temporal worker — runs registered workflow/activity modules
python -m cu.worker --temporal

# Specific modules only
python -m cu.worker --temporal --modules harvest gardener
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
python -m cu.worker.schedules create --tenant-id myproject

# List all schedules
python -m cu.worker.schedules list

# Pause/trigger/delete
python -m cu.worker.schedules pause <schedule-id>
python -m cu.worker.schedules trigger <schedule-id>
python -m cu.worker.schedules delete <schedule-id>
```

## Running Worker

```bash
cd services/worker

# Run gRPC service
uv run python -m cu.worker

# Run Temporal worker
uv run python -m cu.worker --temporal

# Run tests
uv run --package cu.worker pytest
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

All Worker RPCs defined in `services/core/protos/worker.proto`.
Key methods: StartWorkflow, GetTaskStatus, ExecuteCode.

## Security Notes

- `GetTaskStatus` validates token permissions but does NOT leak permission details in error messages
- Error messages use generic text; details are logged server-side
- SubAgentExecutor validates token expiration and `worker:execute` permission


# ==========================================================================
# FILE: .agent/skills/workshop_ops/SKILL.md
# ==========================================================================

---
name: workshop_ops
description: Architectural rules and constraints for ContextWorkshop (IDE, Visual Builder, and Pulumi Automation).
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
- **Connectivity**: Uses `cu.router` as the communication gateway for agent management.

## Constraints
- **Separation of Logic**: The workshop manages the lifecycle and visualization but does not contain the business logic of the agents themselves.
- **Security**: Requires high-privilege credentials for Pulumi deployments, which must be handled with extreme care.


# ==========================================================================
# FILE: extensions/commerce/AGENTS.md
# ==========================================================================

# ContextCommerce — Agent Instructions

Domain layer: Enterprise Django PIM, catalogue schemas, Harvester (supplier integrations), data enrichment loops, and product matching engine.

**License Context**: Paid Commercial Enterprise Service 🔒

## Entry & Execution
- **Workspace**: `extensions/commerce/`
- **Application Execution**: standard Django commands (`uv run python manage.py runserver`).
- **Tests**: `uv run pytest src/ -v` (set `DJANGO_SETTINGS_MODULE=config.settings` when needed).
- **Lint**: `uv run ruff check src/`

## Code Standards
You MUST adhere to [Code Standards](../../.agent/skills/code_standards/SKILL.md): 400-line limit, Pydantic strictness, `mise` sync, Ruff compliance.

## Architecture

```
src/contextunity/commerce/
├── catalogue/                # Canonical product domain (models, admin, search)
├── harvester/                # Supplier data ingestion (fetchers, transformers, models)
├── pim/                      # PIM admin views and templates
├── mcp/                      # FastMCP server (17 tools: products, suppliers, matching, enrichment)
├── tasks/                    # Background tasks via Huey (Redis)
├── modules/                  # Business logic pipelines (harvester, matcher, sync)
├── search/                   # Postgres full-text search
├── wiki/                     # Knowledge metadata (brands, technologies)
├── api/                      # REST API for AI enrichment/panels
└── core/                     # App config, ImageProcessor, translations
```

## Strict Boundaries
- **Harvester vs Catalogue**: `harvester` models (`DealerProduct`) must NEVER leak raw supplier names into public `catalogue` schemas without an explicit `Matching` confirmation step.
- **Background Tasks**: Commerce uses **Huey** (Redis) for background tasks, NOT Temporal. Tasks live in `tasks/`.
- **Django Integration**: Ensure any added commands or scripts load Django settings correctly via `os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")`.
- **i18n**: When dealing with multi-language texts, respect the local Django translation utilities.

## Further Reading
- **Full Architecture & API Docs**: [Astro Docs: ContextCommerce](../../docs/website/src/content/docs/extensions/commerce/index.mdx)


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
You MUST adhere to [Code Standards](../../.agent/skills/code_standards/SKILL.md): 400-line limit, Pydantic strictness, `mise` sync, Ruff compliance.

## Architecture

```
src/contextunity/core/
├── manifest/                    # Declarative Layer
│   ├── models.py                # ContextUnityProject (Pydantic schema)
│   ├── generators.py            # ArtifactGenerator (manifest → bundles)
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
├── *_pb2.py                     # Generated: gRPC stubs (8 protos)
└── *_pb2_grpc.py                # Generated: gRPC stubs

protos/
├── brain.proto                  # BrainService (17 RPCs)
├── commerce.proto               # CommerceService (8 RPCs)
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
- [Astro Docs: ContextCore](../../docs/website/src/content/docs/core/)
- [Core Skill](../../.agent/skills/contextcore/SKILL.md)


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
You MUST adhere to [Code Standards](../../.agent/skills/code_standards/SKILL.md): 400-line limit, Pydantic strictness, `mise` sync, Ruff compliance.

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
├── ingestion/rag/             # RAG pipeline & NLP processors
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
- **Exception Hierarchy**: All exceptions extend `ContextUnityError`. Use `@grpc_error_handler` / `@grpc_stream_error_handler`.

## gRPC Interface
Proto definitions: `packages/core/protos/brain.proto`

| Handler | Methods | Location |
|---------|---------|----------|
| Knowledge | Search, Upsert, GraphSearch, CreateKGRelation | `handlers/knowledge.py` |
| Memory | AddEpisode, GetRecentEpisodes, UpsertFact, GetUserFacts | `handlers/memory.py` |
| Taxonomy | GetTaxonomy, SyncTaxonomy, UpsertTaxonomy | `handlers/taxonomy.py` |
| Commerce | GetProducts, UpdateEnrichment | `handlers/commerce.py` |
| News | UpsertNewsItem, GetNewsItems, UpsertNewsPost | `handlers/news.py` |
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
    token = validate_token_for_read(context, params.tenant_id)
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
- Always enforce `unit.payload.tenant_id` — isolation is query-level

## Further Reading
- [Astro Docs: ContextBrain](../../docs/website/src/content/docs/brain/)
- [Brain Operations Skill](../../.agent/skills/brain_ops/SKILL.md)


# ==========================================================================
# FILE: services/router/AGENTS.md
# ==========================================================================

# ContextRouter — Agent Instructions

AI Gateway and Agent Orchestration: LangGraph agents, LLM provider routing, RAG pipeline, tool dispatch, and protocol adapters.

## Entry & Execution
- **Workspace**: `services/router/`
- **Run**: `uv run python -m contextunity.router` (gRPC) or `contextunity.router serve` (API)
- **Tests**: `uv run --package contextunity-router pytest`
- **Lint**: `uv run ruff check .`

## Code Standards
You MUST adhere to [Code Standards](../../.agent/skills/code_standards/SKILL.md): 400-line limit, Pydantic strictness, `mise` sync, Ruff compliance.

## Architecture

```
src/contextunity/router/
├── modules/
│   ├── models/                    # LLM registry + providers
│   │   ├── registry.py            # BUILTIN_LLMS (CRITICAL!)
│   │   ├── types.py               # ModelRequest, error types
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
│   │   ├── dispatcher.py          # Central graph router
│   │   ├── dispatcher_agent/      # Dispatcher agent
│   │   ├── rag_retrieval/         # RAG pipeline graph
│   │   ├── commerce/gardener/     # Taxonomy classifier
│   │   ├── commerce/matcher/      # Product linking (RLM)
│   │   ├── news_engine/           # Multi-stage news pipeline
│   │   ├── analytics/             # Data analytics
│   │   └── sql_analytics/         # SQL-based analytics
│   ├── services/graph/            # GraphService (modular)
│   ├── runners/                   # Graph entry points
│   └── prompting/                 # Prompt management
│
├── service/                       # gRPC service (mixin-based)
│   ├── dispatcher_service.py      # DispatcherService (composes mixins)
│   ├── server.py                  # gRPC server setup
│   ├── payloads.py                # Request/response payloads
│   ├── security.py                # validate_dispatcher_access
│   ├── stream_executors.py        # StreamExecutorManager (bidi routing)
│   └── mixins/                    # execution, registration, stream, persistence
│
├── core/                          # Configuration and infrastructure
│   ├── config/                    # RouterConfig (Pydantic sections)
│   ├── plugins.py                 # Plugin manifest, loading
│   ├── registry.py                # Graph + tool registry
│   ├── flow_manager.py            # Conversation flow management
│   ├── memory.py                  # Memory management
│   ├── brain_token.py             # Brain token utilities
│   ├── state.py                   # Core state management
│   ├── types.py                   # Core type definitions
│   ├── interfaces.py              # Abstract interfaces
│   └── exceptions.py              # ContextrouterError hierarchy
│
├── api/                           # REST/HTTP API (FastAPI)
└── cli/                           # CLI commands
```

## Strict Boundaries
- **Model Registry ONLY**: All LLM calls go through `model_registry`. FORBIDDEN: direct provider imports in `cortex/graphs/`.
- **ContextUnit Protocol**: All data crossing module boundaries uses `ContextUnit` from `contextunity.core`.
- **Project Isolation**: No hardcoded project-specific logic. Use plugin framework or tool registrations.
- **Config-First**: Use `RouterConfig` classes. No direct `os.environ`.
- **No RAG Logic**: Router handles routing and orchestration; Brain handles retrieval storage.
- **Factory + Strict Config**: All graphs MUST use Pydantic config injection, never hardcoded models in nodes.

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

## Security Architecture

### Token as Single Point of Truth (SPOT)
Identity fields (`user_id`, `tenant_id`) are **never** in request payloads. `ContextToken` is the exclusive source.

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
| `ROUTER_PORT` | gRPC server port (default 50052) |
| `REDIS_URL` | Service discovery and persistence |
| `CU_ROUTER_DEFAULT_LLM` | Baseline LLM (e.g. `openai/gpt-5-mini`) |
| `CU_ROUTER_FALLBACK_LLMS` | Comma-separated global fallback chain |
| `CU_BRAIN_GRPC_URL` | Override for Brain host |
| `CU_SHIELD_GRPC_URL` | Override for Shield host |

## Golden Paths

### Adding a New LLM Provider
1. Create `modules/models/llm/newprovider.py` — implement `generate()` and `stream()`
2. **CRITICAL**: Add to `BUILTIN_LLMS` in `modules/models/registry.py`
3. Add config section in `core/config/sections/`
4. Set `max_retries=0` in SDK — FallbackModel handles retries
5. Add tests: `tests/unit/test_newprovider_llm.py`

### Adding a Cortex Graph
1. Create `cortex/graphs/mygraph/` with `graph.py`, `state.py`, `steps.py`
2. Define `GraphConfig(BaseModel)` with Pydantic validation
3. Create node factories: `make_*(model_key, ...)` closures
4. Register via `@register_graph("mygraph")` or dispatcher config
5. Add tests using mock gRPC streams

### Adding a Config Section
1. Create Pydantic `BaseSettings` in `core/config/sections/`
2. Wire into `RouterConfig` composition
3. Add env var aliases

### Adding a Tool
1. Create tool function in `modules/tools/`
2. Register via `@tool_registry.register`
3. Ensure `SecureTool` wrapping with proper permissions

## Agent Wrapper Contract
- Node functions MUST return `dict` (partial state update)
- Async steps MUST be `await`ed — returning coroutine crashes LangGraph

## Further Reading
- [Astro Docs: ContextRouter](../../docs/website/src/content/docs/router/)
- [Router Operations Skill](../../.agent/skills/router_ops/SKILL.md)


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
You MUST adhere to [Code Standards](../../.agent/skills/code_standards/SKILL.md): 400-line limit, Pydantic strictness, `mise` sync, Ruff compliance.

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
- **Token-Centric**: ALL authorization flows through `ContextToken`. No payload identity.
- **Declarative Policies**: Rules in YAML/config, not hardcoded logic.
- **Audit Everything**: Every shield check, policy decision, and compliance scan is recorded.
- **Shield DETECTS, Zero MASKS**: PII detection → Shield. PII masking → `contextunity.zero`.
- **Sub-millisecond Regex**: Any change to validators must preserve <1ms latency for regex fallback.
- **PII Rules from YAML**: `firewall/rules/pii.yaml` — no Python deploy needed for rule updates.
- **Project ID Format**: `[a-z0-9][a-z0-9_-]{0,62}` — no colons (admin token delimiter).

## gRPC Service RPCs

| RPC | Description |
|-----|-------------|
| `Scan` | Firewall check (injection/jailbreak/PII) |
| `EvaluatePolicy` | Authorization decision |
| `CheckCompliance` | Posture validation |
| `RecordAudit` | Security event logging |
| `MintToken` | Token creation |
| `VerifyToken` | Token validation |
| `RevokeToken` | Instant invalidation |
| `GetStats` | Service statistics |
| `SyncProjectPolicy` | Admin-authenticated policy management |
| `PutSecret` | Store project secret (API keys) |
| `GetSecret` | Retrieve project secret |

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
- [Astro Docs: ContextShield](../../docs/website/src/content/docs/shield/)
- [Shield Policy Skill](../../.agent/skills/shield_policy/SKILL.md)
- [Security Model Skill](../../.agent/skills/security_model/SKILL.md)


# ==========================================================================
# FILE: services/spatial/AGENTS.md
# ==========================================================================

# ContextSpatial — Agent Instructions

Outer-world interaction layer: voice/telephony, geospatial intelligence, vision recognition, and AR/VR capabilities. All features are **planned**.

**Status**: Scaffold — package structure created, implementation planned.

## Entry & Execution
- **Workspace**: `services/spatial/`
- **Tests**: `uv run --package contextunity-spatial pytest`
- **Lint**: `uv run ruff check .`

## Code Standards
You MUST adhere to [Code Standards](../../.agent/skills/code_standards/SKILL.md): 400-line limit, Pydantic strictness, `mise` sync, Ruff compliance.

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
- [Astro Docs: Spatial Roadmap](../../docs/website/src/content/docs/roadmap/spatial.md)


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
You MUST adhere to [Code Standards](../../.agent/skills/code_standards/SKILL.md): 400-line limit, Pydantic strictness, `mise` sync, Ruff compliance.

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
- [Astro Docs: ContextView](../../docs/website/src/content/docs/view.mdx)
- [View Operations Skill](../../.agent/skills/view_ops/SKILL.md)


# ==========================================================================
# FILE: services/worker/AGENTS.md
# ==========================================================================

# ContextWorker — Agent Instructions

Action layer: Temporal workflow execution, gRPC service, sub-agent sandbox, scheduled tasks, and module registry.

## Entry & Execution
- **Workspace**: `services/worker/`
- **Run gRPC**: `uv run python -m contextunity.worker`
- **Run Temporal**: `uv run python -m contextunity.worker --temporal`
- **Tests**: `uv run --package contextunity-worker pytest`
- **Lint**: `uv run ruff check .`

## Code Standards
You MUST adhere to [Code Standards](../../.agent/skills/code_standards/SKILL.md): 400-line limit, Pydantic strictness, `mise` sync, Ruff compliance.

## Architecture

```
src/contextunity/worker/
├── __main__.py              # Entrypoint
├── cli.py                   # CLI commands (Typer)
├── config.py                # WorkerConfig (Pydantic settings)
├── service.py               # gRPC WorkerService (StartWorkflow, GetTaskStatus, ExecuteCode)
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
    ├── orchestrator.py      # Job orchestration
    ├── retention.py         # Data retention policies
    └── scrum_master.py      # Automated task management
```

## Strict Boundaries
- **Infrastructure ONLY**: Worker provides Temporal execution, scheduling, agent lifecycle, gRPC service. NO business logic.
- **Business logic belongs in domain packages**: Commerce harvesting → `contextunity.commerce`, AI enrichment → `contextunity.router`.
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
| `WORKER_PORT` | `50053` | gRPC server port |
| `BRAIN_ENDPOINT` | `localhost:50051` | Brain gRPC endpoint |
| `LOG_LEVEL` | `INFO` | Log level |

## Dual-Mode Operation

| Mode | Command | Purpose |
|------|---------|---------|
| gRPC Service | `python -m contextunity.worker` | Receives workflow triggers from other services |
| Temporal Worker | `python -m contextunity.worker --temporal` | Executes registered workflows and activities |
| Specific Modules | `python -m contextunity.worker --temporal --modules harvest gardener` | Run only selected modules |

## Module Registry

```python
from contextunity.worker.core.registry import WorkerRegistry, ModuleConfig

registry = WorkerRegistry()
registry.register(ModuleConfig(
    name="harvest",
    queue="harvest-tasks",
    workflows=[HarvestWorkflow],
    activities=[download_feed, parse_products],
))
```

At startup with `--temporal`, the registry discovers modules from installed packages via `discover_plugins()`.


## Golden Paths

### Adding a Temporal Workflow
1. Create `workflows/myworkflow.py` with `@workflow.defn` class and `@activity.defn` functions
2. Use `@dataclass` for input/output (Temporal serialization)
3. Register in `service.py` `StartWorkflow` handler with `workflow_type` routing
4. Register in `WorkerRegistry` with module config
5. Add tests using `WorkflowEnvironment.start_time_skipping()`

### Adding a Background Agent
1. Create `agents/myagent.py` with `@register("myagent")` decorated `BaseAgent` subclass
2. Implement `run()` polling loop with `asyncio.sleep()` interval
3. Register import in `registry.py` `_load_agents()`
4. Test with `python -m contextunity.worker --agents myagent`

### Adding a Schedule
1. Add `ScheduleConfig` to `DEFAULT_SCHEDULES` in `schedules.py`
2. Create via CLI: `python -m contextunity.worker.schedules create --tenant-id myproject`
3. Manage: `python -m contextunity.worker.schedules list|pause|trigger|delete`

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
- [Astro Docs: ContextWorker](../../docs/website/src/content/docs/worker/)
- [Worker Operations Skill](../../.agent/skills/worker_ops/SKILL.md)


# ==========================================================================
# FILE: services/workshop/AGENTS.md
# ==========================================================================

# ContextWorkshop — Agent instructions

Developer Experience (DX) Platform: project scaffolding, Base UI, CI/CD pipelines, token minting. 

- **Entry**: `services/workshop/` (CLI ContextWorkshop, deployment generation)
- **Status**: Transitioning to Dynamic Push architecture scoping (DX + Scaffolding).
- **Docs**:
  - plans: `plans/unity/` (deployment and CI/CD plans live here)
- **Trackers**:
  - plans: `plans/readme.md`
  - doc sync: `plans/documentation_alignment_matrix.md`

## Rules specific to ContextWorkshop
- **CRITICAL**: Before writing code, you MUST read and follow `rules/contextworkshop-rules.md`.


## AI Agent Rules (`rules/`)
ContextUnity uses strict AI assistant rules. You **MUST** review and adhere to the following rule files before modifying this service:
- `rules/global-rules.md` (General ContextUnity architecture and boundaries)
- `rules/contextworkshop-rules.md` (Specific constraints for the **ContextWorkshop** domain)


# ==========================================================================
# FILE: services/zero/AGENTS.md
# ==========================================================================

# ContextZero — Agent Instructions

Privacy Proxy: PII anonymization, persona engine, LangGraph privacy pipeline, gRPC service, and ephemeral encryption.

**License**: Paid Commercial Enterprise Service 🔒

## Entry & Execution
- **Workspace**: `services/zero/`
- **Run**: `uv run contextzero serve` (gRPC on port 50053)
- **Tests**: `uv run --package contextunity-zero pytest`
- **Lint**: `uv run ruff check .`

## Code Standards
You MUST adhere to [Code Standards](../../.agent/skills/code_standards/SKILL.md): 400-line limit, Pydantic strictness, `mise` sync, Ruff compliance.

## Architecture

```
src/contextunity/zero/
├── __main__.py          # Entrypoint
├── cli.py               # CLI (Typer): `contextzero serve`
├── config.py            # ZeroConfig (pydantic-settings, CU_ZERO_ prefix)
├── anonymizer.py        # Anonymizer — mask/unmask pipeline
├── persona.py           # PersonaEngine, PersonaTemplate, Persona
├── middleware.py         # PrivacyMiddleware — Router integration contract
├── proxy.py             # ProxyService — session management, per-call rule merging
├── graph.py             # LangGraph privacy pipeline (8 nodes)
├── qa.py                # QA / BulkRunner batch testing
├── schemas.py           # Request/response schemas
├── brain_token.py       # Brain token utilities
│
├── masking/             # PII masking subsystem
│   ├── config.py        # MaskingConfig, EntityRule
│   ├── defaults.py      # DEFAULT_MASKING_CONFIG (built-in UA + int'l rules)
│   ├── masker.py        # PIIMasker (text + DataFrame masking)
│   ├── unmasker.py      # PIIUnmasker (token → real value restoration)
│   ├── store.py         # MappingStore (session-scoped token vault, SQLite)
│   ├── scanner.py       # PostMaskScanner (leak detection)
│   ├── encryption.py    # FernetBackend / PlaintextBackend
│   └── tokens.py        # TokenGenerator
│
└── service/             # gRPC service
    ├── server.py        # gRPC server setup
    ├── servicer.py      # ZeroServicer (RPC implementations)
    └── interceptors.py  # gRPC interceptors

masking/rules/
└── defaults.yaml        # YAML-driven PII detection rules (no Python deploy needed)
```

## Strict Boundaries
- **Ephemeral by Default**: Session keys in RAM only, destroyed with `DestroySession`. Never persisted.
- **Zero Trust**: NO PII touches external services. Shield DETECTS, Zero MASKS.
- **Consumer-Configurable**: Each project defines its own PII rules via `entity_rules` in Anonymize payload.
- **Pluggable Encryption**: `PlaintextBackend` for dev, `FernetBackend` (AES-256) for production.
- **Rule Updates via YAML**: `masking/rules/defaults.yaml` — add PII patterns without Python redeploy.
- **Fail Secure**: If anonymization fails, the request is blocked (not passed through).

## gRPC RPCs

| RPC | Description |
|-----|-------------|
| `Anonymize` | Mask PII in input (with optional per-call entity_rules) |
| `Deanonymize` | Restore original values from tokens |
| `ScanPII` | Scan text for PII entities (detection only) |
| `ProcessPrompt` | Full anonymize → LLM → deanonymize pipeline |
| `DestroySession` | Wipe session AES keys from RAM |
| `GetStats` | Privacy metrics |

## Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `CU_ZERO_ENABLED` | `false` | Enable privacy proxy globally |
| `CU_ZERO_ANONYMIZE_OUTBOUND` | `true` | Mask PII before LLM calls |
| `CU_ZERO_RESTORE_INBOUND` | `true` | Unmask PII in LLM responses |
| `CU_ZERO_PERSONA_ENABLED` | `false` | Enable persona injection |
| `CU_ZERO_DEFAULT_PERSONA` | `neutral` | Default persona template |
| `CU_ZERO_SESSION_KEY_TTL_SECONDS` | `3600` | Ephemeral AES-256 key TTL |
| `CU_ZERO_AUDIT_ENABLED` | `true` | Log anonymization events |

## Golden Paths

### Adding a PII Entity Rule
1. Add rule to `masking/rules/defaults.yaml` with `entity_type`, `prefix`, `pattern`
2. Rules auto-loaded into `DEFAULT_MASKING_CONFIG` at startup
3. Add tests in `tests/test_masking.py`
4. No Python code changes needed

### Adding a Persona Template
1. Define `PersonaTemplate` in `persona.py` with `name`, `display_name`, `system_prompt`, `traits`, `language`
2. Register in `PersonaEngine` builtin templates
3. Add tests in `tests/test_persona.py`

### Modifying the Privacy Graph
1. Edit `graph.py` — 8-node pipeline: session_init → anonymize → leak_check → persona_inject → forward_to_llm → deanonymize → audit → session_cleanup
2. Maintain the node ordering (leak_check must follow anonymize)
3. Add tests in `tests/test_graph.py`

### Adding a gRPC RPC
1. Add to `zero.proto` in `packages/core/protos/` — append only
2. Run `uv run python scripts/build_protos.py`
3. Implement handler in `service/servicer.py`
4. Add conformance test

## Further Reading
- [Astro Docs: ContextZero](../../docs/website/src/content/docs/zero.mdx)
- [Security Model Skill](../../.agent/skills/security_model/SKILL.md)
