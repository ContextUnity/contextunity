

# ==========================================================================
# FILE: README.md
# ==========================================================================

# ContextUnity

> Modular AI ecosystem for building autonomous digital entities with memory, agency, and robust security isolation.

## Architecture

```
contextunity/
├── packages/               # Foundational libraries (uv workspace)
│   ├── core/               # Kernel — ContextUnit, tokens, gRPC protos, SDK clients
│   └── cli/                # ContextCLI — local stack orchestration
├── services/               # Core platform services
│   ├── router/             # Agent orchestration — LangGraph, tools, privacy
│   ├── brain/              # Knowledge — vectors, taxonomy, episodic memory
│   ├── worker/             # Durable workflows — Temporal + Huey
│   ├── shield/             # Enterprise security — firewall, tokens, secrets
│   ├── view/               # Observability dashboard (Django + Admin gRPC)
│   └── workshop/           # DX — MCP devtools, YAML compiler, scaffolding
├── extensions/             # Domain modules
│   ├── commerce/           # Django PIM, harvester, product matching
│   ├── rag/                # HTTP/Telegram chat gateway
│   └── spatial/            # Geospatial scaffold (planned)
├── types/django/           # Shared pyright baseline + Django/Oscar stubs
├── website/                # Public docs (Astro Starlight) — cu.core.dev
├── docs/                   # Canonical architecture & agent workflows
└── pyrightconfig.json      # Single strict basedpyright gate (0/0)
```

## Quick start

Built on **uv** workspaces (Python **3.13+**).

```bash
uv sync
./scripts/install-hooks.sh

# Quality gate (ruff + basedpyright + staged pytest):
uv run pre-commit run quality-gate --all-files

# Start Router (example):
uv run --package contextunity-router contextrouter serve
```

**Documentation:** [website/](website/) (local: `cd website && pnpm dev`) · [docs/architecture/type-boundaries.md](docs/architecture/type-boundaries.md) · [docs/development/release.md](docs/development/release.md)

## Security & key management

ContextUnity enforces zero-trust per-project token isolation and **manifest-driven capability stripping** (ABAC). Router attenuates token permissions per LangGraph node from the project manifest. In Shield mode, canonical prompts live in Shield and are fetched at execution time through project-qualified node tokens.

```bash
mise run mint-hmac      # Open-source HMAC dev secret
mise run mint-shield      # Enterprise Shield master key
mise run mint-redis       # Redis encryption key
```

## Service philosophy

**Business logic lives in project repositories.** Services provide infrastructure, protocols, and raw AI capabilities. Projects integrate via `contextunity.project.yaml` (graphs with `template: local`, namespaced `tool_binding`, federated toolkits).

## Execution & communication

All services communicate via **gRPC** using the **ContextUnit** envelope. Protobuf sources: `packages/core/protos/` — regenerate with `uv run python scripts/build_protos.py`.

## License

Proprietary — ContextUnity © 2024-2026 (Core/Router/Brain/Worker/Workshop: Apache 2.0 where marked in package `LICENSE.md`)


# ==========================================================================
# FILE: AGENTS.md
# ==========================================================================

# ContextUnity — Agent Instructions

## CRITICAL DIRECTIVE
**NEVER** `git commit`, `git push`, `git checkout <file>`, or `git restore` without explicit user approval.

## Orientation
- **Repo index**: `docs/repo_map.txt` (generated; verify in source). API signatures: `docs/reference/api/`.
- **Tier-specific rules**: read the `AGENTS.md` in the package or service you are editing (`packages/core/`, `services/*`, `extensions/*`).
- **Planner**: `../planner/` is the separate roadmap repo. Start from the roadmap and current reality docs, then phase `milestone.md`, then `plans/active/` when scoping work; use planner drift/term/index scripts before claiming a state change.
- **Skills**: use the matching skill from `.agents/skills/` when a task fits. Keep task notes in the current plan or in the conversation.
- **Docs Sync**: when code changes affect behavior, APIs, types, or workflow, update the relevant documentation in the same task instead of leaving stale docs behind.
- **Local / live test gates** (pre-push, `BRAIN_TEST_DSN`, compose Postgres): follow the **`tdd`** skill.

## Repo-Wide Invariants

1. **MemPalace Hygiene**: After file add/move/rename/delete → `python3 .agents/skills/mempalace-files-changed/scripts/mempalace_sync.py` + `mempalace_add_drawer` for new docs.
2. **MemPalace Diaries**: Always `agent_name="contextunity"` for diary read/write.
3. **Code Search**: Prefer `ast-grep` (`sg`) over regex for structural searches. Use `rg` for literal text only; use `ast-grep` when matching Python constructs, call sites, decorators, imports, classes, or control flow.
4. **Retrieval**: Query MemPalace first for architecture/design questions.
5. **Type & Contract Boundaries**: Before any typing, payload, JSON/gRPC seam, or `dict[str, object]` cleanup — read [docs/architecture/type-boundaries.md](docs/architecture/type-boundaries.md) and follow the **`contract-boundaries`** skill. Services import types from `contextunity.core.types` / `contextunity.core.sdk.types`; never redefine `JsonValue`, `ContextUnitPayload`, or parallel trees locally. For bare `object` narrowing use `contextunity.core.narrowing`; for L3 payload keys use `contextunity.core.sdk.payload` (§4.5). After typing/security refactors, run **runtime guards** in [type-boundaries.md §8.1](docs/architecture/type-boundaries.md) (`test_security`, `test_contract_boundaries`, `test_engine_imports`) — `basedpyright` alone misses metadata/tuple, `TYPE_CHECKING` `NameError`, and cross-module Pydantic `JsonValue` failures.
6. **Shield Prompt Contract**: In Shield mode, prompts are stored in Shield and read by Router through attenuated node tokens. Do not add per-prompt Shield scopes; use coarse `shield:secrets:write` for bootstrap writes and coarse `shield:secrets:read` plus Shield-side project/node/tenant checks for prompt reads.
7. **LLM Context Export**: Run `./scripts/collect-llm-context.sh` only near the end of the task, after code/docs changes are settled and before handoff or upload.

## Skill Routing Table

Before starting any significant task, choose at most **1 primary skill** and **0-2 supporting skills**:

| Trigger | Skill |
|---------|-------|
| Typing, JSON/gRPC payloads, boundary guards, `basedpyright` strict | **`contract-boundaries`** (primary) |
| New feature/platform behavior | `acdd-feature-development` |
| Bug/regression/performance | `diagnose` |
| Code implementation loop; pre-push / pytest gates; live Postgres (`BRAIN_TEST_DSN`, compose) | `tdd` |
| Run lint/pyright/conformance after boundary work | `type-validation` (supporting) |
| Security/auth/tokens/Shield | `security-implementation` |
| Permission denied / Shield mismatch | `security-debug-permission` |
| `.proto` changes | `proto-change` |
| Core SDK/config/errors | `core-contract-change` |
| Architecture/refactor/seams | `architecture-review` |
| File add/move/delete | `mempalace-files-changed` |
| Repo map regeneration | `repo-map` |
| API reference/docstring index regeneration | `griffe-api-docs` |

## Workflow Routing (Slash Commands)

| Command | Workflow |
|---------|----------|
| `/contract-boundaries` | [Type & Contract Boundaries](.agents/workflows/contract-boundaries.md) |
| `/documentation-standard` | [Documentation Standards](.agents/workflows/documentation-standard.md) |
| `/llm-context` | [LLM Context Collection](.agents/workflows/llm-context.md) |
| `/plan-to-issues` | [Promote plan → Linear issues](.agents/workflows/plan-to-issues.md) |
| `/contextunity-rescan-rule` | [Source Authority & Kickoff](.agents/workflows/contextunity-rescan-rule.md) |
| `/verification-before-completion` | [Agent Verification](.agents/workflows/verification-before-completion.md) |
| `/grill-with-docs` | [Grill Plan With Docs](.agents/workflows/grill-with-docs.md) |
| `/improve-codebase-architecture` | [Improve Architecture](.agents/workflows/improve-codebase-architecture.md) |
| `/prototype` | [Prototype & Sandbox](.agents/workflows/prototype.md) |


# ==========================================================================
# FILE: .agents/skills/acdd-feature-development/SKILL.md
# ==========================================================================

---
name: acdd-feature-development
description: "Use this skill to execute the 5-step Agentic Contract-Driven Development loop: Golden Scenario, Contract, Interface, Implementation, and TDD."
---

# ACDD Feature Development Skill (Procedural Workflow)

Use this skill whenever you start building a new feature or altering a logical flow in ContextUnity.

## Steps

1. **Locate & Orient**:
   - Locate the target directories and entrypoints using the workspace repository map at `docs/repo_map.txt`.

2. **Step 1: Golden Scenario**:
   - Write down or formulate an end-to-end success path (e.g., a CLI output or an integration test case).
   - Document the expected inputs and outputs.

3. **Step 2: Contract Definition**:
   - Define type signatures, constraints, and exceptions following [code-quality.md](file:///home/oleksii/ContextUnity/contextunity/docs/architecture/code-quality.md).
   - Ensure exceptions map to the guidelines in [core-contracts.md](file:///home/oleksii/ContextUnity/contextunity/docs/architecture/core-contracts.md).

4. **Step 3: Interface Design**:
   - Draft the calling interface: gRPC method, CLI subcommand, or API routes.
   - Keep interface signatures logic-agnostic.

5. **Step 4: TDD Implementation**:
   - Implement the feature using the `tdd` skill.
   - Run the validation and conformance test suite:
     ```bash
     uv run ruff check .
     uv run pytest tests/test_architecture_conformance.py
     ```

6. **Step 5: Document and Sync**:
   - Ensure all public functions, classes, and methods have Google-style docstrings conforming to the [docstring-standardization](file:///home/oleksii/ContextUnity/contextunity/.agents/skills/docstring-standardization/SKILL.md) skill.
   - Update `step` and `changes` in `.agents/agent-run.md`.
   - Regenerate the repository map:
     ```bash
     python .agents/skills/griffe-api-docs/scripts/generate_api_docs.py
     ```


# ==========================================================================
# FILE: .agents/skills/architecture-review/SKILL.md
# ==========================================================================

---
name: architecture-review
description: "Use this skill to analyze modularity, directory boundaries, imports, and verify codebase structure using structural search and conformance suites."
---

# Architecture Review Skill (Procedural Workflow)

Use this skill when refactoring codebase structures, checking file scale, adding packages, or introducing dependencies. Refer to [code-quality.md](file:///home/oleksii/ContextUnity/contextunity/docs/architecture/code-quality.md), [platform-boundary.md](file:///home/oleksii/ContextUnity/contextunity/docs/architecture/platform-boundary.md), and [type-boundaries.md](file:///home/oleksii/ContextUnity/contextunity/docs/architecture/type-boundaries.md).

If the refactor touches types, payloads, or JSON seams, use **`contract-boundaries`** as the primary skill first.

## Steps

1. **Verify Line Limits**:
   - Check the length of all modified or added files.
   - If any file exceeds 400 lines, decompose it into smaller files or a package.

2. **Run Structural Code Verification**:
   - Use `ast-grep` (`sg`) to locate any imports violating project boundaries:
     ```bash
     sg --pattern "import ...extensions..."
     sg --pattern "from ...extensions... import ..."
     ```
   - Check if registry decorators or configs follow the established structure.

3. **Validate Codebase Architecture**:
   - Run the conformance tests to ensure all boundaries remain intact:
     ```bash
     uv run pytest tests/test_architecture_conformance.py
     ```

4. **Post-Refactor Sync**:
   - If files were moved or deleted, invoke the `mempalace-files-changed` and `handoff` skills.
   - Run the [docstring-standardization](file:///home/oleksii/ContextUnity/contextunity/.agents/skills/docstring-standardization/SKILL.md) skill to ensure docstrings in refactored interfaces are updated and standardized.


# ==========================================================================
# FILE: .agents/skills/caveman-commit/SKILL.md
# ==========================================================================

---
name: caveman-commit
description: "Use this skill when the user wants to generate, write, or draft a git commit message, or asks to run /commit, even if they just staged changes or finished a feature implementation."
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
description: "Use this skill when the user requests compressed communication, wants to save tokens, asks to speak like a caveman, says 'be brief' or 'less tokens', or invokes /caveman, even if the prompt only asks for high token efficiency."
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
# FILE: .agents/skills/contract-boundaries/SKILL.md
# ==========================================================================

---
name: contract-boundaries
description: "MANDATORY for Python typing, JSON/gRPC payload seams, config/manifest boundaries, SDK client contracts, and strict basedpyright work in packages/core or service code importing contextunity.core.types. Use before and during any change to types.py, parsing.py, ContextUnit payloads, manifest bundles, or dict[str, object] cleanup."
---

# Contract Boundaries Skill

**Read first:** [docs/architecture/type-boundaries.md](../../../docs/architecture/type-boundaries.md)

This skill encodes the canonical L0–L4 boundary model and the lessons from the
`packages/core` strict-typing sweep. Follow it for **all** typing, payload, and
contract-boundary tasks — not only in core.

## When to Use (Mandatory Triggers)

Use as **primary skill** when ANY of these apply:

- Editing `packages/core/src/contextunity/core/types.py`, `parsing.py`, `sdk/types.py`
- Adding/changing `TypeGuard`, `TypeAlias`, TypedDict, or Pydantic bundle models
- Touching `ContextUnit`, `_call_unary`, SDK clients, bootstrap payloads
- Replacing `dict[str, object]`, `Any`, `# type: ignore`, or `cast`
- Loading YAML/TOML/JSON config or manifest dicts
- A user asks for basedpyright / strict typing / honest validation / DRY types

**Supporting skills:** `type-validation` (run toolchain), `core-contract-change` (core edits),
`architecture-review` (import boundaries), `tdd` (behavior tests).

## Procedure

### 1. Classify the Boundary Layer

| If data is… | Layer | Type to use |
|-------------|-------|-------------|
| Raw bytes/text about to parse | L0 | `str` / `bytes` → `parsing.py` |
| Just decoded from JSON/YAML/TOML | L1 | `WireValue` |
| Must be JSON-serializable tree | L2 | `JsonValue` / `JsonDict` + `is_json_*` |
| Open gRPC ContextUnit map | L3 | `ContextUnitPayload` |
| Domain rules / invariants | L4 | Pydantic model or TypedDict |

Never skip layers. Never use a lower layer name for a higher contract.

### 2. Apply Canonical Imports

```python
# Core canonical
from contextunity.core.types import ContextUnitPayload, JsonDict, JsonValue, is_json_dict
from contextunity.core.parsing import json_loads, yaml_load

# SDK re-exports (do not redefine)
from contextunity.core.sdk.types import ToolPayload, StructDataValue
```

Services/extensions: **import only** — never fork `JsonValue` or `ContextUnitPayload`.

### 3. Honest Validation Rules

- **`JsonValue`** in `types.py` **must** stay a PEP 695 `type JsonValue = ...` alias
  (`TypeAliasType`), not a plain `TypeAlias` with quoted `"JsonValue"` forward refs —
  otherwise Pydantic models in other modules (`dict[str, StructDataValue]`) raise
  `PydanticUserError: not fully defined` at runtime while pyright stays green.
- **`TYPE_CHECKING` imports** used in function/class annotations: the module **must**
  have `from __future__ import annotations`, or import the symbol at runtime — else
  `NameError` at import (e.g. worker `RedisHuey`).
- **gRPC `invocation_metadata`**: normalize with any **iterable of `(key, value)` pairs**
  (`tuple`, `grpc.aio.Metadata`, `list`) — never `is_object_list()` alone; tests must
  parametrize all three shapes (see `test_security.py` → `_METADATA_KINDS`).
- `is_json_dict` **must** include recursive `is_json_value` — never shallow `isinstance(dict)`.
- Config load → `ConfigMapping` (= `JsonDict`) only after `is_json_dict`.
- Pydantic bundle fields → `dict[str, WireValue]`, **not** `JsonValue` (RecursionError).
- SDK payloads → annotate `ContextUnitPayload` at **call sites**, not only in `_base.py`.
- Nested JSON metadata/tags → `JsonDict`.
- Router stream wire → `StreamPayload` (= `ContextUnitPayload`); guards check `event_type` only.
- JSON pipeline transformers → subclass `JsonConfigurableTransformer` with `JsonDict` params; domain objects in configure → service `BaseTransformer` override only.
- SDK clients → use `sdk.payload` getters; no `.payload.get(` at call sites.
- Shield-backed prompt contract crosses manifest/SDK/Router/Shield boundaries: manifest carries `prompt_ref` + `prompt_version`, SDK publishes canonical prompt text to Shield, Router fetches by attenuated node token, and Shield enforces project/node/tenant. Do not replace this with ad-hoc prompt text in registration bundles or new per-prompt scopes.
- **Protocol vs `Callable`:** domain factories (graph registry, platform tools, node executors) → `Protocol` with named methods (`RunnableGraphFactory.build()`, `NodeFunc`); bare `Callable` only for decorator hooks, stdlib callbacks, or zero-arg thunks with no product contract. Never `Callable[[], object]` for graphs — see [type-boundaries.md § Protocol vs Callable](../../../docs/architecture/type-boundaries.md).

### 3.1 Narrowing helper routing (§4.5)

Pick **one** path per read site — do not mix semantics:

| Data | Module | When |
|------|--------|------|
| Hard L2 boundary (bad input = error) | `contextunity.core.types` — `is_json_dict`, `is_json_value` | config/manifest load, sanitize before store |
| Key in `ContextUnit.payload` (L3) | `contextunity.core.sdk.payload` — `get_str`, `get_json_dict`, … | SDK clients, gRPC handler field access |
| Bare `object` (best-effort, safe default) | `contextunity.core.narrowing` — `as_str`, `as_json_dict`, `object_attr`, … | graph state, ORM/SQLite cells, third-party getattr, ingestion |

```python
# L3 keyed wire
from contextunity.core.sdk.payload import get_str, get_json_dict_list

# Bare object at service boundary
from contextunity.core.narrowing import as_str, as_json_dict, object_attr
```

Rules:

- Import **`contextunity.core.narrowing` directly** — no service-local `narrow.py` re-exports.
- Do **not** use `as_*` where the contract must **fail** on bad shape; use `is_json_*` + raise.
- Do **not** use `get_*` on non-payload loose dicts when there is no L3 wire contract.
- Domain-only one-offs (single consumer, e.g. DuckDB row shape) → private helper in that module, built on `as_json_dict_list`.
- Prefer core `as_*` over repeated inline `isinstance` / `cast` blocks.

Tests: `packages/core/tests/test_narrowing.py`.

### 4. Forbidden (Do Not Retry)

See §8 in [type-boundaries.md](../../../docs/architecture/type-boundaries.md) (including **Coerce vs validate vs typed store** and service-boundary rules: no `cast`/`Any`/`# type: ignore`; `Mapping`/`Callable` only when required; router `RegisteredProjectConfig` pattern):

- No vendored typeshed stubs, no `Any`, no `cast`, no rule downgrades
- No `TypeAdapter(JsonValue)` at L1
- No duplicate type trees (`StructData` redefined locally)
- No direct `json.loads`/`dumps` outside `parsing.py` in core

### 5. Implement & Propagate

When changing a boundary type:

1. Update canonical definition (`types.py` or `sdk/types.py`)
2. Update all call sites in the same PR (clients, bootstrap, discovery, factory)
3. Update tests expecting old error messages or shapes
4. Update `services/*/tests` if they construct bundles as raw dicts

### 6. Verify (Required Before Handoff)

```bash
uv run basedpyright packages/core/src --warnings
uv run ruff check packages/core/src packages/core/tests
uv run pytest packages/core/tests -q --tb=short
uv run pytest tests/test_architecture_conformance.py -q
```

**Runtime regression guards** (mandatory after typing/security/interceptor/engine changes;
see [type-boundaries.md §8.1](../../../docs/architecture/type-boundaries.md)):

```bash
uv run pytest packages/core/tests/test_contract_boundaries.py packages/core/tests/test_security.py -q
uv run --package contextunity-worker pytest services/worker/tests/test_engine_imports.py -q
```

If scope includes other packages/services, extend pyright/pytest to affected paths.
When touching router Pydantic models with `StructDataValue` fields, also run:

```bash
uv run --package contextunity-router pytest packages/core/tests/test_contract_boundaries.py::test_router_model_request_accepts_recursive_metadata -q
```

### 7. Post-Change Sync

- Public API/docstring changes → `griffe-api-docs` skill
- New/moved docs → `mempalace-files-changed` skill
- End session → `handoff` skill

## Session Tracking

In `.agents/agent-run.md`:

```yaml
skills: [contract-boundaries, type-validation]
constraints:
  - "L2 guards on all JSON boundaries"
  - "ContextUnitPayload at SDK call sites"
  - "narrowing: is_json_* vs sdk.payload.get_* vs core.narrowing as_* (§4.5)"
  - "no Any/cast/type: ignore"
validation_commands:
  - "uv run basedpyright packages/core/src --warnings"
  - "uv run ruff check packages/core/src packages/core/tests"
  - "uv run pytest packages/core/tests"
  - "uv run pytest packages/core/tests/test_contract_boundaries.py packages/core/tests/test_security.py -q"
  - "uv run --package contextunity-worker pytest services/worker/tests/test_engine_imports.py -q"
```

## Decision Log Template

When you discover a new pitfall, append to the **Lessons Log** table in
`docs/architecture/type-boundaries.md` §8 (one row: approach → why failed).


# ==========================================================================
# FILE: .agents/skills/core-contract-change/SKILL.md
# ==========================================================================

---
name: core-contract-change
description: "Use this skill to modify files in packages/core, update configuration schemas, register exceptions, and run core test suites."
---

# Core Contract Change Skill (Procedural Workflow)

Use this skill when editing files in `packages/core` or modifying global config/exception registries. Refer to the invariants defined in [core-contracts.md](file:///home/oleksii/ContextUnity/contextunity/docs/architecture/core-contracts.md) and [type-boundaries.md](file:///home/oleksii/ContextUnity/contextunity/docs/architecture/type-boundaries.md).

## Steps

0. **Contract Boundaries (Mandatory)**:
   - Read and follow `.agents/skills/contract-boundaries/SKILL.md` for any type, payload, parsing, or SDK client change.

1. **Locate & Edit Contracts**:
   - Locate the target models, configuration definitions, or exception classes within `packages/core/src/contextunity/core/` (e.g. `exceptions.py`, `config.py`, `tokens.py`).
   - Implement your changes, ensuring custom exceptions inherit from `ContextUnityError` and configurations are central.

2. **Run Core Tests**:
   - Run the dedicated core package unit tests:
     ```bash
     uv run pytest packages/core/tests/
     ```
   - If `types.py`, `security/interceptors.py`, or recursive aliases changed, also run
     [type-boundaries.md §8.1](../../../docs/architecture/type-boundaries.md) runtime guards:
     ```bash
     uv run pytest packages/core/tests/test_contract_boundaries.py packages/core/tests/test_security.py -q
     ```

3. **Verify gRPC Protos**:
   - If the changes impact protobuf definitions or `ContextUnit` serialization, run the compilation skill (`proto-change`).

4. **Verify Conformance**:
   - Ensure the monorepo constraints are fully preserved:
     ```bash
     uv run pytest tests/test_architecture_conformance.py
     ```

5. **Refresh Generated API Reference**:
   - If core public contracts, signatures, exceptions, or docstrings changed, run:
     ```bash
     python .agents/skills/griffe-api-docs/scripts/generate_api_docs.py
     ```


# ==========================================================================
# FILE: .agents/skills/diagnose/SKILL.md
# ==========================================================================

---
name: diagnose
description: "Use this skill when resolving a bug, analyzing a traceback, or fixing a test failure to systematically reproduce, isolate, and fix issues without guessing."
---

# Diagnose Skill

Use this skill immediately when a bug, traceback, test failure, or regression is encountered.

## Preconditions
- Stop writing implementation code.
- Clear any assumptions or guesses.

## Execution Checklist

### 1. Evidence Gathering
- [ ] Read the full traceback. Identify the originating service/module.
- [ ] Read the repository map `docs/repo_map.txt` (if present) to trace class hierarchies, dependencies, and entrypoints.
- [ ] Inspect boundaries (gRPC payloads, `ContextToken` scopes, request metadata).
- [ ] If error follows a **typing refactor**, check [type-boundaries.md §8.1](../../../docs/architecture/type-boundaries.md) symptom table:
  - `no token` / `caller=anonymous` → gRPC metadata container shape (`tuple` vs `list`)
  - `NameError` for `RedisHuey` etc. → missing `from __future__ import annotations`
  - `PydanticUserError` / `define JsonValue` → `JsonValue` must be PEP 695 `type` alias in `core/types.py`
- [ ] Locate the exact file and line number where the exception is raised.
- [ ] Use `ast-grep` (`sg -p "..."`) to find all callers or references to the failing class, method, or decorator to verify global impact.

### 2. Hypothesis & Reproduction
- [ ] Form a single, concrete hypothesis explaining the root cause.
- [ ] Create a minimal reproduction (a targeted unit test or isolated CLI execution).
- [ ] Run the reproduction and confirm it fails in the expected manner.

### 3. Implement Fix & Verify
- [ ] Implement the minimal code change to resolve the root cause.
- [ ] Run the reproduction test to verify it passes.
- [ ] Run `uv run ruff check .` and `uv run pytest` to ensure no regressions.

### 4. Loop Protection
- [ ] Count failed attempts to fix this specific issue.
- [ ] **If >= 3 attempts fail**: Stop immediately. Escalate to the human partner with:
  1. The error details and traceback.
  2. The 3 attempted fixes and why they failed.
  3. Your current architectural hypothesis.

## Done Criteria
- Root cause is fixed and verified by a passing test.
- No regressions introduced (verified by full test suite).
- All changes tracked in `.agents/agent-run.md` (`changes` field).


# ==========================================================================
# FILE: .agents/skills/docstring-standardization/SKILL.md
# ==========================================================================

---
name: docstring-standardization
description: "Use this skill to inspect, format, and improve Python docstrings to conform to the project's Google-style documentation standard."
---

# Docstring Standardization Skill

Use this skill when writing new code or refactoring existing code to ensure all Python docstrings adhere to the ContextUnity Google-style format.

## 1. General Guidelines
- Always write docstrings for public classes, methods, functions, and modules.
- Use triple double-quotes (`"""`).
- Keep a single-line summary short and concise, followed by an empty line and a detailed description if necessary.

## 2. Docstring Sections
Use the following standard sections in order:

### Args
Document all function/method parameters. Format:
```text
Args:
    parameter_name (parameter_type): Detailed description of the parameter's role.
        Indented additional context if needed.
```

### Returns
Document the return value. Omit for `__init__` or methods returning `None` unless clarity is needed. Format:
```text
Returns:
    return_type: Description of what is returned.
```

### Raises
Document all explicitly raised exceptions (including custom ContextUnity exceptions) and the conditions under which they occur. Format:
```text
Raises:
    ExceptionClass: Description of when this exception is raised.
```

### Examples / Usage
Provide usage examples for complex APIs, using double colons to start code blocks. Format:
```text
Example::

    from contextunity.core.tokens import get_brain_service_token
    token = get_brain_service_token("router")
```

## 3. Checklist for Docstring Quality
1. **Accurate Types**: Double-check parameters and return types in docstrings against the actual Python type annotations (e.g. `dict[str, Any]`, `str | None`).
2. **Document Exceptions**: Read the body of the function/method and identify all `raise` statements. Ensure each of them is documented in the `Raises:` section.
3. **No Redundancy**: Avoid generic docstrings like "Init method" or "Setter function". Describe the actual side effects, constraints, or invariants.
4. **Regenerate API Docs**: After public docstring or signature changes, run:
   ```bash
   python .agents/skills/griffe-api-docs/scripts/generate_api_docs.py
   ```


# ==========================================================================
# FILE: .agents/skills/griffe-api-docs/SKILL.md
# ==========================================================================

---
name: griffe-api-docs
description: "Regenerate canonical ContextUnity API reference and compact agent repo map from Python AST/docstrings with Griffe."
---

# Griffe API Docs Skill

Use this skill when `contextunity/docs/reference/api/*`, `planner/.config/index/api.json`, or `contextunity/docs/repo_map.txt` is stale after code/docstring changes.

## Purpose

Generate deterministic code-reference artifacts from source, not from an LLM prompt.

Outputs:

- `contextunity/docs/reference/api/index.md`
- `contextunity/docs/reference/api/{packages-core,packages-cli,services-brain,services-router,services-shield,services-forge,services-worker}.md`
- `planner/.config/index/api.json`
- `contextunity/docs/repo_map.txt`

## Source Scope

Default scope is the current canonical core/platform Python surface:

- `contextunity/packages/core/src` -> `contextunity.core`
- `contextunity/packages/cli/src` -> `contextunity.cli`
- `contextunity/services/brain/src` -> `contextunity.brain`
- `contextunity/services/router/src` -> `contextunity.router`
- `contextunity/services/shield/src` -> `contextunity.shield`
- `contextunity/services/forge/src` -> `contextunity.forge`
- `contextunity/services/worker/src` -> `contextunity.worker`

Commerce/RAG are extension surfaces and should get a separate extension-map pass if needed.

## Setup

Install Griffe CLI if unavailable:

```bash
uv tool install griffe
```

## Regenerate

Run from `/home/oleksii/ContextUnity`:

```bash
python contextunity/.agents/skills/griffe-api-docs/scripts/generate_api_docs.py
```

Optional:

```bash
python contextunity/.agents/skills/griffe-api-docs/scripts/generate_api_docs.py --contextunity-root contextunity --planner-root planner
```

From `/home/oleksii/ContextUnity/contextunity`:

```bash
python .agents/skills/griffe-api-docs/scripts/generate_api_docs.py
```

## Quality Rules

- Do not use ad-hoc LLM repo-map output as canonical documentation.
- `repo_map.txt` must stay short enough for agent orientation.
- Exclude generated protobuf files, migrations, caches, static vendor assets, and minified bundles.
- Treat the generated map as an index. Architectural claims still need source-file verification.
- If the source tree changes shape, update the component list in `generate_api_docs.py`.


# ==========================================================================
# FILE: .agents/skills/handoff/SKILL.md
# ==========================================================================

---
name: handoff
description: "Use this skill when finishing a coding task, preparing to end the turn, or handing off work to a new agent session, to sync logs, checklists, and MemPalace memory."
---

# Handoff Skill

Use this skill at the end of every significant task or session before concluding.

## 1. Write Handoff Summary
Update `.agents/agent-run.md`:
- Set `handoff` field with a concise summary of what was done, decisions made, and next actions.
- Keep the summary factual and useful for the next agent session.

## 2. Sync Files & Repository Map
If files were added, moved, or deleted during the task, invoke the `mempalace-files-changed` skill.

## 3. Log Diary
Call `mempalace_diary_write` with `agent_name="contextunity"`, topic `handoff`, and an AAAK-format summary.

## 4. Reset Session State
Reset `.agents/agent-run.md` to idle:
```yaml
---
status: idle
task: ""
skills: []
step: ""
changes: []
handoff: ""
---
```


# ==========================================================================
# FILE: .agents/skills/mempalace-files-changed/SKILL.md
# ==========================================================================

---
name: mempalace-files-changed
description: "Use this skill immediately after adding, renaming, moving, or deleting files in the repository to synchronize the MemPalace vector database indices and prevent stale context and AI hallucination."
---

# MemPalace Files Changed (Hygiene Protocol)

**EVERY TIME** you perform file restructuring (rename, move, delete), follow these exact steps before concluding your task.

## 1. Purge Obsolete Ghosts
Execute the automated sync script which scans MemPalace ChromaDB and purges records whose `source_file` no longer exists on the local filesystem.

```bash
python3 .agents/skills/mempalace-files-changed/scripts/mempalace_sync.py
```

## 2. File New or Moved Content
The sync script strictly **deletes** obsolete files. It does not index new content.

If you **moved** or **created** a new file, use the MemPalace MCP tool `mempalace_add_drawer` to insert the raw verbatim text so other agents can discover it.

## 3. Update Repository Map
Regenerate the Griffe-backed API reference and compact repository map to reflect structural changes:
```bash
python .agents/skills/griffe-api-docs/scripts/generate_api_docs.py
```


# ==========================================================================
# FILE: .agents/skills/proto-change/SKILL.md
# ==========================================================================

---
name: proto-change
description: "Use this skill to compile and verify gRPC protobuf stub definitions in packages/core/protos/."
---

# Proto Change Skill (Procedural Workflow)

Use this skill immediately after modifying `.proto` files in the monorepo. Refer to the invariants in [contextunit-protocol.md](file:///home/oleksii/ContextUnity/contextunity/docs/architecture/contextunit-protocol.md).

## Steps

1. **Locate & Modify Protos**:
   - Locate the target `.proto` file in `packages/core/protos/`.
   - Implement your changes, keeping in mind tag compatibility.

2. **Compile Protobufs**:
   - Regenerate the Python stubs by running:
     ```bash
     uv run python scripts/build_protos.py
     ```

3. **Verify Imports**:
   - Check that `*_pb2.py` and `*_pb2_grpc.py` stubs under `packages/core/src/contextunity/core/` have updated.
   - Confirm that the build script successfully rewrote the relative imports.

4. **Verify Behavior**:
   - Run the core test suite to verify gRPC serialization logic works:
     ```bash
     uv run pytest packages/core/tests/
     ```


# ==========================================================================
# FILE: .agents/skills/repo-map/SKILL.md
# ==========================================================================

---
name: repo-map
description: "Regenerate ContextUnity docs/repo_map.txt and docs/reference/api from source after structural, public API, or docstring changes."
---

# Repo Map

Use this skill when `docs/repo_map.txt` is stale, missing, too noisy, or when public modules, package layout, docstrings, tests, or service entrypoints changed.

## Purpose

`docs/repo_map.txt` is a compact navigation index for agents. It is not a proof source. Use it to choose likely files, then verify claims in source.

Generated companion artifacts:

- `docs/reference/api/index.md`
- `docs/reference/api/{packages-core,packages-cli,services-brain,services-router,services-shield,services-forge,services-worker}.md`
- `../planner/.context-planner/index/api.json`

## Regenerate

Run from `/home/oleksii/ContextUnity/contextunity`:

```bash
python .agents/skills/griffe-api-docs/scripts/generate_api_docs.py
```

Run from `/home/oleksii/ContextUnity`:

```bash
python contextunity/.agents/skills/griffe-api-docs/scripts/generate_api_docs.py
```

## Rules

- Keep `docs/repo_map.txt` short and component-oriented.
- Do not use ad-hoc LLM-generated repo maps as canonical artifacts.
- Keep generated API reference in `docs/reference/api`, because it documents this repository.
- Keep `../planner/.context-planner/index/api.json` as machine-readable agent index state.
- Exclude generated protobuf stubs, migrations, egg-info, caches, static/vendor assets, and minified bundles.
- After regeneration, sanity-check `docs/repo_map.txt` and `docs/reference/api/index.md`.


# ==========================================================================
# FILE: .agents/skills/security-implementation/SKILL.md
# ==========================================================================

---
name: security-implementation
description: "Use this skill to implement, modify, and verify gRPC service authorization interceptors, token scope checks, and Shield policies."
---

# Security Verification Skill (Procedural Workflow)

Use this skill when implementing or modifying service authorization logic, handling credentials/tokens, or writing integrations with Shield. Follow the invariants defined in [security-model.md](file:///home/oleksii/ContextUnity/contextunity/docs/architecture/security-model.md).

## Steps

1. **Verify Token & Capability Handling**:
   - Trace the gRPC interceptors or handlers to verify that incoming requests are bound to a verified `ContextToken`.
   - Ensure the required capability scope checks are performed at the service boundary.
   - Confirm that no raw/inline HMAC or signature parsing is implemented; rely on `contextunity.core.token_utils`.
   - **`invocation_metadata` normalization** (`ServicePermissionInterceptor` / `_metadata_as_dict`):
     must accept **any iterable of `(key, value)` pairs** — real gRPC uses `tuple` or
     `grpc.aio.Metadata`, not only `list`. Never gate on `is_object_list()` alone.
   - After interceptor changes, run:
     ```bash
     uv run pytest packages/core/tests/test_security.py -q
     ```
     New tests must parametrize metadata as `list`, `tuple`, and `grpc.aio.Metadata`
     (see `_METADATA_KINDS` in that file).

2. **Sanitize Logging**:
   - Scan all newly added or modified log statements.
   - Verify that any token strings, API keys, or credentials are wrapped in `safe_log_value` or completely redacted to avoid credential leakage.

3. **Verify Shield Compliance**:
   - Run the Shield test suite to confirm that permission enforcement functions correctly:
     ```bash
     uv run pytest services/shield/tests/
     ```
   - Preserve Shield secret namespace contracts:
     - API-key reads require `shield:secrets:read:{tenant}/api_keys/{suffix}`.
     - Prompt reads require coarse `shield:secrets:read`, tenant scope, verified project ownership, and `agent_id=node:{project}:{node}`.
     - Bootstrap writes use coarse `shield:secrets:write`; do not add per-prompt read/write scopes.

4. **Verify Overall Conformance**:
   - Confirm changes did not break core security boundaries by running:
     ```bash
     uv run pytest tests/test_architecture_conformance.py
     ```


# ==========================================================================
# FILE: .agents/skills/tdd/SKILL.md
# ==========================================================================

---
name: tdd
description: "Use this skill to execute the Red-Green-Refactor loop and run targeted or full test suites, including pre-push gates and live Postgres (BRAIN_TEST_DSN) via Docker Compose."
---

# TDD & Test Refactoring Skill (Procedural Workflow)

Use this skill whenever you write or modify tests or application logic, or when running local/live test gates. Ensure test design conforms to the guidelines in [testing-standards.md](file:///home/oleksii/ContextUnity/contextunity/docs/architecture/testing-standards.md).

## Steps

1. **Red Phase (Write Failing Test)**:
   - Identify the target behavior.
   - Write a unit test exercising this behavior.
   - Run the test to confirm it fails:
     ```bash
     uv run pytest <path_to_test_file>
     ```

2. **Green Phase (Make Test Pass)**:
   - Implement the minimal amount of code needed to make the test pass.
   - Run the test to verify it passes.

3. **Refactor Phase (Clean Up)**:
   - Refactor the implementation and the test code for clarity, modularity, and line limits.
   - Standardize docstrings of all new or modified functions and classes using the [docstring-standardization](file:///home/oleksii/ContextUnity/contextunity/.agents/skills/docstring-standardization/SKILL.md) skill.
   - Confirm all tests remain green.

4. **Verify Behavior Suite**:
   - Run tests starting from the fastest, most targeted scope to the full suite:
     ```bash
     # 1. Run only recently changed files:
     uv run pytest --picked

     # 2. Run the specific service tests:
     uv run pytest <service_dir>/tests/

     # 3. Verify architecture conformance:
     uv run pytest tests/test_architecture_conformance.py
     ```

## Local gates (no live infra)

Default unit/in-process gate from monorepo root (`contextunity/`):

```bash
./scripts/hooks/pre-push
# equivalent:
uv run --all-packages pytest tests/ packages/*/tests/ services/*/tests/ -q --tb=line --strict-markers
```

Commerce Django contract guards are a separate step in `pre-push` (`extensions/commerce`).

~39 tests **skip** unless `BRAIN_TEST_DSN` is set (or `POSTGRES_DSN` for admin parity). They cover live Postgres parity, RLS, docs ingest, synapse benchmarks, forge admin search — not unit coverage.

## Live Postgres (`BRAIN_TEST_DSN`) via Docker Compose

1. Start infra from monorepo root:

```bash
docker compose up -d postgres redis   # cu-postgres, cu-redis
```

2. Preferred DSN (compose network hostname):

```text
postgresql://contextunity:contextunity_dev@cu-postgres:5432/contextunity
```

Defaults match `docker-compose.yml` (`POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB`).

3. **Host `127.0.0.1:5432` often hangs** with Tailscale (bridge/LAN filtering). See troubleshooting in `docker-compose.yml` (`tailscale set --exit-node-allow-lan-access=true`, then recreate containers). When host→published-port is broken, run pytest **on network `contextunity_default`** mounting the host venv:

```bash
REPO="$(pwd)"   # contextunity monorepo root
docker run --rm --network contextunity_default \
  -v "$REPO:$REPO" \
  -v "$HOME/.local/share/uv:$HOME/.local/share/uv" \
  -e BRAIN_TEST_DSN="postgresql://contextunity:contextunity_dev@cu-postgres:5432/contextunity" \
  -e POSTGRES_DSN="postgresql://contextunity:contextunity_dev@cu-postgres:5432/contextunity" \
  -e HOME="$HOME" \
  -w "$REPO" \
  python:3.13-slim \
  "$REPO/.venv/bin/python3" -m pytest \
  tests/integration_inproc/ \
  services/brain/tests/ \
  services/forge/tests/ \
  -q --tb=line
```

If host networking works after the Tailscale fix:

```bash
export BRAIN_TEST_DSN="postgresql://contextunity:contextunity_dev@127.0.0.1:5432/contextunity"
uv run --all-packages pytest tests/ packages/*/tests/ services/*/tests/ -q --tb=line --strict-markers
```

Further repro context: `planner/roadmap/phase-01/tasks/rls-tenant-isolation-proof.md` (Reproducibility note).


# ==========================================================================
# FILE: .agents/skills/type-validation/SKILL.md
# ==========================================================================

---
name: type-validation
description: "Use AFTER contract-boundaries design is applied — run ruff, basedpyright (--warnings for core), architecture conformance, and targeted pytest. Not a substitute for docs/architecture/type-boundaries.md."
---

# Type Validation Skill (Procedural Workflow)

**Prerequisite:** Apply `.agents/skills/contract-boundaries/SKILL.md` first for any typing or payload boundary change.

Use this skill to run the validation toolchain. Invariants: [type-boundaries.md](../../../docs/architecture/type-boundaries.md), [code-quality.md](../../../docs/architecture/code-quality.md).

## Steps

1. **Self-Review** (against [type-boundaries.md](../../../docs/architecture/type-boundaries.md)):
   - No `Any`, `cast`, or `# type: ignore` for boundary fixes.
   - L2 guards (`is_json_dict` / `is_json_value`) on config/manifest/JSON load paths.
   - SDK call sites use `ContextUnitPayload` / `JsonDict`, not bare `dict[str, object]`.
   - Bare `object` reads use `contextunity.core.narrowing` or `sdk.payload.get_*` per §4.5 — no service re-exports or inline `cast`.
   - Pydantic bundle fields use `WireValue`, not recursive `JsonValue`.
   - Docstrings on new/changed public APIs per `docstring-standardization` skill.

2. **Execute Linting**:
   ```bash
   uv run ruff check packages/core/src packages/core/tests
   ```

3. **Run Type Checker** (`basedpyright`) from monorepo root:

   ```bash
   uv run basedpyright --project pyrightconfig.json --warnings
   ```

   Optional stricter pass on core only: `uv run basedpyright packages/core/src --warnings`

   After changing `types/django/stubs/*`, re-run the full project command above.

4. **Validate Architecture**:
   ```bash
   uv run pytest tests/test_architecture_conformance.py
   ```
   Includes `TestJsonParsingBoundary` (json only in `parsing.py`).

5. **Verify Behavior**:
   ```bash
   uv run pytest packages/core/tests/ -q --tb=short
   ```

5b. **Runtime regression guards** (when scope touched `types.py`, interceptors, Pydantic+`StructDataValue`, or engine `TYPE_CHECKING` annotations — see [type-boundaries.md §8.1](../../../docs/architecture/type-boundaries.md)):
   ```bash
   uv run pytest packages/core/tests/test_contract_boundaries.py packages/core/tests/test_security.py -q
   uv run --package contextunity-worker pytest services/worker/tests/test_engine_imports.py -q
   ```
   Do not claim typing work complete if only `basedpyright` passed.

6. **Refresh API Index** (if public surface changed):
   ```bash
   python .agents/skills/griffe-api-docs/scripts/generate_api_docs.py
   ```


# ==========================================================================
# FILE: extensions/commerce/AGENTS.md
# ==========================================================================

# ContextCommerce — Agent Instructions

Domain layer: Enterprise Django PIM, catalogue schemas, Harvester (supplier integrations), data enrichment loops, and product matching engine.

**Types & payloads:** [docs/architecture/type-boundaries.md](../../docs/architecture/type-boundaries.md)
**Code quality:** [docs/architecture/code-quality.md](../../docs/architecture/code-quality.md)
**PIM grids / grid-view-spec:** [docs/commerce-gridview-migration-plan.md](docs/commerce-gridview-migration-plan.md)

**GridViewSpec MCP:** `gridviewspec-mcp` in repo-root `.mcp.json` (user install:
`pip install "grid-view-spec[mcp]"`). Use `gridview_migration_hints` +
`gridview_validate` per migration plan. Setup:
`projects/grid-view-spec/docs/tools/mcp-server.md`.

**Package pin:** `grid-view-spec` editable path dep — do not change
`grid_view_spec` contracts inside host repos; bump/reinstall the package when the contract
changes.

## Entry & verification

| Task | Command |
|------|---------|
| Workspace | `extensions/commerce/` |
| Types | `uv run basedpyright --project pyrightconfig.json --warnings` (repo root) |
| ORM contract tests (Tier B-lite) | `cd extensions/commerce && uv run pytest tests/test_django_imports.py tests/test_orm_contracts.py -q` |

## Always-On Invariants

1. **Decoupled Architecture**: Commerce is strictly decoupled from Router. Never import from `contextunity.router.*`. All AI delegation must be declared via the manifest graph (`contextunity.project.yaml`).
2. **Federated Tools Pattern**: Domain-specific logic lives in `mcp/tools/` as `@federated_tool` handlers, which Router calls via gRPC BiDi streams during graph execution.
3. **Data Boundary**: Supplier feeds (`DealerProduct` in harvester) must never leak directly into public catalogue schemas without an explicit matching approval step.
4. **Task Orchestration**: Background worker tasks are managed via Huey (Redis), migrating to Temporal in Phase 4.
5. **Django Context Isolation**: Always ensure Django settings are loaded properly using `os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")` in commands or entry points.
6. **Spot Tenant Boundaries**: Keep all matching, ingestion, and enrichment tasks strictly isolated within the boundaries of the request's tenant ID.

## Primary Skill Routing

Choose at most **1 primary skill** based on the target task:
- **Writing new features or modifying workflows** → `acdd-feature-development`
- **Implementing/verifying Python code & tests** → `tdd`
- **Python typing, JSON seams, Pydantic models, basedpyright** → **`contract-boundaries`** (primary) → **`type-validation`**
- **Debugging, traceback analysis, & fixing bugs** → `diagnose`
- **File additions / structural updates** → `mempalace-files-changed`

## Workflow Routing Table (Slash Commands)

- **Add/Integrate New Supplier** → [/integrate-supplier](../../.agents/workflows/integrate-supplier.md)
- **Commerce Product Normalization (Gardener)** → [/gardener](../../.agents/workflows/commerce-gardener.md)
- **Commerce Image Pipeline & Storage** → [/image-pipeline](../../.agents/workflows/commerce-image-pipeline.md)
- **Contract boundaries** → [/contract-boundaries](../../.agents/workflows/contract-boundaries.md)
- **Documentation Standards** → [/documentation-standard](../../.agents/workflows/documentation-standard.md)


# ==========================================================================
# FILE: extensions/rag/AGENTS.md
# ==========================================================================

# ContextRAG — Agent Instructions

Agnostic RAG and Chat HTTP Gateway serving the web frontend and Telegram bots.

**Types & payloads:** [docs/architecture/type-boundaries.md](../../docs/architecture/type-boundaries.md)
**Code quality:** [docs/architecture/code-quality.md](../../docs/architecture/code-quality.md)

## Entry & verification

| Task | Command |
|------|---------|
| Workspace | `extensions/rag/` |
| Types (rag scope) | `uv run basedpyright extensions/rag/src --warnings` |
| Monorepo gate | `uv run basedpyright --project pyrightconfig.json --warnings` |

## Always-On Invariants

1. **Strict Router Routing**: RAG is strictly a data broker. It must NEVER make direct calls to LLMs/embeddings or use raw packages like `litellm`. All AI execution must go through the gRPC `RouterClient`.
2. **Business Logic Decoupling**: Do not write domain or project-specific logic (e.g. nszu report classification, file parsers) in this gateway. Keep the API generic.
3. **Session & Cache Storage**: Caching and local session mapping must use the generic `services` database layer abstractions. Never write inline raw SQL queries inside endpoint functions.
4. **Validation Control**: Validate all incoming/outgoing payloads via strict Zod (frontend) or Pydantic (backend) models.
5. **Async Event Loop**: Endpoints must be strictly non-blocking (`async def`). Do not perform blocking file I/O or network requests.

## Primary Skill Routing

Choose at most **1 primary skill** based on the target task:
- **Writing new HTTP endpoints / API routes** → `acdd-feature-development`
- **Implementing/verifying Python code & tests** → `tdd`
- **Python typing, API/Pydantic payloads, basedpyright** → **`contract-boundaries`** (primary) → **`type-validation`**
- **Debugging, traceback analysis, & fixing bugs** → `diagnose`
- **File additions / structural updates** → `mempalace-files-changed`

## Workflow Routing Table (Slash Commands)

- **Contract boundaries** → [/contract-boundaries](../../.agents/workflows/contract-boundaries.md)
- **Documentation Standards** → [/documentation-standard](../../.agents/workflows/documentation-standard.md)


# ==========================================================================
# FILE: extensions/spatial/AGENTS.md
# ==========================================================================

# ContextSpatial — Agent Instructions

Outer-world interaction layer containing planned features for voice/telephony, geospatial intelligence, vision recognition, and AR/VR capabilities.

**Types & payloads:** [docs/architecture/type-boundaries.md](../../docs/architecture/type-boundaries.md)
**Code quality:** [docs/architecture/code-quality.md](../../docs/architecture/code-quality.md)

## Entry & verification

| Task | Command |
|------|---------|
| Workspace | `extensions/spatial/` |
| Types (spatial scope) | `uv run basedpyright extensions/spatial/src --warnings` |
| Monorepo gate | `uv run basedpyright --project pyrightconfig.json --warnings` |

## Always-On Invariants

1. **Scaffold Status**: This package is currently a scaffold. No core logic or API clients should be written here without explicit architectural promotion.
2. **Universal Envelope**: All gRPC communication must use the standard `ContextUnit` envelope.
3. **Configuration Isolation**: All environment variables and settings must go through `SpatialConfig`. Never use bare `os.environ` or `os.getenv()`.

## Primary Skill Routing

Choose at most **1 primary skill** based on the target task:
- **Writing new scaffolding or config features** → `acdd-feature-development`
- **Implementing/verifying Python code & tests** → `tdd`
- **Python typing, config payloads, basedpyright** → **`contract-boundaries`** (primary) → **`type-validation`**
- **Debugging, traceback analysis, & fixing bugs** → `diagnose`
- **File additions / structural updates** → `mempalace-files-changed`

## Workflow Routing Table (Slash Commands)

- **Contract boundaries** → [/contract-boundaries](../../.agents/workflows/contract-boundaries.md)
- **Documentation Standards** → [/documentation-standard](../../.agents/workflows/documentation-standard.md)


# ==========================================================================
# FILE: packages/cli/AGENTS.md
# ==========================================================================

# ContextCLI — Agent Instructions

Unified developer command-line interface for local service lifecycle orchestration, configurations management, and portable data migrations.

**Types & payloads:** [docs/architecture/type-boundaries.md](../../docs/architecture/type-boundaries.md)
**Code quality:** [docs/architecture/code-quality.md](../../docs/architecture/code-quality.md)

## Entry & verification

| Task | Command |
|------|---------|
| Workspace | `packages/cli/` |
| Types (cli scope) | `uv run basedpyright packages/cli/src --warnings` |
| Monorepo gate | `uv run basedpyright --project pyrightconfig.json --warnings` |

## Always-On Invariants

1. **No Business Logic**: CLI commands must act only as thin orchestration wrappers. Do not embed domain business logic here.
2. **Lazy Import Pattern**: Heavy dependencies (`brain`, `router`, `worker`, `forge`) must be imported lazily inside specific command handlers. Top-level imports are restricted to lightweight utilities like `typer` or `rich`.
3. **No Direct Database Queries**: Never execute raw SQL queries from the CLI. Always delegate to the appropriate storage abstractions (`SqliteBrainStore` or `BrainPortableArchiveWriter`).
4. **Configuration Safety**: All settings and paths must go through `contextunity.core.config`. No bare `os.getenv()`.
5. **CLI Size Constraints**: Command definition modules (e.g. `main.py`) must remain under 400 lines. If a command handler grows, delegate to CLI subcommands in `commands/`.
6. **Fail-Closed Target Resolution**: Unresolved targets (such as unregistered `stack:*` patterns) must crash explicitly. Never silently fall back to defaults.

## Primary Skill Routing

Choose at most **1 primary skill** based on the target task:
- **Adding or modifying Typer commands** → `acdd-feature-development`
- **Implementing/verifying Python code & tests** → `tdd`
- **Python typing, config/CLI payloads, basedpyright** → **`contract-boundaries`** (primary) → **`type-validation`**
- **Debugging, traceback analysis, & fixing bugs** → `diagnose`
- **Configuration or env parsing** → `core-contract-change`
- **File additions / structural updates** → `mempalace-files-changed`

## Workflow Routing Table (Slash Commands)

- **Contract boundaries** → [/contract-boundaries](../../.agents/workflows/contract-boundaries.md)
- **Documentation Standards** → [/documentation-standard](../../.agents/workflows/documentation-standard.md)


# ==========================================================================
# FILE: packages/core/AGENTS.md
# ==========================================================================

# ContextCore — Agent Instructions

Kernel package of the platform containing shared types (`ContextUnit`, `ContextToken`), gRPC contracts, signing backends, authorization engine, service SDKs, and exceptions.

**Types & payloads (canonical):** [docs/architecture/type-boundaries.md](../../docs/architecture/type-boundaries.md)
**Code quality:** [docs/architecture/code-quality.md](../../docs/architecture/code-quality.md)
**Monorepo agent rules:** [AGENTS.md](../../AGENTS.md)

## Entry & verification

Run from monorepo root (`contextunity/`).

| Task | Command |
|------|---------|
| Tests | `uv run pytest packages/core/tests -q --tb=short` |
| Lint | `uv run ruff check packages/core/src packages/core/tests` |
| Types (core — strict) | `uv run basedpyright packages/core/src --warnings` |
| Monorepo gate | `uv run basedpyright --project pyrightconfig.json --warnings` |
| Architecture | `uv run pytest tests/test_architecture_conformance.py -q` |
| Runtime guards (§8.1) | `uv run pytest packages/core/tests/test_contract_boundaries.py packages/core/tests/test_security.py -q` |

Workspace: `packages/core/` (`src/contextunity/core/`).

## Always-On Invariants

1. **Pure Infrastructure (Zero Business Logic)**: Core must remain completely generic. Never reference specific project domains (e.g. nszu, traverse), tenant IDs, or product-specific schemas in code.
2. **Strict Dependency Bound**: Heavy dependencies (e.g., encryption backends, KMS clients) must be loaded lazily to keep the core package load times minimal.
3. **Protobuf Evolution Policy**: If you modify any `.proto` file in `protos/`, you MUST immediately run:
   ```bash
   uv run python scripts/build_protos.py
   ```
   Never modify generated `*_pb2.py` or `*_pb2_grpc.py` files directly.
4. **Exception Hierarchy**: All exceptions must inherit from `ContextUnityError`. Map all gRPC endpoints to standard codes using the centralized `ErrorRegistry`.
5. **Config Isolation**: All environment variables and settings must be accessed via centralized configs (`SharedConfig` or `SharedSecurityConfig`). No bare `os.getenv()` in logic files.
6. **Token & Crypto Utilities**: No inline HMAC, signing, or encryption. Use `contextunity.core.token_utils` and the centralized signing backends.
7. **Universal Envelope**: All gRPC RPC handlers must use `ContextUnit` as the universal envelope message. Domain-specific data resides in the `payload` dictionary.
8. **Type layers**: L0–L4 per [type-boundaries.md](../../docs/architecture/type-boundaries.md). Services import from `contextunity.core.types` / `contextunity.core.sdk.types` — never redefine `JsonValue`, `ContextUnitPayload`, or parallel trees. **Narrowing:** L2 guards → `types.is_json_*`; L3 payload keys → `sdk.payload.get_*`; bare `object` → `contextunity.core.narrowing` (§4.5). No `cast`, `Any`, or `# type: ignore` on boundary fixes.

## Primary Skill Routing

Choose at most **1 primary skill** based on the target task:

| Trigger | Skill |
|---------|-------|
| `types.py`, `parsing.py`, SDK payloads, JSON/gRPC seams, `basedpyright` | **`contract-boundaries`** (primary) → **`type-validation`** |
| `.proto` changes | `proto-change` |
| Exceptions, registry, config schemas | `core-contract-change` (also read **`contract-boundaries`** for type touches) |
| Security interceptors / Authz | `security-implementation` |
| File add/move/delete | `mempalace-files-changed` |

## Workflow Routing (Slash Commands)

| Command | Workflow |
|---------|----------|
| Contract boundaries | [/contract-boundaries](../../.agents/workflows/contract-boundaries.md) |
| Documentation standards | [/documentation-standard](../../.agents/workflows/documentation-standard.md) |
| gRPC Brain Client SDK | [/brain-sdk](../../.agents/workflows/brain-sdk.md) |


# ==========================================================================
# FILE: services/brain/AGENTS.md
# ==========================================================================

# ContextBrain — Agent Instructions

Knowledge layer: vector storage, knowledge graphs, taxonomy hierarchies, and episodic agent memory.

**Types & payloads:** [docs/architecture/type-boundaries.md](../../docs/architecture/type-boundaries.md)
**Code quality:** [docs/architecture/code-quality.md](../../docs/architecture/code-quality.md)

## Entry & Execution

Run from monorepo root (`contextunity/`) unless noted.

| Task | Command |
|------|---------|
| Workspace | `services/brain/` |
| Run | `uv run python -m contextunity.brain` |
| Tests | `uv run --package contextunity-brain pytest services/brain/tests` |
| Lint | `cd services/brain && uv run ruff check src tests` |
| Types (brain scope) | `uv run basedpyright services/brain/src/contextunity/brain --warnings` |
| Monorepo gate | `uv run basedpyright --project pyrightconfig.json --warnings` |
| Core guards (shared types / interceptors) | [type-boundaries.md §8.1](../../docs/architecture/type-boundaries.md) |

## Type hardening & skills

Import types from `contextunity.core.types` / `contextunity.core.sdk.types` — never fork `JsonValue` or `ContextUnitPayload` locally.

**Narrowing:** graph state, storage rows, ingestion — `from contextunity.core.narrowing import as_*`; gRPC/SDK payload fields — `sdk.payload.get_*`. See [type-boundaries.md §4.5](../../docs/architecture/type-boundaries.md). No service-local `narrow.py` re-exports.

| Trigger | Skill |
|---------|-------|
| Typing, JSON/gRPC, ContextUnit payloads, `dict[str, object]`, basedpyright | **`contract-boundaries`** (primary) → **`type-validation`** |
| Core types / parsing / SDK | **`core-contract-change`** + **`contract-boundaries`** |
| Bug / regression | `diagnose` |
| Implementation loop | `tdd` |

Workflow: [/contract-boundaries](../../.agents/workflows/contract-boundaries.md). Monorepo: [AGENTS.md](../../AGENTS.md).

## Platform Invariants
Follow `packages/core/AGENTS.md` for proto, config, exception, and token rules. In this service:
- **Config**: use `SharedConfig` / Brain config models — no bare `os.getenv()` or `os.environ`.
- **Exceptions**: inherit `contextunity.core.exceptions.ContextUnityError`.
- **Crypto/tokens**: use `contextunity.core.token_utils` — no inline HMAC or encryption.

## Strict Boundaries & Tenancy
1. **ContextUnit Only**: All gRPC requests and responses MUST use the `ContextUnit` envelope from `contextunity.core`. No custom payload schemas.
2. **PostgreSQL RLS Tenancy**: All postgres access MUST enforce tenant isolation via Row Level Security (RLS). Every database connection must set the current tenant using:
   ```sql
   SET LOCAL app.current_tenant = '{tenant_id}';
   ```
3. **No Raw SQL in Handlers**: All SQL queries must live in the `storage/` abstraction layer, never inside gRPC handler classes.
4. **Strict Payload Configuration**: Brain payload models use Pydantic `extra="forbid"`. Any client payload MUST provide `tenant_id` for validation.
5. **No Model Orchestration**: Brain does not execute agent loops or make routing calls. It only performs data processing (RAG parsing, embedding generation, graph traversal, and storage).

## Database & Migration Invariants
- **Schema Authority**: `storage/postgres/schema.py` is the single source of truth for DDL.
- **Alembic Migrations**: All schema modifications MUST be accompanied by an Alembic migration script generated under `migrations/`.
- **Embeddings Dimension**: Vector dimension is fixed per deployment via `PGVECTOR_DIM` (e.g., `1536` for OpenAI, `768` for local models). Any mismatch in dimensions between client-side embeddings and the database schema will raise a validation exception.

---

## Workflow Routing Table (Slash Commands)

- **gRPC Brain Client SDK** → [/brain-sdk](../../.agents/workflows/brain-sdk.md)


# ==========================================================================
# FILE: services/forge/AGENTS.md
# ==========================================================================

# ContextForge — Agent Instructions

Consolidated observability (Forge Mode dashboards) and Lab tooling for ContextUnity.
Merges former `services/view` (ContextView) and `services/workshop` (ContextWorkshop) into one
Starlette-based service with a unified FastMCP process.

**Types & payloads:** [docs/architecture/type-boundaries.md](../../docs/architecture/type-boundaries.md)
**Code quality:** [docs/architecture/code-quality.md](../../docs/architecture/code-quality.md)
**Operator auth:** [docs/reference/operator-auth.md](../../docs/reference/operator-auth.md)
**Consolidation plan (complete):** [H-forge-contextforge-consolidation-view-workshop-starlette-grid-view-spec.md](../../../planner/plans/complete/forge/H-forge-contextforge-consolidation-view-workshop-starlette-grid-view-spec.md)
**Admin tooling plan (complete):** [H-forge-dashboard-admin-tooling-unification-brain-admin-mcp-cli-auth.md](../../../planner/plans/complete/forge/H-forge-dashboard-admin-tooling-unification-brain-admin-mcp-cli-auth.md)

## Ports

| Process | Port | Protocol |
|---------|------|----------|
| HTTP (Starlette / uvicorn) | **8300** | HTTP/1.1, ASGI |
| MCP server | **8301** | FastMCP streamable-http / SSE / stdio |

Brain observability reads use **Brain Admin gRPC** on Brain's port (`CU_BRAIN_GRPC_URL`, default 50051) via `BrainAdminClient` — Forge does not host a separate Admin gRPC servicer.

## Entry & Execution

Run from `services/forge/` (same as other CU services) unless noted.

| Task | Command |
|------|---------|
| Workspace | `services/forge/` |
| Run | `mise run forge` |
| Local via CLI | `contextunity local auth login` → `contextunity local up` (sets bearer + local HMAC verifier env) |
| Standalone | export bearer from credentials — see `services/forge/.env.example` |
| MCP | `mise run mcp` |
| Tests | `mise run test` or `uv run pytest tests/` |
| Lint | `mise run lint` |
| Types (forge scope) | from monorepo root: `uv run basedpyright services/forge/src/contextunity/forge --warnings` |
| Monorepo gate | from monorepo root: `uv run basedpyright --project pyrightconfig.json --warnings` |

## Process Architecture

ContextForge runs as **two separate processes** — never one:

1. **`python -m contextunity.forge`** — Starlette ASGI on port 8300.
2. **`python -m contextunity.forge mcp`** (or `contextunity-forge mcp`) — standalone FastMCP
   server on port 8301.

The MCP server is **never** spawned inside the ASGI worker lifecycle.

### stdio vs. HTTP MCP transport

| Transport | Auth | Notes |
|-----------|------|-------|
| **stdio** (Cursor, default local use) | Trusts OS user — no bearer required | Documented below |
| **streamable-http / SSE** | Requires `CU_FORGE_MCP_BEARER` **or** verified `ContextToken` with `admin:read` | Fails closed without auth config |

MCP HTTP binds `127.0.0.1` by default. Set `FORGE_MCP_INSECURE=1` only in controlled
environments; never expose `0.0.0.0` in production.

## Security Invariants

1. **`mint_service_token` is FORBIDDEN** in all of `services/forge/src/`.
   Forge does **not** mint operator tokens. CLI mints locally; Forge receives
   `CU_FORGE_BOOTSTRAP_BEARER` and forwards the same bearer to Brain gRPC.
   See [operator-auth.md](../../docs/reference/operator-auth.md) and `auth/operator_bearer.py`.

2. **`CU_PROJECT_SECRET` on Forge is local verifier-only** — allowed only for `CU_LOCAL_MODE=1` local HMAC bearer verification. Forge must never mint operator tokens from it.

3. **Brain reads via Brain Admin RPC** (`admin:read` token) — no direct SQL, no
   `brain_db` imports, no `SET LOCAL app.current_tenant = '*'`.

4. **Lab doc-index tenant is `_doc`** (Phase 0 Decision #1) — `ForgeConfig.brain_tenant` default is `_doc`.

5. **Subprocess tools** (`run_ruff`, `run_tests`) must never receive a Brain write token.
   HTTP MCP defaults to read-only tool surface; `action` tier requires `admin:write` token.

## Platform Invariants

Follow `packages/core/AGENTS.md` for proto, config, exception, and token rules. In this
service:

- **Config**: use `ForgeConfig` / `get_config()` — no bare `os.getenv()` or `os.environ`.
- **Exceptions**: inherit `contextunity.core.exceptions.ContextUnityError`.
- **Crypto/tokens**: use `contextunity.core.token_utils` — no inline HMAC or encryption.

## Layout Guide

```text
src/contextunity/forge/
├── __init__.py
├── __main__.py          # uvicorn entrypoint (HTTP 8300) + CLI dispatch
├── config.py            # ForgeConfig
├── app.py               # Starlette ASGI app
├── auth/                # Operator bearer + HTTP/MCP middleware
│   ├── operator_bearer.py
│   ├── middleware.py
│   ├── bootstrap.py
│   ├── login.py
│   └── mcp.py
├── dashboard/           # Forge Mode — GridViewSpec pages
├── lab/                 # Lab Mode — compiler, doc MCP, devtools
├── cli/                 # contextunity-forge status/traces/memory/events
├── data/                # BrainAdminClient gRPC wrappers
├── mcp/                 # Unified FastMCP server
└── store/               # Agent config SQLite
```

## Consolidation status (2026-06-15)

Structural workstreams WS-1–WS-8 are **complete**. Phase 8 adds functional surfaces (Librarian, review queues, evidence) on top of this service. Upstream `timeline`/`tree` grid-view-spec blocks remain optional (trace detail / agent hierarchy use `template` escape hatch today).

## Primary Skill Routing

- **Scaffold / structural work** → `mempalace-files-changed`
- **Typing, ContextUnit/gRPC seams, basedpyright** → `contract-boundaries` → `type-validation`
- **Security review** → `security-review`
- **Feature implementation** → `tdd`
- **Debugging** → `diagnose`

## Workflow Routing Table (Slash Commands)

- **Contract boundaries** → [/contract-boundaries](../../.agents/workflows/contract-boundaries.md)
- **Brain gRPC Client SDK** → [/brain-sdk](../../.agents/workflows/brain-sdk.md)
- **Documentation Standards** → [/documentation-standard](../../.agents/workflows/documentation-standard.md)


# ==========================================================================
# FILE: services/router/AGENTS.md
# ==========================================================================

# ContextRouter — Agent Instructions

AI Gateway and Agent Orchestration service (LangGraph compiler, gRPC/REST execution, registration, privacy, model routing).

**Deep architecture:** [docs/architecture/router-architecture.md](../../docs/architecture/router-architecture.md)
**Types & payloads:** [docs/architecture/type-boundaries.md](../../docs/architecture/type-boundaries.md)
**Code quality:** [docs/architecture/code-quality.md](../../docs/architecture/code-quality.md)
**Tenants & registration:** [docs/architecture/project-tenant-registration.md](../../docs/architecture/project-tenant-registration.md)
**Monorepo agent rules:** [AGENTS.md](../../AGENTS.md)

---

## Entry & verification

Run from the **monorepo root** (`contextunity/`) unless noted.

| Task | Command |
|------|---------|
| gRPC server | `uv run python -m contextunity.router` or `uv run contextrouter serve` |
| Tests | `uv run --package contextunity-router pytest services/router/tests` |
| Lint | `cd services/router && uv run ruff check src tests` |
| Types (router scope) | `uv run basedpyright services/router/src/contextunity/router --warnings` |
| Monorepo gate | `uv run basedpyright --project pyrightconfig.json --warnings` |
| Core guards (if touching shared types) | See [type-boundaries.md §8.1](../../docs/architecture/type-boundaries.md) and `packages/core/AGENTS.md` |

Workspace for edits: `services/router/` (`src/contextunity/router/`).

---

## Skill routing

| Trigger | Skill |
|---------|-------|
| Typing, JSON/gRPC, `dict[str, object]`, basedpyright | **`contract-boundaries`** (primary) → then **`type-validation`** |

**Narrowing:** LangGraph state / open dict reads → `contextunity.core.narrowing`; SDK payload keys → `sdk.payload.get_*`. [type-boundaries.md §4.5](../../docs/architecture/type-boundaries.md).
| gRPC interceptors, scopes, Shield | **`security-implementation`** |
| New graph/platform tool / template | **`acdd-feature-development`** |
| Bug / test failure | **`diagnose`** |
| Implementation loop | **`tdd`** |
| Connect external project | workflow [/connect-project-to-router](../../.agents/workflows/connect-project-to-router.md) |

---

## Package layout (agent map)

```
services/router/src/contextunity/router/
├── langchain_boundaries.py   # LangChain/LangGraph vendor calls (NOT under service/)
├── cortex/
│   ├── compiler/             # YAML → LangGraph (node_factory, platform_tools, node_executors)
│   ├── dispatcher.py         # Built-in graph entry (stream/invoke agent)
│   ├── dispatcher_agent/     # Dispatcher LangGraph + nodes/tools.py
│   ├── services/             # GraphService, RedisCheckpointSaver; dispatcher submodule
│   ├── privacy/              # PII masking store, anonymizer
│   ├── checkpoint_guards.py  # LangGraph checkpoint tuple validation
│   ├── graph_boundary.py     # Narrow LangGraph Protocol surfaces
│   ├── types.py              # GraphState, merge_graph_state_update, message reducers
│   └── tenant_scope.py
├── modules/                  # models/registry, observability, retrieval/rag, tools
├── service/                  # gRPC layer (explicit submodule imports only)
│   ├── registration_redis.py, registration_projection.py
│   └── mixins/execution/     # StreamAgent, ExecuteAgent, dispatcher execution
├── api/                      # FastAPI REST
└── cli/                      # contextrouter (legacy; see cli/README.md)
```

---

## Import boundaries (mandatory)

These rules prevent **import cycles** between gRPC `service/`, cortex compiler, and checkpoint code.

| Rule | Rationale |
|------|-----------|
| **`service/__init__.py` exports nothing** | Import `service.dispatcher_service`, `service.mixins.execution.agent`, etc. explicitly. |
| **`cortex.services` exports only `GraphService` / `get_graph_service`** | Do **not** re-export `DispatcherService` here. Import from `contextunity.router.cortex.services.dispatcher`. |
| **No `__getattr__` lazy barrel on `cortex.services`** | That pattern hid a cycle: `service` → mixins → `dispatcher` → `cortex.services` while the package was still loading (e.g. `redis_saver` tests). |
| **`langchain_boundaries.py` lives at router package root** | Tools/modules call LangChain without importing the gRPC `service` package barrel. |
| **`import contextunity.router` may use `__getattr__`** | CLI/`--help` only — lazy `stream_agent`, `get_dispatcher_service`, Langfuse helpers. Different concern from `cortex.services`. |
| **Platform tools must not import domain packages** | No `commerce/`, etc. (invariant 7 below). |

---

## Platform invariants

Follow `packages/core/AGENTS.md` for proto, exceptions, and tokens. In this service:

1. **Model registry only** — LLM calls go through `modules/models/registry`; no direct provider imports in `cortex/graphs/` or ad-hoc nodes.
2. **ContextUnit protocol** — cross-module payloads use `contextunity.core` envelope types.
3. **Project isolation** — no hardcoded project logic; plugins (`PluginContext`) or manifest-driven tools.
4. **Config-first** — `RouterConfig` / `SharedConfig`; no bare `os.getenv()` / `os.environ` in logic.
5. **No retrieval storage** — Brain stores vectors; Router orchestrates.
6. **Factory + strict config** — graphs compile via factories with Pydantic `NodeConfig`, not hardcoded models in nodes.
7. **No domain imports** in platform tools (`cortex/compiler/platform_tools/`).
8. **Named execution types** — gRPC stays L3 (`dict[str, WireValue]`); coerce once to L4 (`GraphRunConfigInput`, `RegisteredProjectConfig`) at ingress. See [type-boundaries.md](../../docs/architecture/type-boundaries.md).
9. **Typing hygiene** — no `cast()`, `Any`, or `# type: ignore` for boundary fixes; use `TypeGuard`, `match`/`isinstance`, and vendor wrappers in `langchain_boundaries.py` / `graph_boundary.py`. SQLite/Postgres rows from `fetchone()` are `object` until validated (e.g. `(str(),) | (bytes(),)` for encrypted columns in `privacy/masking/store.py`).
10. **Shield prompts** — when `services.shield.enabled` is true, Router must fetch prompts from Shield, not from stripped registration config. Node tokens use `agent_id=node:{project_id}:{node_name}`, effective `allowed_tenants`, and coarse `shield:secrets:read`; do not request per-prompt Shield scopes.

---

## Graph compiler

- **Templates:** `cortex/compiler/templates/` → `build_from_template()` / `TemplateDefinition`.
- **Node types (compile-time):** `llm`, `embeddings`, `agent`, `tool` — see `cortex/compiler/types.py` `Literal[...]`.
- **Federated tools:** not a fifth node type. Tool nodes use `tool_binding`; federated tools use the `federated:` namespace (or `federated_tool_map` alias resolution in `node_factory._resolve_binding` / `_resolve_manifest_tool_name`). Agent `tools:` lists use the same map.
- **Config merge:** node override → graph default → `RouterConfig`.
- **Model resolution:** per-node model → graph `defaults.model` → `CU_ROUTER_DEFAULT_LLM`.
- **Worker callbacks:** remote `ExecuteNode` only for nodes listed in the graph `router_callbacks` manifest.
- **Security:** `validation.py` (reserved names, cycles, binding namespaces); every node wrapped with `secure_node.make_secure_node()`.
- **State I/O:** prefer `state_routing.read_state_input` / `write_state_output` (`dynamic` bucket + top-level reducer keys in `STATE_TOP_LEVEL_KEYS`).

### Federated executor behavior

- Soft-skip (upstream error, missing required args) returns via `_federated_skip_update()` — sets `_last_node`, merges `intermediate_results`, and writes structured skip payload (do not silently return `{}`).
- Platform nodes should also publish `intermediate_results` on returns for traceability (`node_executors/platform.py`).

### Routing helper note

- `should_continue` in `state_routing.py` is intentionally unused in compiled graphs today; routing uses template edges and conditional executors. Do not wire it without a template contract change.

---

## LangGraph state & checkpoints

- **`merge_graph_state_update`** (`cortex/types.py`) — dict keys in `GRAPH_MERGE_DICT_KEYS` (`intermediate_results`, `dynamic`) shallow-merge; `_steps` last-write-wins per chunk.
- **`is_graph_state`** — boundary guard on merged runtime dicts (honest `is_object_dict`, not a full per-key TypedDict proof).
- **`_merge_langgraph_messages`** — centralizes LangGraph `add_messages` with typed message lists.
- **Redis checkpoints:** validate pending writes / metadata in `checkpoint_guards.py` (`match` patterns, no bare `cast`) before `RedisCheckpointSaver` persists.

---

## Stream execution & tracing

- **StreamAgent** replays `graph.astream_events` v2 into `BrainAutoTracer` via `modules/observability/astream_tracer_replay.py` (callbacks alone are unreliable on the stream path).
- **InvokeAgent** uses LangChain callbacks on the invoke path.
- **Progress SSE** uses `sanitize_for_struct` like final results (`service/mixins/execution/agent.py`).
- **StreamDispatcher / ExecuteDispatcher:** `BrainAutoTracer` appended in `DispatcherService._build_config` (`cortex/services/dispatcher.py`) with Langfuse callbacks; thread id = `session_id`.

---

## Tenant vs project

- **`project_id`:** registration identity (manifest bundle owner).
- **`allowed_tenants`:** execution/security scope on tokens and nodes — intersect at ingress (`_intersect_tenant_with_project`) and in `secure_node` / `tenant_scope.py`.
- **Do not** use `allowed_tenants` for registration introspection. **IntrospectRegistrations** filters by permissions `router:introspect:{project_id}`, `tools:register:{project_id}`, or `admin:all` — not tenant membership.

---

## Registration persistence (SSOT)

| Layer | Module |
|-------|--------|
| Redis authoritative | `service/registration_redis.py` (`router:registrations:*`, `:hash`) |
| Startup restore | `service/mixins/persistence.py` → in-process `RouterRegistry` |
| Compiler projection | `service/registration_projection.py` (malformed tool rows **skipped with warning** — lossy restore; re-register if tool lists look incomplete) |
| Idempotency (H12) | Hash match → skip full re-register after restoring in-memory graph/tool state from `router:registrations:{project_id}` if needed |

Legacy file-based registration is not SSOT. Federated tools are graph-scoped; Redis key pattern `router:registrations:{project_id}`.

---

## View ↔ Router trace contract

- Trace ids in metadata from `prepare_execution` / token `trace_id`.
- Progress/final SSE: `sanitize_for_struct` on router → client.
- Introspection: project-scoped permissions (see Tenant vs project).

---

## LLM providers & agent wrapper

- **Providers:** subclass `BaseLLM`, `max_retries=0` on SDKs, map errors to `ModelRateLimitError` / `ModelQuotaExhaustedError`, register in `BUILTIN_LLMS`.
- **Reasoning models** (`gpt-5`, `o1`, `o3`): `temperature=1`, use `max_completion_tokens` not `max_tokens`.
- **Node output:** partial state `dict` only; await async steps.
- **`add_messages` nodes:** return **new** messages (delta), not full history — `node_executors/agent.py`, dispatcher `nodes/agent.py`.

---

## Exception hygiene

Broad `except Exception` is allowed only for **graceful degrade** paths (checkpoint fallback, scanner, dedup, optional Redis init). Mark with `# graceful-degrade:` and log; re-raise or surface `ContextUnityError` for contract violations.

---

## Co-deploy

Router tenant scope requires matching `core.manifest.tenants` helpers — [project-tenant-registration.md](../../docs/architecture/project-tenant-registration.md).

---

## Workflow routing (slash commands)

| Command | Workflow |
|---------|----------|
| Connect project | [/connect-project-to-router](../../.agents/workflows/connect-project-to-router.md) |
| Contract boundaries | [/contract-boundaries](../../.agents/workflows/contract-boundaries.md) |


# ==========================================================================
# FILE: services/shield/AGENTS.md
# ==========================================================================

# ContextShield — Agent Instructions

Security layer: AI Firewall, Policy Engine, PKI & token signing, compliance auditing, gRPC service, and secret management.

**Types & payloads:** [docs/architecture/type-boundaries.md](../../docs/architecture/type-boundaries.md)
**Code quality:** [docs/architecture/code-quality.md](../../docs/architecture/code-quality.md)

## Entry & Execution

Run from monorepo root (`contextunity/`) unless noted.

| Task | Command |
|------|---------|
| Workspace | `services/shield/` |
| Run | `uv run python -m contextunity.shield` |
| Tests | `uv run --package contextunity-shield pytest services/shield/tests` |
| Lint | `cd services/shield && uv run ruff check src tests` |
| Types (shield scope) | `uv run basedpyright services/shield/src/contextunity/shield --warnings` |
| Monorepo gate | `uv run basedpyright --project pyrightconfig.json --warnings` |
| Core guards (interceptors / metadata) | [type-boundaries.md §8.1](../../docs/architecture/type-boundaries.md) |

## Type hardening & skills

gRPC metadata must accept `tuple`, `list`, and `grpc.aio.Metadata` (see `test_security.py` / §8.1). Token fields come from `ContextToken`, never from payload identity keys.

| Trigger | Skill |
|---------|-------|
| Typing, JSON/gRPC, secrets payloads, basedpyright | **`contract-boundaries`** (primary) → **`type-validation`** |
| Interceptors, scopes, policy | **`security-implementation`** |
| Core crypto / tokens | `core-contract-change` |
| Bug / regression | `diagnose` |

Workflow: [/contract-boundaries](../../.agents/workflows/contract-boundaries.md). Monorepo: [AGENTS.md](../../AGENTS.md).

## Platform Invariants
Follow `packages/core/AGENTS.md` for proto and exception rules. In this service:
- **Config**: use `SharedSecurityConfig` / Shield config models — no bare `os.getenv()` or `os.environ`.
- **Exceptions**: inherit `contextunity.core.exceptions.ContextUnityError`.
- **Crypto/tokens**: use `contextunity.core.token_utils` and Shield KMS backends — no inline HMAC or encryption.

## Strict Boundaries & Security Invariants
1. **Secure by Default**: Default deny, fail-closed. No opt-out. Policy evaluation failures must result in immediate `PERMISSION_DENIED`.
2. **Token-Centric Execution**: All authorization decisions are derived solely from the signature and fields of `ContextToken`. Payloads must never declare user identity fields.
3. **KMS Cryptographic Isolation**: Private signing keys MUST be encrypted at rest using a hardware security module (HSM), Cloud KMS, or a local Fernet backend keyed by `SHIELD_MASTER_KEY`.
4. **Secret Management Boundaries**: Shield acts as the vault manager. API keys, DB credentials, and external tokens are stored encrypted and only retrieved by authorized services via token validation.
5. **Prompt Namespace Contract**: `{project}/prompts/{node}` reads require coarse `shield:secrets:read`, tenant scope, verified `project_id`, and `agent_id=node:{project}:{node}`. Do not require per-prompt read/write scopes.
6. **Jailbreak and PII Detection**: Shield intercepts prompts to scan for prompt injections, jailbreaks, and PII. Shield detects and flags PII, while Router handles PII masking.
7. **Sub-millisecond Performance**: All prompt regex filters and signature evaluations MUST complete in under 1ms to prevent blocking the LLM gateway pipeline.
8. **Project ID Format**: Project IDs must follow the pattern `[a-z0-9][a-z0-9_-]{0,62}`. Delimiters (like colons) are strictly forbidden to prevent token spoofing.


# ==========================================================================
# FILE: services/worker/AGENTS.md
# ==========================================================================

# ContextWorker — Agent Instructions

Action layer: Temporal workflow execution, schedule registration, local tool execution, Router graph orchestration, and background job worker.

**Types & payloads:** [docs/architecture/type-boundaries.md](../../docs/architecture/type-boundaries.md)
**Code quality:** [docs/architecture/code-quality.md](../../docs/architecture/code-quality.md)

## Entry & Execution

Run from monorepo root (`contextunity/`) unless noted.

| Task | Command |
|------|---------|
| Workspace | `services/worker/` |
| Run gRPC | `uv run python -m contextunity.worker` |
| Run Temporal | `uv run python -m contextunity.worker --temporal` |
| Tests | `uv run --package contextunity-worker pytest services/worker/tests` |
| Lint | `cd services/worker && uv run ruff check src tests` |
| Types (worker scope) | `uv run basedpyright services/worker/src/contextunity/worker --warnings` |
| Monorepo gate | `uv run basedpyright --project pyrightconfig.json --warnings` |
| Engine import guard | `uv run --package contextunity-worker pytest services/worker/tests/test_engine_imports.py -q` |
| Core guards (shared types) | [type-boundaries.md §8.1](../../docs/architecture/type-boundaries.md) |

## Type hardening & skills

Use `from __future__ import annotations` when annotating with `TYPE_CHECKING` imports (see §8.1). Import envelope types from core — do not redefine.

| Trigger | Skill |
|---------|-------|
| Typing, JSON/gRPC, ContextUnit payloads, `dict[str, object]`, basedpyright | **`contract-boundaries`** (primary) → **`type-validation`** |
| Core config / exceptions | `core-contract-change` |
| Bug / regression | `diagnose` |
| Implementation loop | `tdd` |

Workflow: [/contract-boundaries](../../.agents/workflows/contract-boundaries.md). Monorepo: [AGENTS.md](../../AGENTS.md).

## Platform Invariants
Follow `packages/core/AGENTS.md` for proto, config, exception, and token rules. In this service:
- **Config**: use `SharedConfig` / Worker config models — no bare `os.getenv()` or `os.environ`.
- **Exceptions**: inherit `contextunity.core.exceptions.ContextUnityError`.
- **Crypto/tokens**: use `contextunity.core.token_utils` — no inline HMAC or encryption.

## Strict Boundaries & Sandboxing
1. **Infrastructure ONLY**: Worker provides workflow execution, task schedules, and queue management. It MUST NOT contain hardcoded domain business logic. Domain code must register its own workflows dynamically.
2. **Deterministic Workflows**: All code inside `@workflow.defn` decorated classes MUST be strictly deterministic.
   - **FORBIDDEN**: `datetime.now()`, `time.sleep()`, raw standard threads, random number generation (`random.random()`), filesystem access, network requests, or importing non-deterministic libraries.
   - **REQUIRED**: Use `workflow.now()`, `await workflow.sleep()`, and execute non-deterministic actions inside `@activity.defn` functions.
3. **Pydantic Configurations**: All dynamic schedules and workflow triggers pass configuration parameters validated via Pydantic schemas with `extra="forbid"`.
4. **ContextUnit Wrapper**: All gRPC triggers must accept inputs wrapped in the `ContextUnit` envelope.

## Temporal Activity Constraints
- **Activity Idempotency**: Since activities can fail and be retried, all activities MUST be idempotent (e.g. database upserts, idempotent API calls).
- **Execution Limits & Timeouts**: Every activity MUST specify an explicit `start_to_close_timeout` or `schedule_to_close_timeout`. Do not use infinite/default timeouts.
- **Activity Inputs**: Inputs/outputs of workflows and activities must be JSON-serializable dataclasses or Pydantic models.
