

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

## CRITICAL: clean architecture, not “close milestone”

**Ship architecture slices. Do not optimize for closing roadmap checkboxes.**

Canonical DoD: [`../planner/roadmap/TASK_DEFINITION_OF_DONE.md`](../planner/roadmap/TASK_DEFINITION_OF_DONE.md) and [docs/architecture/code-quality.md § Definition of Done](docs/architecture/code-quality.md).

Before any task/`status: done` / milestone claim:

1. **Runtime path** exists (production caller + documented gate). Schema-only or pure-function-only is **not** done.
2. **Config is wired** (resolve reads L0/L1 as designed; no dead env/yml keys).
3. **Security seams** for path/file/event payloads (allowlist, size, tenant, redaction) are fail-closed when the task touches them.
4. **Tests** cover gate-off, reject, and missing-evidence paths — not only the golden happy path.
5. **No fake compat layers** that preserve a broken call site (e.g. always-pin wrappers that disable the new policy).
6. **Blockers** live in the planner task file; do not close while blockers remain.

If DoD fails, leave the task open. Prefer honest incomplete over false complete.

## Orientation
- **Repo index**: `docs/repo_map.txt` (generated; verify in source). API signatures: `docs/reference/api/`.
- **Tier-specific rules**: read the `AGENTS.md` in the package or service you are editing (`packages/core/`, `services/*`, `extensions/*`).
- **Planner**: `../planner/` is the separate roadmap repo. Start from the roadmap and current reality docs, then phase `milestone.md`, then `plans/active/` when scoping work; use planner drift/term/index scripts before claiming a state change. Task shape/DoD: `../planner/roadmap/TASK_DEFINITION_OF_DONE.md`.
- **Skills**: use the matching skill from `.agents/skills/` when a task fits. Keep task notes in the current plan or in the conversation.
- **Docs Sync**: when code changes affect behavior, APIs, types, or workflow, update the relevant documentation in the same task instead of leaving stale docs behind.
- **TDD / implementation test loop**: **`tdd`** skill. **Suite lanes & full gate
  (PATH L CLI vs Compose Postgres vs E2E)**: **`test-suite`** skill
  (`./scripts/hooks/pre-push`). Docker/Compose stack ops: **`docker-compose`**.
- **Commits**: when explicitly authorized to stage or commit, follow
  **[`commit-workflow`](.agents/skills/commit-workflow/SKILL.md)**.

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
| New feature/platform behavior / product flow | **`acdd-feature-development`** ([`/acdd`](.agents/workflows/acdd-feature-development.md)) |
| Bug/regression/performance | `diagnose` |
| Red-Green-Refactor, write/run tests during coding, widen verification | `tdd` |
| Full suite map, pre-push, PATH L CLI vs Compose Postgres lanes, live DSN | **`test-suite`** |
| Docker, Compose, container logs, PATH T stack ops | **`docker-compose`** |
| Run lint/pyright/conformance after boundary work | `type-validation` (supporting) |
| Security/auth/tokens/Shield | `security-implementation` |
| Permission denied / Shield mismatch | `security-debug-permission` |
| `.proto` changes | `proto-change` |
| Core SDK/config/errors | `core-contract-change` |
| Architecture/refactor/seams | `architecture-review` |
| File add/move/delete | `mempalace-files-changed` |
| Stage, split, commit, or amend changes | **`commit-workflow`** |
| Repo map regeneration | `repo-map` |
| API reference/docstring index regeneration | `griffe-api-docs` |

## Workflow Routing (Slash Commands)

| Command | Workflow |
|---------|----------|
| `/acdd` | [ACDD Feature Development](.agents/workflows/acdd-feature-development.md) |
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
description: "Agentic Contract-Driven Development loop for new features and flow changes: golden scenario, contract, multi-surface interface (gRPC/CLI/MCP as needed), implementation + TDD, docs, and coverage gap analysis against current code."
---

# ACDD Feature Development Skill

Use whenever you **start a new feature**, **change a logical product flow**, or **author a planner task/plan that will become implementation**.
Methodology source: [docs/testing/acdd_methodology.md](file:///home/oleksii/ContextUnity/contextunity/docs/testing/acdd_methodology.md).
Slash workflow: [`.agents/workflows/acdd-feature-development.md`](file:///home/oleksii/ContextUnity/contextunity/.agents/workflows/acdd-feature-development.md) (`/acdd`).

Supporting skills (do not replace this loop): `tdd`, `test-suite`, `contract-boundaries`, `documentation-standard` workflow when docs are the primary deliverable.

---

## 0. Clean architecture, not "close milestone"

Every ACDD loop must end in a **runtime architecture slice**, not a pure helper + green unit test.

Required layers ([TASK_DEFINITION_OF_DONE.md](../../../../planner/roadmap/TASK_DEFINITION_OF_DONE.md)):

1. Golden scenario (product path) + gate-off / fail-closed behavior
2. Contract (types, permissions, failures)
3. Interface **and** resolve/config ownership
4. Implementation including **production caller + gate**
5. TDD covering success **and** fail-closed paths
6. DoD check before planner `status: done`

**Forbidden exit:** schema-only, pure-function-only, dead config, fake compat wrappers.

---

## 0b. Analyze current code coverage (mandatory early)

**Before** inventing a new surface, scan what already exists.

1. **Repo orient:** `docs/repo_map.txt`, package/service `AGENTS.md`, related planner task/plan.
2. **Call graph:** find production callers (CLI, gRPC handlers, graph tools, MCP tools, Worker `run_*`, schedules).
3. **Contract inventory:** proto RPCs, Pydantic payloads, config keys (L0/L1), permissions/scopes.
4. **Test inventory:** unit / inproc / prod-like Postgres / PATH L — see [test-suite](../test-suite/SKILL.md). List gaps: gate-off, reject, missing evidence, security deny.
5. **Surface inventory:** what is already exposed via **gRPC**, **CLI**, **MCP** (if any), dashboard?
6. **Record the gap:** in the planner task or agent-run notes:
   - exists vs missing for scenario / contract / interface / tests / docs
   - reuse vs extend vs new

Do **not** add a second CLI/MCP/gRPC path when an existing one can be extended honestly.

---

## Interface surfaces (not skill-only)

The **interface contract** is how humans and tools **operate** the feature. It is **not** the agent skill file.

| Surface | Role | When |
|---------|------|------|
| **gRPC / SDK** | Service-to-service and typed platform clients | Default for Brain/Router/Worker/Shield RPCs |
| **CLI** | Operator pressure test; inspectable local/prod parity | Prefer for non-trivial operator actions; often required for PATH L |
| **MCP** (Forge MCP, etc.) | Agent/tool host integration | **As needed** — when operators/agents already use MCP for that domain, or task explicitly requires it; not mandatory for every Brain storage RPC |
| Graph tools / workflows | In-product execution | When the feature is graph- or job-driven |
| Config / manifest fields | Policy and gates | When rollout is gated |

Rules:

- Name **at least one** primary runtime surface (usually gRPC and/or CLI).
- Add **MCP only when** there is a consumer (Forge observability, docs tools, admin) or the task requires agent-host access — do not invent MCP for pure internal storage seams.
- Agent **skill** (procedure for coding agents) is separate from product MCP tools; see methodology §4.

---

## Documentation — is it covered?

| Docs kind | Covered by ACDD? | How |
|-----------|------------------|-----|
| **Human contract** for the feature (goal, I/O, invariants, failures) | **Yes** — part of the loop (contract + doc sync) | Task notes, architecture notes, public doc near the feature |
| **Operator surface docs** (CLI help, command contracts, MCP tool descriptions) | **Yes** — with the interface | Keep in sync with the surface you ship |
| **API / docstrings for public code** | **Yes** — Step Document | Google-style via docstring skill; regenerate API map if public surface changed |
| **Standalone doc-only campaigns** (style guide, bulk rewrite, handbook polish) | **No** — use [`/documentation-standard`](../workflows/documentation-standard.md) | ACDD only if the doc is the contract for a new/changed behavior |

ACDD does **not** replace full documentation-standard workflow; it **requires** enough human + operator docs that the feature is usable and auditable.

---

## Steps

1. **Locate & Orient**
   - Target dirs via `docs/repo_map.txt` and tier `AGENTS.md`.
   - Run **§0b coverage analysis** and write the gap list.

2. **Step 1: Golden Scenario**
   - End-to-end success path (CLI output, integration case, fixture, or RPC sequence).
   - Explicit inputs, outputs, and **gate-off** behavior.

3. **Step 2: Contract Definition**
   - Types, constraints, exceptions ([code-quality.md](file:///home/oleksii/ContextUnity/contextunity/docs/architecture/code-quality.md), [core-contracts.md](file:///home/oleksii/ContextUnity/contextunity/docs/architecture/core-contracts.md)).
   - Permissions, tenants, failure modes, side effects.

4. **Step 3: Interface Design**
   - Choose surfaces per table above (**gRPC + CLI** common; **MCP as needed**).
   - Name the **runtime caller** and config resolve path.
   - Keep signatures logic-agnostic.

5. **Step 4: TDD Implementation**
   - Implement with the [tdd](../tdd/SKILL.md) skill (red-green-refactor + widen verification).
   - Prefer production call path tests; use [test-suite](../test-suite/SKILL.md) for full gate / Postgres lanes.
   - Minimum local checks:
     ```bash
     uv run ruff check .
     uv run --all-packages pytest tests/test_architecture_conformance.py -q --tb=line
     ```

6. **Step 5: Document and Sync**
   - Public APIs: Google-style docstrings ([docstring-standardization](../docstring-standardization/SKILL.md)).
   - Operator/MCP strings if those surfaces changed.
   - Planner task DoD checkboxes; **do not** `status: done` if architecture DoD fails.
   - Update `step` / `changes` in `.agents/agent-run.md` when used.
   - If public API surface changed, regenerate API/repo map (griffe / `repo-map` skills) near handoff — not mid-loop spam.

---

## Exit checklist (honest done)

- [ ] Coverage gap recorded; reuse preferred over duplicate surfaces
- [ ] Golden scenario + fail-closed paths have tests (or documented blocked proof)
- [ ] Runtime caller + config resolve exist
- [ ] Primary interface chosen (gRPC/CLI/…); MCP only if justified
- [ ] Human-readable contract or task notes sufficient for operators/agents
- [ ] Planner blockers empty before `status: done`
- [ ] `/verification-before-completion` ACDD gate checked

## Appendix — examples (minimal)

### A. Brain RPC + SDK (no MCP)

- **Exists:** `UpsertCell` / SDK; tests on SQLite.
- **Gap:** fail-closed gate-off; live Postgres RLS proof.
- **Surfaces:** gRPC + SDK only; CLI later if operators need it; **MCP no**.
- **Golden:** upsert → get same tenant; other tenant empty.

### B. Operator CLI (PATH L)

- **Exists:** storage method only.
- **Gap:** no operator entry; no PATH L smoke.
- **Surfaces:** add `contextunity <cmd>`; gRPC already; **MCP no** unless Forge needs it.
- **Golden:** CLI JSON out matches SDK read.

### C. Forge MCP (as needed)

- **Exists:** Admin gRPC + dashboard.
- **Gap:** agent hosts cannot list cells without HTTP scraping.
- **Surfaces:** MCP tool wrapping Admin client; CLI optional mirror; **MCP yes** (consumer = IDE/agent host).
- **Golden:** MCP `get_cells` returns same shape as admin SDK.

### D. Worker job dual-runtime

- **Exists:** Temporal activity only.
- **Gap:** PATH L Huey/CLI; shared `run_*`.
- **Surfaces:** Worker gRPC StartWorkflow + `contextworker <job>`; **MCP no**.
- **Golden:** PATH L CLI completes shared runtime; PATH T schedule optional for HA claim.

Planner paste template: [TASK_ACDD_TEMPLATE.md](../../../../planner/roadmap/TASK_ACDD_TEMPLATE.md).
Shape check: `python3 planner/roadmap/check_task_shape.py --strict`.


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

## 0. Clean architecture DoD (mandatory)

**Anti-goal:** “close milestone” without a production slice.

Before approving a design or signing off a refactor, verify [TASK_DEFINITION_OF_DONE.md](../../../../planner/roadmap/TASK_DEFINITION_OF_DONE.md) / [code-quality.md §0](../../../docs/architecture/code-quality.md):

- [ ] Runtime **caller** exists (not pure helpers + unit tests alone)
- [ ] Config **resolve** reads every new public field
- [ ] No dead dual sources; no fake compat wrappers
- [ ] Security for path/file/event seams if introduced
- [ ] Task may not be marked done if any architecture layer is missing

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
# FILE: .agents/skills/commit-workflow/SKILL.md
# ==========================================================================

---
name: commit-workflow
description: "Create intentional, reviewable Git commits in the ContextUnity workspace. Use when the user asks to stage, split, commit, amend, or prepare multiple commits across contextunity and planner, especially with a dirty worktree or repo-wide hooks."
---

# ContextUnity Commit Workflow

Use this sequence whenever the user explicitly authorizes commits. The goal is
reviewable architecture slices without losing unrelated work or rediscovering how
the repository hooks behave.

## 1. Establish ownership and repository boundaries

1. Read the active `AGENTS.md` files and confirm the real Git root.
2. Treat `contextunity/` and `planner/` as separate repositories. Never combine
   them in one commit or run Git commands from the workspace parent.
3. Inspect before changing the index:

   ```bash
   git status --short
   git diff --stat
   git diff --cached --stat
   git log -10 --format='%h %s'
   ```

4. Assume every existing unstaged/staged/untracked change is intentional. Do not
   restore, reset, delete, amend, or rebase work that the user did not authorize.
5. If the request is “commit all changes”, inventory all paths and assign every
   path to a commit before staging. If scope is narrower, leave unrelated paths
   untouched.

## 2. Design the commit series

Split by architecture outcome, not file extension or arbitrary line count.
Typical order for a cross-service ContextUnity change:

1. workflow/build infrastructure required by later snapshots;
2. Core contracts, proto/SDK, manifest and shared types;
3. cross-service auth/security contract;
4. Brain persistence/runtime;
5. Router callers/runtime;
6. Worker PATH L/PATH T runtime;
7. CLI/Forge product surfaces;
8. integration fixtures and evidence;
9. generated and human documentation.

Change the order when dependencies require it. A commit should answer one review
question and include its focused tests. Avoid mixing planner changes into this
series; commit planner milestones/tasks separately.

Good message shape:

```text
<type>(<scope>): <imperative architectural outcome>

Explain why the slice exists, the important ownership/contract decision, and the
runtime or failure behavior it preserves. Do not repeat a file list.
```

Use `feat`, `fix`, `refactor`, `test`, `build`, `docs`, or `chore` according to the
observable change. Keep the subject concise; use the body for design context.

## 3. Normalize the index safely

- Prefer explicit `git add -- <paths>`; do not default to `git add .`.
- If mixed staging must be rebuilt, first inspect both index and worktree. Use
  `git restore --staged :/` only when the user authorized committing the entire
  current scope and no staged ownership must be preserved. This changes the index,
  not the worktree.
- Never use `git reset --hard`, `git checkout --`, or worktree `git restore` for
  commit preparation.
- After staging each slice:

  ```bash
  git diff --cached --stat
  git diff --cached --check
  git diff --cached --name-status
  git diff --cached -- <critical-paths>
  ```

Confirm no unrelated path entered the commit.

## 4. Format only the staged Python scope

Do not run a formatter blindly over the dirty repository. Format the staged Python
paths, then restage only files that were already in the slice:

```bash
git diff --cached --name-only --diff-filter=ACMR -- '*.py' \
  | xargs -r uv run ruff format --force-exclude

comm -12 \
  <(git diff --cached --name-only | sort) \
  <(git diff --name-only | sort)
```

Restage the listed intersections explicitly, then rerun `git diff --cached
--check`. Exact-content Python fixtures and generated files must be covered by
Ruff `exclude`, and explicit staged-path commands must pass `--force-exclude`;
otherwise formatting can silently corrupt fixture evidence.

## 5. Understand the hooks before splitting history

ContextUnity has two relevant checks:

- the fast staged pre-commit checks (Ruff formatting/lint and protobuf freshness);
- the repo-wide `quality-gate`, which runs strict typing and selected tests against
  the visible snapshot and may invoke the Docker-mounted Postgres runner.

Untracked future files remain visible to many tools even when tracked unstaged
changes are temporarily hidden. This can make an intermediate commit see new tests
without their later dependencies.

Preferred resolution: make the commit self-contained. When the rest of a dirty
worktree interferes with hooks, temporarily isolate it:

```bash
git stash push --keep-index --include-untracked -m 'commit-split-<scope>'
git status --short                 # staged slice only
git commit ...
git stash list | head             # verify the exact named stash
git stash pop 'stash@{0}'          # only when that exact entry is yours
```

Before stashing, ensure the staged slice has no unstaged hunks that still belong to
it. Never pop an arbitrary pre-existing stash, and never finish the task with the
temporary stash still holding the user's work.

Sometimes historical intermediate snapshots cannot pass the repo-wide gate: for
example, the old HEAD has type errors fixed by a later planned commit, or a new hook
requires a runner introduced by a later build commit. Do not destroy meaningful
commit boundaries merely to satisfy that artificial snapshot. Only after the full
integrated worktree has already passed the complete gate, it is acceptable to use:

```bash
SKIP=quality-gate git commit ...
```

This skips only the repo-wide hook; staged Ruff and protobuf checks still run. State
the reason in the work log. The final committed snapshot must run the complete gate
without `SKIP`. Never use `--no-verify` as the normal solution.

## 6. Verify after every commit

After each commit:

```bash
git show --stat --oneline HEAD
git status --short
```

Check that the intended paths were consumed and remaining paths still map to the
planned series. If a hook formats files, stage only those belonging to the current
slice and retry; do not absorb unrelated formatter drift.

## 7. Final integrated gate

After the last `contextunity` commit, require a clean worktree and run:

```bash
git status --short
uv run basedpyright --project pyrightconfig.json --warnings
uv run ruff check .
./scripts/hooks/pre-push
```

If the full gate finds a defect, fix the implementation and add a focused `fix(...)`
commit; do not rewrite assertions or hide the failure. Re-run the failed target and
then the full gate.

For planner changes, run and commit separately:

```bash
python3 roadmap/check_drift.py
python3 roadmap/check_terms.py
python3 roadmap/check_task_shape.py --phase phase-XX --strict
python3 .config/rebuild_index.py
git status --short
```

## 8. Handoff

Report commit hashes and subjects in order, the final validation counts, whether
any intermediate commit used `SKIP=quality-gate` and why, and confirm both repository
worktrees are clean. Do not claim completion while an exec session or temporary
stash created by this workflow is still active.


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

## Architecture DoD note

Typed contracts without a **runtime reader** are not a finished feature. After adding
manifest/config/Pydantic models, confirm resolve + caller exist
([TASK_DEFINITION_OF_DONE.md](../../../../planner/roadmap/TASK_DEFINITION_OF_DONE.md)).
Do not mark roadmap tasks done for schema-only PRs.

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
# FILE: .agents/skills/docker-compose/SKILL.md
# ==========================================================================

---
name: docker-compose
description: "Use for every ContextUnity Docker or Compose command, including PATH T, service logs, live-network tests, and container image rebuilds."
---

# Docker & Compose Skill

Use this skill before starting, rebuilding, inspecting, or testing the Compose
stack. Run commands from the monorepo root (`contextunity/`). The canonical
topology is `docker-compose.yml`; Docker support scripts live in
`infrastructure/docker/`.

## Safety invariants

1. Never mount the checkout or `.venv` read-write into a test container.
   Docker UID mappings can turn host files into `nobody` ownership.
2. Use `bash infrastructure/docker/pytest-network.sh ...` only when the host
   cannot reach published Postgres ports (the test gate does this automatically).
   It mounts the checkout read-only and uses an immutable test image.
3. Do not inspect or print container environment variables: they can contain
   credentials. Use `docker compose config`, health checks, and narrowly scoped
   service logs instead.
4. Treat `docker compose down` as destructive to running topology. Do not run
   it unless the requested operation requires recreation.

## PATH L vs PATH T

| Path | Use | Runtime |
|---|---|---|
| L | fast local CLI, unit/in-process tests, maintenance one-shots | SQLite / Huey; no Temporal process |
| T | production-like integration and worker durability proof | Compose Postgres / Redis / Temporal / service containers |

Do not claim PATH T evidence from a PATH L test, or the reverse. `docker-compose.yml`
is PATH T; `contextunity local ...` is PATH L.

## Day-to-day full test gate

**Do not** hand-export `BRAIN_TEST_DSN` for normal work. Use:

```bash
./scripts/hooks/pre-push
```

That is the full gate (unit/inproc + **prod-like Compose Postgres** + commerce).
Lane meanings (PATH L CLI local vs Postgres vs E2E): [test-suite](../test-suite/SKILL.md) skill.
This skill stays on Compose/stack ops only.

## Standard Compose commands

Validate configuration before starting services:

```bash
docker compose config --quiet
```

Start only infrastructure (gate does this automatically):

```bash
docker compose up -d postgres redis
```

Start the full PATH T topology:

```bash
docker compose up -d
docker compose ps
```

For a project-aware Worker, including Shield session bootstrap, mount the
canonical project manifest through the checked-in override. The host path must
be absolute; the checkout and virtualenv remain unmounted:

```bash
CU_MANIFEST_PATH=/absolute/path/contextunity.project.yaml \
  docker compose -f docker-compose.yml \
    -f infrastructure/docker/compose.project-manifest.yml up -d worker
```

Worker reads `services.shield.enabled` and `project.id` from that manifest.
Do not replace this with an auth-mode flag, project-id env, or credential file.

PATH T workflow evidence needs Temporal and Worker pollers:

```bash
docker compose up -d temporal brain worker router forge
docker compose ps
```

Service logs (not env dumps):

```bash
docker compose logs --tail=200 brain
docker compose logs --tail=200 worker
```

## Live-network pytest (fallback path)

Used automatically by `run-pytest-gate.sh` when host→`127.0.0.1:5432` fails
(e.g. Tailscale/docker bridge). Manual use:

```bash
bash infrastructure/docker/build-pytest-image.sh   # once / after uv.lock
bash infrastructure/docker/pytest-network.sh \
  tests/integration_inproc/ \
  services/brain/tests/ \
  -q --tb=line
```

The runner defaults `BRAIN_TEST_DSN` to
`postgresql://contextunity:contextunity_dev@cu-postgres:5432/contextunity`.

If host routing works, the ordinary host gate is enough — no manual DSN.

## Host networking troubleshooting

If containers are healthy but `127.0.0.1:5432` hangs, see the Tailscale notes in
`docker-compose.yml` (`tailscale set --exit-node-allow-lan-access=true`, then
recreate containers). The gate falls back to `pytest-network.sh` so tests still run.

## Embedding PATH T preflight

Embedding enrichment is fail-closed. Before enabling it, explicitly configure:

```bash
CU_BRAIN_EMBEDDING_ENRICHMENT_ENABLED=true
WORKER_EMBEDDING_ENRICHMENT_ENABLED=true
WORKER_TENANTS=<project-tenant>,_doc
CU_MANIFEST_PATH=/absolute/path/contextunity.project.yaml
```

The Brain embedder must also be a real, reachable provider with a vector
dimension matching `PGVECTOR_DIM`. Recreate only the affected services after
changing config:

```bash
CU_MANIFEST_PATH="$CU_MANIFEST_PATH" \
  docker compose -f docker-compose.yml \
    -f infrastructure/docker/compose.project-manifest.yml \
    up -d --force-recreate brain worker
```

These commands prepare a recipe; they do not constitute PATH T proof by themselves.

## Real-LLM auto-extract evidence

The CP-3 proof needs provider egress and a live Brain/Postgres boundary. Use the
checked-in runner after loading the gitignored root `.env`:

```bash
set -a && source .env && set +a
bash infrastructure/docker/run-real-llm-auto-extract-evidence.sh
```

The runner owns an isolated host-network pgvector/Brain topology, invokes the
immutable pytest image, and removes its temporary containers on exit. Override
`CU_EVIDENCE_POSTGRES_PORT` / `CU_EVIDENCE_BRAIN_PORT` only when the defaults
are occupied. Do not replace model/provider variables with literals in tests.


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

## 0. Honesty gate (before claiming done)

Against [TASK_DEFINITION_OF_DONE.md](../../../../planner/roadmap/TASK_DEFINITION_OF_DONE.md):

- [ ] Runtime path + gate exist if the task claimed product behavior
- [ ] Planner task blockers are empty **or** status stays open/`todo`
- [ ] Do **not** write “milestone done” if architecture layers are missing
- [ ] Prefer “open: missing X” over “done with optional follow-up that is actually required”

If DoD fails, handoff must state **not done** and list blockers in the planner task file.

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

## 0. Architecture DoD for security seams

Per [TASK_DEFINITION_OF_DONE.md](../../../../planner/roadmap/TASK_DEFINITION_OF_DONE.md): a feature that opens files, accepts paths, or emits events is **not done** until fail-closed security is in the **runtime path** (not “later”).

Minimum for path/file/config catalogs:
- Allowlist of roots (operator-controlled); reject traversal / out-of-root
- Size / budget caps before full read
- Tenant/token fail-closed where the feature is multi-tenant
- Event/log payloads: no free-form user content without redaction

Do not mark the task done if security is “known low risk” but unenforced.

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
description: "Use this skill to execute the Red-Green-Refactor loop and run targeted or full test suites. Full suite lane map (PATH L CLI vs Compose Postgres vs E2E) is in the test-suite skill."
---

# TDD & Test Refactoring Skill (Procedural Workflow)

Use this skill whenever you write or modify tests or application logic, or when running test gates as part of an implementation loop. Ensure test design conforms to the guidelines in [testing-standards.md](file:///home/oleksii/ContextUnity/contextunity/docs/architecture/testing-standards.md).

**Lane map / pre-push topology / PATH L vs prod-like Postgres / Compose E2E:** read [test-suite](../test-suite/SKILL.md). That skill owns *how the suite is organized*; this skill owns *how you drive Red-Green-Refactor and verification during coding*.

## 0. Architecture DoD (tests alone ≠ done)

Happy-path unit green does **not** complete a roadmap task. See [TASK_DEFINITION_OF_DONE.md](../../../../planner/roadmap/TASK_DEFINITION_OF_DONE.md).

Mandatory test coverage for policy/runtime features:

- Gate **off** (static/default behavior)
- Gate **on** success path
- Fail-closed: reject, budget, missing evidence, security deny, invalid config
- When claiming Brain/Synapse/workflow: at least one test that exercises the **production call path** (or documented contract boundary), not only a pure helper

Do not mark planner task `status: done` if only pure-function tests exist while the runtime caller is missing.

## Steps

1. **Red Phase (Write Failing Test)**
   - Identify the target behavior.
   - Write a unit (or contract / inproc) test exercising this behavior.
   - Run the test to confirm it fails:

     ```bash
     uv run --all-packages pytest <path_to_test_file> -q --tb=short
     ```

2. **Green Phase (Make Test Pass)**
   - Implement the minimal amount of code needed to make the test pass.
   - Run the test to verify it passes.

3. **Refactor Phase (Clean Up)**
   - Refactor the implementation and the test code for clarity, modularity, and line limits.
   - Standardize docstrings of all new or modified functions and classes using the [docstring-standardization](../docstring-standardization/SKILL.md) skill when applicable.
   - Confirm all tests remain green.

4. **Verify Behavior Suite**
   - Widen scope from fastest / most targeted to broader coverage:

     ```bash
     # 1. Recently changed / picked files (if available):
     uv run --all-packages pytest --picked -q --tb=short

     # 2. Service or package tests for the area you touched:
     uv run --all-packages pytest <service_or_package>/tests/ -q --tb=short

     # 3. Architecture conformance when boundaries/contracts changed:
     uv run --all-packages pytest tests/test_architecture_conformance.py -q --tb=short
     ```

5. **Full gate before handoff / push**
   - Run the monorepo full gate (unit/inproc + prod-like Compose Postgres + commerce):

     ```bash
     ./scripts/hooks/pre-push
     # equivalent:
     bash scripts/hooks/run-pytest-gate.sh
     ```

   - What that gate starts, how `BRAIN_TEST_DSN` is set, PATH L CLI vs Postgres vs E2E: **[test-suite](../test-suite/SKILL.md)**.
   - Do **not** claim “tests passed” if you only ran unit tests while live Postgres cases were skipped and the task required storage/RLS proof.
   - Offline unit-only (rare): `CU_REQUIRE_LIVE=0 bash scripts/hooks/run-pytest-gate.sh` — then state honestly that prod-like Postgres was not run.

## Targeted runs during Red/Green

```bash
uv run --all-packages pytest path/to/test_file.py -q --tb=short
```

If Compose Postgres is already up, root `conftest.py` auto-exports `BRAIN_TEST_DSN` so live-gated tests in that file run without a manual export ritual. Prefer the full gate (step 5) over inventing one-off DSN recipes.

## Hooks (when you touch quality gates)

| Hook | Role |
|------|------|
| pre-commit | ruff + basedpyright + staged pytest (live env prep via `lib-test-env.sh`) |
| pre-push | full gate via `run-pytest-gate.sh` |

Install once: `./scripts/install-hooks.sh`.
Details and env vars: [test-suite](../test-suite/SKILL.md) and `scripts/hooks/README.md`.

## Related skills

| Need | Skill |
|------|--------|
| Full suite lanes, PATH L CLI, Compose Postgres, E2E, pre-push procedure | **[test-suite](../test-suite/SKILL.md)** |
| Compose start/rebuild/logs, network pytest image | [docker-compose](../docker-compose/SKILL.md) |
| Lint/pyright after typing work | [type-validation](../type-validation/SKILL.md) |


# ==========================================================================
# FILE: .agents/skills/test-suite/SKILL.md
# ==========================================================================

---
name: test-suite
description: "Canonical map of ContextUnity test lanes (unit, PATH L CLI local, PATH T/prod-like Postgres, full gate, compose E2E). Use for full suite, pre-push, pre-commit live prep, or any question about how tests are organized and run."
---

# Test suite skill — lanes, gates, and how to run them

**Read this skill** before claiming a full suite green, running pre-push, wiring CI/hooks, or explaining PATH L vs Postgres proof.

**Split of ownership:** `tdd` = Red-Green-Refactor + verification during coding (including full gate as step 5). **This skill** = suite topology, PATH L / Postgres / E2E vocabulary, hooks env, honest green claims.

Contract design for individual tests: [testing-standards.md](file:///home/oleksii/ContextUnity/contextunity/docs/architecture/testing-standards.md).
Placement parity (same public API, different backends): [local-prod-parity.md](file:///home/oleksii/ContextUnity/contextunity/docs/architecture/local-prod-parity.md).
Compose ops only: [docker-compose](../docker-compose/SKILL.md).

---

## 1. Vocabulary (do not blur these)

| Term | Means | Not |
|------|--------|-----|
| **Unit / inproc** | Fast tests: fakes, SQLite, ephemeral gRPC on `localhost:0`, no Docker required | “Local product env” |
| **PATH L / Local CLI** | Developer posture started by **`contextunity local up`** (LocalSupervisor): SQLite-vec Brain, Huey Worker, no Temporal process | Compose stack; “any test without Postgres” |
| **PATH T / prod-like** | Compose (or real) topology: **Postgres + Redis + services**; Worker may use Temporal | SQLite-only unit runs |
| **Live Postgres tests** | Pytest that opens real Postgres (RLS, storage parity, admin parity) via `BRAIN_TEST_DSN` — **prod-like storage**, usually Compose `cu-postgres` | Running full multi-service mesh |
| **Compose E2E** | Opt-in full mesh proof (`CU_COMPOSE_E2E=1` + service URLs + secrets) | Default pre-push |

**One public contract** across PATH L and PATH T (SDK names, payloads, tools). Backends may differ (SQLite vs Postgres, Huey vs Temporal).

---

## 2. What each lane proves

### A. Unit / inproc (always)

- Pure logic, contracts, interceptors, SQLite stores, in-process gRPC.
- Examples: most of `packages/*/tests/`, `services/*/tests/`, many `tests/integration_inproc/*` on SQLite.
- **PATH L factories in tests:** `create_local_brain()`, LocalSupervisor smoke — exercise the **same factories** CLI uses, still inside pytest (not a long-running `local up` process unless a test starts one).

### B. PATH L — CLI local environment

- Operator path: `contextunity local up` → LocalSupervisor lifecycle (Brain/Router/Worker/Forge as configured).
- Storage: SQLite (local brain path under `~/.contextunity` unless sandboxed).
- Worker: Huey / CLI one-shots; **no Temporal**.
- Proof in suite: `tests/integration_inproc/test_local_supervisor_brain_smoke.py` and dual-runtime Huey dispatch tests (`services/worker/tests/test_huey_dispatch.py`).
- Manual smoke (optional): start CLI local, hit SDK against local ports — not required for pre-push.

### C. PATH T storage — prod-like Postgres (Compose)

- Compose service **`postgres`** (`cu-postgres`, pgvector) = production-shaped Brain DB (RLS, `cells`, synapses, …).
- Tests set **`BRAIN_TEST_DSN`** automatically (hooks + root `conftest.py`) — **do not** hand-export for the default gate.
- Proves: RLS isolation, Postgres/SQLite parity, docs ingest, admin parity, live job ledger, etc.
- **Does not** by itself prove Temporal schedules or full mesh RPC between all containers.

### D. PATH T worker durability (Temporal)

- Full Compose worker + Temporal (+ pollers in worker process).
- Product evidence for schedules/embedding consume PATH T — often `CU_COMPOSE_E2E` or documented recipes in phase tasks.
- Ops: [docker-compose](../docker-compose/SKILL.md).

### E. Compose E2E (opt-in)

```bash
# Full mesh evidence only when you intentionally set:
CU_COMPOSE_E2E=1 CU_PROJECT_SECRET=… \
  bash infrastructure/docker/pytest-network.sh tests/integration_inproc/test_live_runtime_roundtrip.py
```

Default pre-push **skips** these two tests by design until E2E env is set.

---

## 3. Default full gate (one command)

From monorepo root `contextunity/`:

```bash
./scripts/hooks/pre-push
# equivalent:
bash scripts/hooks/run-pytest-gate.sh
```

| Step | Behavior |
|------|----------|
| 1 | Ensure Compose **postgres** is up (`docker compose up -d postgres`) |
| 2 | Export `BRAIN_TEST_DSN` / `POSTGRES_DSN` to host `127.0.0.1:POSTGRES_PORT` when reachable |
| 3 | If host cannot reach published ports → `infrastructure/docker/pytest-network.sh` (compose network DNS `cu-postgres`) |
| 4 | Run unit + inproc + live Postgres suites together |
| 5 | Commerce Django contract guards |

**No manual `export BRAIN_TEST_DSN=…` for this gate.**

| Env | Effect |
|-----|--------|
| `CU_REQUIRE_LIVE=1` | default — fail if Postgres cannot be used |
| `CU_REQUIRE_LIVE=0` | unit/inproc only (offline machines) |
| `CU_DISABLE_AUTO_BRAIN_TEST_DSN=1` | disable root `conftest.py` auto-DSN |
| `BRAIN_TEST_DSN=…` | override (must be reachable when set) |

Install hooks once: `./scripts/install-hooks.sh`

### Pre-commit vs pre-push

| Hook | Scope |
|------|--------|
| **pre-commit** | ruff + basedpyright + **staged** pytest (same live-env prep via `lib-test-env.sh`) |
| **pre-push** | **full** gate above |

---

## 4. Targeted runs during coding

Red-Green-Refactor procedure: [tdd](../tdd/SKILL.md).

```bash
uv run --all-packages pytest path/to/test_file.py -q --tb=short
```

If Compose Postgres is already up, root `conftest.py` auto-fills `BRAIN_TEST_DSN` so live-gated tests in that file run without export.

---

## 5. Agent claims (honest green)

| Claim | Required evidence |
|-------|-------------------|
| “Unit green” | Targeted or unit suite only — **not** full DoD |
| “PATH L ok” | Local factories / Huey / CLI smoke as claimed — **not** Postgres RLS |
| “Prod-like storage / RLS ok” | Live Postgres tests ran (gate or explicit DSN), not skipped |
| “PATH T worker / Temporal ok” | Temporal compose evidence, not Huey unit mocks |
| “Full gate green” | `./scripts/hooks/pre-push` exit 0 |
| “Compose E2E green” | `CU_COMPOSE_E2E=1` run with secrets + mesh |

Do **not** say “local + live” as a synonym for “unit + Postgres”. Say:

- **unit/inproc**
- **PATH L (CLI local)**
- **prod-like Postgres (Compose)**
- **PATH T Temporal / mesh** when applicable

---

## 6. Related scripts (source of truth in code)

| Path | Role |
|------|------|
| `scripts/hooks/run-pytest-gate.sh` | Full gate entry |
| `scripts/hooks/lib-test-env.sh` | Ensure postgres + DSN / network mode |
| `scripts/hooks/pre-push` | Thin wrapper → run-pytest-gate |
| `scripts/hooks/pytest-staged.sh` | Pre-commit staged areas + live prep |
| `infrastructure/docker/pytest-network.sh` | Host-blocked → run inside compose network |
| `conftest.py` (repo root) | Auto `BRAIN_TEST_DSN` when host Postgres accepts TCP |

Docker image build / stack logs → [docker-compose](../docker-compose/SKILL.md).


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

## 0. Do not greenwash incomplete architecture

Passing ruff/pyright **does not** mean a milestone is done. Types on a pure helper with no runtime path still fail [TASK_DEFINITION_OF_DONE.md](../../../../planner/roadmap/TASK_DEFINITION_OF_DONE.md). After toolchain green, confirm:

- New public types/config models are **read** by resolve/runtime (not orphan schema)
- No `cast` / `Any` / `# type: ignore` used to force “done”
- Handoff does not claim feature complete based only on typecheck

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
| New platform capability / shared SDK surface / cross-service contract flow | **`acdd-feature-development`** (then `contract-boundaries` + `tdd` as needed) |
| `types.py`, `parsing.py`, SDK payloads, JSON/gRPC seams, `basedpyright` | **`contract-boundaries`** (primary) → **`type-validation`** |
| `.proto` changes | `proto-change` |
| Exceptions, registry, config schemas | `core-contract-change` (also read **`contract-boundaries`** for type touches) |
| Security interceptors / Authz | `security-implementation` |
| Implementation loop (Red-Green after ACDD or small fix) | `tdd` |
| File add/move/delete | `mempalace-files-changed` |

## Workflow Routing (Slash Commands)

| Command | Workflow |
|---------|----------|
| ACDD feature loop | [/acdd](../../.agents/workflows/acdd-feature-development.md) |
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
| New feature / flow (storage RPC, enqueue, admin surface, product path) | **`acdd-feature-development`** → then `tdd` |
| Typing, JSON/gRPC, ContextUnit payloads, `dict[str, object]`, basedpyright | **`contract-boundaries`** (primary) → **`type-validation`** |
| Core types / parsing / SDK | **`core-contract-change`** + **`contract-boundaries`** |
| Bug / regression | `diagnose` |
| Implementation loop (Red-Green after ACDD or small fix) | `tdd` |
| Full suite / pre-push / Postgres lanes | `test-suite` |

Workflows: [/acdd](../../.agents/workflows/acdd-feature-development.md), [/contract-boundaries](../../.agents/workflows/contract-boundaries.md). Monorepo: [AGENTS.md](../../AGENTS.md).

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

- **New dashboard/MCP/CLI operator feature or flow** → **`acdd-feature-development`** → then `tdd` (MCP surface as needed)
- **Scaffold / structural work** → `mempalace-files-changed`
- **Typing, ContextUnit/gRPC seams, basedpyright** → `contract-boundaries` → `type-validation`
- **Security review** → `security-review` / `security-implementation`
- **Implementation loop (Red-Green after ACDD or small fix)** → `tdd`
- **Full suite / pre-push** → `test-suite`
- **Debugging** → `diagnose`

## Workflow Routing Table (Slash Commands)

- **ACDD feature loop** → [/acdd](../../.agents/workflows/acdd-feature-development.md)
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
| ACDD feature loop | [/acdd](../../.agents/workflows/acdd-feature-development.md) |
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
| New security feature / policy surface / auth flow | **`acdd-feature-development`** + **`security-implementation`** |
| Typing, JSON/gRPC, secrets payloads, basedpyright | **`contract-boundaries`** (primary) → **`type-validation`** |
| Interceptors, scopes, policy | **`security-implementation`** |
| Core crypto / tokens | `core-contract-change` |
| Bug / regression | `diagnose` |
| Implementation loop (Red-Green after ACDD or small fix) | `tdd` |

Workflows: [/acdd](../../.agents/workflows/acdd-feature-development.md), [/contract-boundaries](../../.agents/workflows/contract-boundaries.md). Monorepo: [AGENTS.md](../../AGENTS.md).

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
| New workflow / job / schedule / dual-runtime product path | **`acdd-feature-development`** → then `tdd` |
| Typing, JSON/gRPC, ContextUnit payloads, `dict[str, object]`, basedpyright | **`contract-boundaries`** (primary) → **`type-validation`** |
| Core config / exceptions | `core-contract-change` |
| Bug / regression | `diagnose` |
| Implementation loop (Red-Green after ACDD or small fix) | `tdd` |
| Full suite / pre-push / Postgres lanes | `test-suite` |

Workflows: [/acdd](../../.agents/workflows/acdd-feature-development.md), [/contract-boundaries](../../.agents/workflows/contract-boundaries.md). Monorepo: [AGENTS.md](../../AGENTS.md).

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
