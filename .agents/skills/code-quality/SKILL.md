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
- **Centralized Error Contracts (Single Inheritance)**: Never subclass a bare `Exception`. All service exceptions MUST inherit directly from a service-specific base (e.g., `ContextrouterError`), which inherits from `contextunity.core.exceptions.ContextUnityError`. Do not use diamond inheritance.
- **Error Codes & Messages**: Every sub-exception must declare a stable `code` with a service prefix (e.g., `ROUTER_PII_ERROR`). The default `message` must be safe for client exposure. Debug context belongs in `details` kwargs, which are logged server-side but NEVER sent in gRPC responses.
- **No bare `except Exception`**: Narrow to specific typed exceptions. The only acceptable `except Exception` is when re-wrapping into a typed `ContextUnityError` subclass with `from e`, or when explicitly marked with `# graceful-degrade: <reason>`.
- **Semantic correctness**: Exception types must match the failure mode. Do NOT wrap a connection error as a `TimeoutError`. Do NOT wrap a config error as a `SecurityError`.
- **SDK Client Typing**: All SDK client methods MUST return strongly typed `TypedDict` or Pydantic models (e.g., `GraphSearchResult`). They MUST NOT return `dict[str, Any]` to caller services.
- **Service Helpers Deduplication**: Do not copy-paste common RPC boilerplate. Use `core/sdk/service_helpers.py` (e.g., `parse_unit`, `make_response`, `@rpc_handler`) across all services.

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

### Context Hygiene
- **⚠️ MANDATORY**: Before starting any new task, phase, or milestone, you MUST execute the `contextunity-rescan-rule` skill to enforce the Source Authority Stack and prevent context drift.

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
