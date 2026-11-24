---
title: "Documentation authoring and ACDD indexing rules"
doc_type: guide
---

# Documentation authoring and ACDD indexing rules

Describe the current monorepository in present tense. Verify runtime claims
against live source and tests. Use this file for documentation editing rules,
plan taxonomy, and gate order. Use [README.md](README.md) to navigate the documentation.

## Plans and milestones

`docs/roadmap.md` holds one or two paragraphs of platform direction.
`docs/plans/` holds proposals. A plan is not executable work.
`docs/milestones/` holds admitted contracts. ACDD reads and validates those files against `.acdd/profile.yaml`.

Give every plan YAML frontmatter with a descriptive slug `id` (no `PLAN-NNN` prefix), `title`, `doc_type: plan`, and `status` (`planned`, `active`, `completed`, or `cancelled`). Plans use the `spec_planning` profile by default via `acdd.yaml` (`specs.plans.profile: spec_planning`). Do not add unknown keys (`area`, `project`, `repository`) or legacy statuses (`queued`, `deferred`, `idea`) to plan or milestone frontmatter — ACDD 0.7.0 rejects unknown schema fields fail-closed; document owning domain (`core`, `router`, `brain`, `shield`, `worker`, `cli`, `commerce`) and readiness notes in the document body instead.
Place a large group in a domain directory such as `docs/plans/router/`. Readiness stays in `status` and the plan body, not in the directory name.

`docs/plans/deferred-backlog.md` records out-of-scope defects, technical debt, and findings discovered during task execution or reviews that cannot be fixed under the discovering task's scope.
- **On discovery**: When an out-of-scope defect is identified, record it in `docs/plans/deferred-backlog.md` with domain, location, failure condition, and discovering task. Do not make unauthorized cross-domain edits.
- **Before admission**: Milestone authors must inspect `docs/plans/deferred-backlog.md` for unclosed findings in their domain and admit them into relevant milestones.
- **On resolution**: When a finding is admitted into an active milestone scope or verified fixed in code, remove its entry from `docs/plans/deferred-backlog.md`.

Admit a plan by writing a milestone that names the plan and carries its commitments as tasks.
Keep one to five tasks in a milestone. Each task is one production seam with real paths in `scope`.
Name a milestone `PREFIX-NNN-slug.md`. The prefix is the owner. The number distinguishes slices of that owner.
Put the same prefix and number in frontmatter `id` (`P-001`).
Intra-spec dependencies use bare `<task-ref>`. Cross-milestone dependencies use `<milestone-id>:<task-ref>`.

The number has the form `x0x`. The hundreds digit is the sub-layer. The tens digit stays `0`. The units digit is the next slice in that sub-layer: `001`, `002`, then `101` for the next sub-layer.
Do not step by tens (`010`, `020`).

| Prefix | Band | Layer |
| --- | --- | --- |
| `P-` | `P-00x` | Core types, narrowing, and payload keys |
| | `P-10x` | Shared CLI |
| | `P-20x` | SDK bootstrap and the Django client |
| `R-` | `R-00x` | Project manifest router domains, registration, and toolkit identity |
| | `R-10x` | Classification contracts and router-owned execution |
| | `R-20x` | Graph execution and graph-first retrieval |
| | `R-30x` | RouterArchitect planning |
| `B-` | `B-00x` | Scope paths, CellEdges, BrainEngram, Engram View |
| | `B-10x` | Document lifecycle and ingestion |
| | `B-20x` | Consolidation cycle |
| | `B-30x` | Governance, promotion, and memory lint |
| | `B-40x` | Storage, compression, and seeds |
| `S-` | `S-00x` | Vault, signer, and secrets |
| | `S-10x` | Effect authorization and encrypted offload |
| | `S-20x` | Audit, AtomicShadowSwap, and evidence query |
| | `S-30x` | Tenant lifecycle authority |
| `W-` | `W-00x` | Inherited execution kernel, Huey, and Temporal |
| | `W-10x` | Runner, Strongman, and Sandman |
| | `W-20x` | TestMan and Auditor |
| | `W-30x` | Tenant lifecycle orchestration |
| `F-` | `F-00x` | Evidence views over Brain, Worker, and Shield |
| | `F-10x` | Lab mode and Librarian |
| | `F-20x` | Review queues |
| `EC-`| `EC-00x`| Catalogue models, domain read models, and the Django package surface |
| | `EC-10x`| Channel IO and sync |
| | `EC-20x`| Matcher and federated toolkit registration |
| | `EC-30x`| PIM workspace |
| | `EC-40x`| Copilot and content toolkit |
| | `EC-50x`| Storefront facets and publication |

Service CLI and SDK surfaces belong to that service's band. `P-10x` and `P-20x` are the shared platform tools.

Set `status` to `planned` until the first accepted claim. ACDD then advances the milestone into active execution.
Record `depends_on` as milestone ids or task coordinates. Put the same prerequisite on each blocked task's `depends_on`.

Commerce proposals and admitted milestones live in `extensions/commerce/docs/`.
Read [the Commerce documentation rules](../extensions/commerce/docs/AGENTS.md) before editing them.
Traverse proposals and milestones stay in the Traverse repository.

## Gates

ACDD 0.7.0 defines task and run stages governed by `.acdd/profile.yaml` (inheriting `code`).
`acdd_claim` / `acdd claim` returns `ClaimResp.contract` and `ClaimResp.guidance` for the claimed gate. Follow that guidance.

| Task Gate | Role | Proof |
| --- | --- | --- |
| `build` | `builder` | `proof: command` executing `build_check` with compiling, passing seam tests (`code.seam`, `exit_code == 0`) |
| `review` | `independent_reviewer` | `proof: review` over `paths`, `claims`, `architecture`, `concurrency`, `project_isolation`, `administration` (`fail: build`, `fail_drift: rearchitect`) |
| `deliver` | `independent_reviewer` | delivery commit/snapshot and durable task receipt (`save.immutable: true`, `save.post: commit`) |
| `rearchitect` | `architect` | architectural recovery after `architectural_drift` (`fail_drift`), recording decision on `acdd_blackboard` before routing to `build` |

Run stages encompass:
1. `blueprint_synthesis.synthesize` (role: `architect`, `proof: blueprint`)
2. `blueprint_synthesis.review` (role: `independent_reviewer`, `proof: review`)
3. `tasks` (the task gates above)
4. `run_tests` (executes `verify_all`: `python3 scripts/test_gate.py pre-push`; routes to `polish` on failure)
5. `polish` (role: `builder`, scoped remediation when `run_tests` or `integration_review` fails)
6. `integration_review` (role: `independent_reviewer`, `proof: review` across integrated tree)
7. `handoff` (role: `coordinator`, archives spec to `<collection>/archive/` such as `docs/milestones/archive/` or `extensions/commerce/docs/milestones/archive/` with `save.post: commit` and writes `docs/memories/<spec.name>.md`)

Review and deliver use a worker id distinct from the accepted builder (`independent_from: [build]`).
With `save.post: commit`, deliver creates the task commit. Do not create a second commit for the same receipt.
Copyable commands live in [the ACDD runbook](runbooks/acdd.md).

## Authoring and ACDD MCP Indexing Standards

To ensure optimal indexing, full-text search, and automated code-graph linkage
by ACDD MCP, all documentation in `docs/` must follow these rules:

### 1. Frontmatter Metadata
Every documentation file must begin with YAML frontmatter specifying `title` and
`doc_type`:

```yaml
---
title: "Document Title"
doc_type: architecture # architecture | adr | api | guide | contract | plan
---
```

- `doc_type` enables precise scoping in `search_docs`.
- Permitted `doc_type` values: `architecture`, `adr`, `api`, `guide`, `contract`, `plan`. Default is `guide`.

### 2. Sectioning and Headings
- ACDD splits markdown files into distinct searchable sections (`doc:<path>:<section_index>`) by headings (`#`, `##`, `###`).
- Each section is independently indexed in SQLite FTS (BM25 ranking).
- Keep sections focused and bounded to single architectural or operational concerns.

### 3. Code Symbol Linkage (`references_doc` / `documents`)
- Reference exact code symbols (functions, classes, methods, modules) in backticks:
  e.g. `RunRecorder`, `release_tool_receipt_reservation`, `contextunity.router.modules`.
- Identifiers must follow standard identifier characters (`[a-zA-Z_][a-zA-Z0-9_.:]*`).
- Inside backticks, name a function or method without call parentheses.
- ACDD automatically generates bidirectional graph edges:
  `doc_section -> documents -> code_node` and `code_node -> references_doc -> doc_section`.
- Linked documentation sections are surfaced automatically when inspecting symbols via `code_map_inspect`.

### 4. Architectural Invariants (`is_invariant: true`)
- Non-negotiable architectural rules, security boundaries, and lifecycle contracts must be declared inside blockquote callouts matching:
  - An alert tag (`[!IMPORTANT]`, `[!WARNING]`, or `[!NOTE]`)
  - The exact keyword `Invariant:`

```markdown
> [!IMPORTANT]
> Invariant: Service handlers must validate token scopes before dispatch.
```

- ACDD flags these sections with `is_invariant: true`, prioritizing them at the top of symbol inspections and impact analyses.

### 5. Links and References
- Check commands, paths, defaults, and public claims against live source and tests.
- Use repository-relative Markdown links (e.g. `[code-quality](architecture/code-quality.md)`).
- Keep client names, private hosts, credentials, and deployment-specific paths out of public documentation.
- Do not edit `contextunity-llm-context/` by hand.
- Keep task state in the current work record. Mark superseded decisions clearly and link the current decision.

## Verification

- Validate the workspace and milestone specifications fail-closed:
  `acdd validate`
- Inspect status and run graph:
  `acdd status`
  `acdd show --run <run>`
  `acdd roadmap <spec-id>`
- Search and verify specific sections:
  `search_docs` or `get_doc` (or `acdd_read`)
- Verify a changed page's commands and paths against current source and tests.
- Check local links and run documentation validation.
- After code and docs settle, run `scripts/collect-llm-context.sh` from the repository root and review the resulting diff.
