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
