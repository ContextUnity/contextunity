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

- **CRITICAL PLANNING OVERRIDE**: If the user asks you to "create a plan", "plan a task", or implies a multi-step execution, you MUST explicitly read `.agent/skills/planning/SKILL.md` before taking any action. Never skip this.
- **CRITICAL LESSONS OVERRIDE**: You MUST ALWAYS read `.agent/lessons.md` manually at the start of any significant session. You will forget otherwise.
- **MEMPALACE HYGIENE**: If you move, rename, or delete documentation or code files, you MUST:
  1. Run `python3 .agent/skills/mempalace_files_changed/scripts/mempalace_sync.py` to auto-purge the dead paths.
  2. Use the `mcp_mempalace_mempalace_add_drawer` tool to re-file the newly created or moved content back into the palace.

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
