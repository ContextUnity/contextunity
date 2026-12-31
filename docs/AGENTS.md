---
title: "Documentation authoring and ACDD indexing rules"
doc_type: guide
---

# Documentation authoring and ACDD indexing rules

Describe the current monorepository in present tense. Verify runtime claims
against live source and tests. Use this file for documentation editing rules,
plan taxonomy, and gate order. Use [README.md](README.md) to navigate the documentation.

## Plans, specs, audits, and backlog

`docs/roadmap.md` summarizes the incremental `0.6 → 0.14` platform release track (with `0.15+` as the backlog horizon); run `acdd roadmap` or `acdd roadmap --group-by release` for the live dependency graph.
`acdd.yaml` registers domain spec collections (`platform`, `router`, `brain`, `shield`, `worker`, `forge`) alongside `backlog`, `audits`, `plans`, `memories`, `retrospectives`, and `legacy_milestones` (read-only historical tombstone schema) for ACDD `0.9.x` (run `acdd --version` for the installed patch):

- **Domain specs (`roadmap: true`)**:
  - `docs/specs/platform/` (`P-`), `docs/specs/router/` (`R-`), `docs/specs/brain/` (`B-`), `docs/specs/shield/` (`S-`), `docs/specs/worker/` (`W-`), and `docs/specs/forge/` (`F-`) using `.acdd/workflows/default.yaml`. See [docs/specs/AGENTS.md](specs/AGENTS.md) for the exact frontmatter and parallel-safety contract.
  - Frontmatter carries `id`, `title`, `doc_type: contract`, `status`, `services` (`core`, `sdk`, `cli`, `django`, `router`, `brain`, `shield`, `worker`, `forge`), `release` (`"0.6"`..`"0.14"` or `"0.15+"`), `owners`, `depends_on`, `guidance`, and `invariants` (optional `supersedes`, `acceptance_criteria`, `required_skills`; task items accept integer `max_net_loc`).
  - A spec depends only on specs in the same or an earlier release. Its `owners` list covers every task `scope` path (`0` `SCOPE_OUTSIDE_OWNERS` warnings).
- **Audits (`roadmap: false`)**: `docs/specs/audit/AUD-NNN-*.md` holds structured codebase audit findings validated against `.acdd/specs/audit.yaml` (`finding_id`, `category`, `severity`, `owner_spec`, `owner_task`, `affected_paths`, `locations`, `summary`, `remediation`, and mandatory `lint_guard`). Open cross-domain defects live in [AUD-001](specs/audit/AUD-001-platform-deferred-defects.md).
- **Backlog (`roadmap: false`)**: `docs/specs/backlog/<service>/` holds ideas, deferred designs, research spikes, and open questions validated against `.acdd/specs/backlog.yaml` (`doc_type: backlog`, `services`, `kind: idea | deferred | research | question`, optional `priority`, `problem`, `trigger`, `depends_on`, `owners`; no `release`). Run `acdd roadmap --spec backlog` to inspect them.
- **Operational plans (`roadmap: false`)**: `docs/plans/` holds short-lived operational notes (such as [platform-cli-local-topology-summary.md](plans/platform-cli-local-topology-summary.md)).
- **Memories & retrospectives (`roadmap: false`)**: Git-tracked consolidated domain memory specs live in `docs/memories/<domain>.md` (`base: memory`); gitignored raw per-run retrospectives (`RETRO-NNN`, `.acdd/specs/retrospective.yaml`) live in `docs/memories/.retro/<workflow>/<spec_id>.md`.

Do not add unknown frontmatter keys (`area`, `project`, `repository`) or legacy statuses (`queued`, `deferred`, `idea` as `status`) — ACDD rejects unknown schema fields fail-closed.

Out-of-scope defects and architectural findings are tracked in `docs/specs/audit/AUD-*.md` (authored via `.acdd/workflows/audit.yaml` or recorded in [AUD-001](specs/audit/AUD-001-platform-deferred-defects.md)):
- **Before admission**: Spec authors and `blueprint_synthesis` inspect `docs/specs/audit/AUD-*.md` for open findings matching `owner_spec` or overlapping `affected_paths`.
- **On verification**: `integration_review` verifies live fixes and `0` violations on backing `lint_guard.rules`.
- **On closure**: `handoff` flips verified findings to `status: completed` with `verified_in`, archiving an `AUD-*.md` file to `docs/specs/audit/archive/` once all its findings are closed.

Admit a plan by writing a milestone that names the plan and carries its commitments as tasks.
Keep one to five tasks in a milestone. Each task is one production seam with real paths in `scope`.
Name a milestone `PREFIX-NNN-slug.md`. The prefix is the owner. The number distinguishes slices of that owner.
Put the same prefix and number in frontmatter `id` (`P-001`).
Intra-spec dependencies use bare `<task-ref>`. Cross-milestone dependencies use `<milestone-id>:<task-ref>`.

The number has the form `x0x`. The hundreds digit is the sub-layer. The tens digit stays `0`. The units digit is the next slice in that sub-layer: `001`, `002`, then `101` for the next sub-layer.
Do not step by tens (`010`, `020`).

| Prefix | Band | Layer |
| --- | --- | --- |
| `P-` | `P-00x` | Core types, token identity and verification, trace-artifact identity, and the NeuroPath/TaskDagPlan vocabulary |
| | `P-10x` | Shared CLI diagnostics, credentials, and isolation |
| | `P-20x` | SDK packaging, UI protocols, and the Django client |
| | `P-30x` | Platform verification, deployment infrastructure, and release gates |
| `R-` | `R-00x` | Project manifest router domains, registration, and toolkit identity |
| | `R-10x` | Classification contracts, router-owned execution, and Router runtime hardening |
| | `R-20x` | Graph execution, channel transports, and coding handles |
| | `R-30x` | RouterArchitect planning and immune memory recall |
| | `R-40x` | Token economics and reconciliation |
| | `R-50x` | ContextProjection, TOON routing, and compression analytics |
| `B-` | `B-00x` | Scope paths, CellEdges, BrainEngram, Engram View, and Brain storage/handler hardening |
| | `B-10x` | Headless Lab kernel and the `_doc` indexer |
| | `B-20x` | Governed lifecycle, ProblemThread, Memory Linter, and ContextRank |
| | `B-30x` | ContextSnapshot backup and restore proof |
| | `B-40x` | Engram path-scope RLS |
| | `B-50x` | ContextSeed packages, Ecosystem Registry, and storage migration |
| `S-` | `S-00x` | Vault, signer, secrets, and Shield service hardening |
| | `S-10x` | Effect authorization, encrypted offload, admin CLI, and OTLP audit |
| | `S-20x` | Envelope KEK rotation / shadow swap, Constitution, and evidence query |
| | `S-30x` | Tenant lifecycle and retirement authority, including Worker orchestration and Brain erasure |
| `W-` | `W-00x` | Execution kernel, Huey, Temporal, cron, and Worker runtime hardening |
| | `W-10x` | Strongman and Sandman |
| | `W-20x` | TestMan, Auditor, and autonomous candidate pipeline |
| `F-` | `F-00x` | Forge web hardening, legacy cleanup, and bounded Brain/UDB/Lineage evidence views |
| | `F-10x` | ForgeLibrarian documentation drift detection |
| | `F-20x` | Security/Worker views, Review Queues, supervised Lab Mode, and HITL policy sync |

Service CLI and SDK surfaces belong to that service's band. `P-10x` and `P-20x` are the shared platform tools.
Extension repositories keep their own taxonomies in their own `docs/AGENTS.md`: Commerce (`EC-`) in `contextunity-ext-commerce`, Knowledge Base (`BS-`) in `contextunity-ext-kb`.

Set `status` to `planned` until the first accepted claim. ACDD then advances the milestone into active execution.
Record `depends_on` as milestone ids or task coordinates. Put the same prerequisite on each blocked task's `depends_on`.

## Gates

ACDD defines task and run stages governed by `.acdd/workflows/default.yaml` (plus `audit.yaml`, `hotfix.yaml`, `memory_optimize.yaml`, `debloat.yaml`, and `docs_update.yaml`).
`acdd_claim` / `acdd claim` returns `ClaimResp.contract` and `ClaimResp.guidance` for the claimed gate. Follow that guidance.

| Task Gate | Role | Proof |
| --- | --- | --- |
| `build` | `builder` | `proof: command` executing `build_check` plus 6-category `lint.lint` (`arch, syntax, docs, duplicates, dead_tails, cycles`) with compiling, passing seam tests (`code.seam`, `exit_code == 0`) |
| `arch_review` | `arch_reviewer` | `proof: review` over architecture, boundaries, single owners, typed seams, and ADR compliance (delta-only fast-pass on `rev > 1`) |
| `impl_review` | `impl_reviewer` | `proof: review` over implementation correctness (`paths`, `claims`, `concurrency`), routing small local fixes via `minor_defect -> quick_fix` or larger defects to `build` |
| `quick_fix` | `builder` | bounded local fix (`<= 200` changed lines, no new files) after `minor_defect` |
| `deliver` | `deliverer` | delivery commit/snapshot and durable task receipt (`save.immutable: true`, `save.post: commit`) |
| `rearchitect` | `architect` | architectural recovery after `architectural_drift` (`fail_drift`), recording decision on `acdd_blackboard` before routing to `build` |

Run stages encompass:
1. `blueprint_synthesis.synthesize` (role: `architect`, `proof: blueprint`)
2. `blueprint_synthesis.review` (role: `blueprint_reviewer`, `proof: review`)
3. `tasks` (the task gates above, `max_concurrency: 4`)
4. `reconcile` (pre-verification doc, lint rule-gap, instruction-sufficiency, and audit-readiness check via `reconcile_check`)
5. `run_tests` (executes `verify_all`: `python3 scripts/test_gate.py pre-push`; routes to `polish` on failure)
6. `polish` / `quick_polish` (role: `builder`, scoped remediation when `run_tests` or `integration_review` fails)
7. `integration_review` (role: `integration_reviewer`, `proof: review` across integrated tree and audit finding closure)
8. `handoff` (role: `coordinator`, flips verified `AUD-*.md` findings, writes validated `RETRO-*` to gitignored `<primary_root>/docs/memories/.retro/<workflow>/<spec_id>.md`, and archives completed spec into `docs/specs/<domain>/archive/`)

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
doc_type: architecture # ordinary docs: architecture | adr | api | guide; spec collections: contract | plan | backlog
---
```

- `doc_type` enables precise scoping in `acdd_search(scope="docs")`.
- Ordinary documentation uses `architecture`, `adr`, `api`, or `guide` (default `guide`). Spec collections registered in `acdd.yaml` use their schema-governed values (`contract` for domain specs in `docs/specs/<domain>/`, `plan` for `docs/plans/`, `backlog` for `docs/specs/backlog/`).

### 2. Sectioning and Headings
- ACDD splits markdown files into distinct searchable sections (`doc:<path>:<section_index>`) by headings (`#`, `##`, `###`).
- Each section is independently indexed in SQLite FTS (BM25 ranking).
- Keep sections focused and bounded to single architectural or operational concerns.

### 3. Code Symbol Linkage (`references_doc` / `documents`)
- Reference exact indexed code declarations with relative file links so ACDD resolves a unique symbol claim:
  e.g. `` [`ServiceConfig`](../packages/core/src/contextunity/core/config/models.py) `` or `` [`load_service_config`](../packages/core/src/contextunity/core/config/factory.py) ``.
- Identifiers must follow standard identifier characters (`[a-zA-Z_][a-zA-Z0-9_.:]*`) without call parentheses.
- When a file contains multiple declarations sharing the same bare name, link a unique governing method or symbol instead of an ambiguous bare name, and verify via `get_doc(path_or_id=..., include_candidates=true)`.
- ACDD automatically generates bidirectional graph edges (`doc_section -> documents -> code_node` and `code_node -> references_doc -> doc_section`) surfaced by `code_map_inspect` and `code_map_explain`.

### 4. Architectural Invariants (`INV-*:`) and Lint Rule Binding
- Non-negotiable architectural rules, security boundaries, and lifecycle contracts must be declared in their single canonical owner document (`docs/architecture/*.md` or `docs/adr/*.md`) inside a GitHub alert callout (`[!IMPORTANT]`, `[!WARNING]`, or `[!NOTE]`) or invariant list using the exact `INV-*:` syntax (**colon immediately after the ID**, with no parentheses or backticks before `:`):

```markdown
> [!IMPORTANT]
> - INV-EXAMPLE-RULE: Concise normative rule naming its governing [`Symbol`](../path/to/file.py).
```

- Every canonical `INV-*:` must either link a verified governing symbol (creating a `governs` edge) or pair with a lint rule carrying `invariant: INV-...` in `.acdd/lint/rules.yaml`. Unlinked invariants fail `docs.orphan_invariant`; duplicate non-contract `INV-*:` definitions fail `docs.duplicate_invariant`.
- Wrap illustrative `INV-*:` examples inside fenced code blocks so the scanner ignores them.
- Component `README.md` files (`packages/*/README.md`, `services/*/README.md`) carry `doc_type: guide` frontmatter, verified symbol entrypoint tables, and links to their canonical `docs/architecture/*.md` page without duplicating `INV-*:` definitions.
- All static architectural boundaries and `doc_integrity` checks live centrally in `.acdd/lint/zones.yaml` and `.acdd/lint/rules.yaml`; verify with `acdd lint --categories arch,docs` and `acdd docs check`.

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
  `acdd_search(scope="docs")` or `get_doc` (or `acdd_read`)
- Verify a changed page's commands and paths against current source and tests.
- Check local links and run documentation validation.
- After code and docs settle, run `scripts/collect-llm-context.sh` from the repository root and review the resulting diff.
