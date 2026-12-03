---
title: "Documentation authoring and ACDD indexing rules"
doc_type: guide
---

# Documentation authoring and ACDD indexing rules

Describe the current monorepository in present tense. Verify runtime claims
against live source and tests. Use this file for documentation editing rules,
plan taxonomy, and gate order. Use [README.md](README.md) to navigate the documentation.

## Plans, backlog, and milestones

`docs/roadmap.md` summarizes the incremental `0.6 → 0.14` platform release track (with `0.15+` as the backlog horizon); run `acdd roadmap` or `acdd roadmap --group-by release` for the live dependency graph.
`acdd.yaml` registers three spec collections (`milestones`, `plans`, `backlog`) for the ACDD 0.8 release line (run `acdd --version` for the installed patch):

- **Milestones (`roadmap: true`)**:
  - `docs/milestones/` (`P-`, `R-`, `B-`, `S-`, `W-`, `F-`) using `.acdd/workflows/default.yaml`.
  - Frontmatter carries `id`, `title`, `doc_type: contract`, `status`, `services` (`core`, `sdk`, `cli`, `django`, `router`, `brain`, `shield`, `worker`, `forge`), `release` (`"0.6"`..`"0.14"` or `"0.15+"`), `owners`, `depends_on`, and `invariants` (no `priority` field).
  - A milestone depends only on milestones in the same or an earlier release. Its `services` list names the owners of its task `scope` paths.
- **Operational plans (`roadmap: false`)**: `docs/plans/` holds short-lived current operational lists (such as `docs/plans/deferred-backlog.md`). Frontmatter uses a descriptive slug `id`, `title`, `doc_type: plan`, `status` (`planned`, `active`, `completed`, `cancelled`), and `services` (no `priority` or `release`). Directories `archive/` and `backlog/` are ignored by `plans`.
- **Backlog (`roadmap: false`)**: `docs/plans/backlog/<service>/` holds ideas, deferred work, research spikes, and open questions validated against `.acdd/specs/backlog.yaml` (`doc_type: backlog`, `services`, `kind: idea | deferred | research | question`, optional `priority`, `problem`, `trigger`, `depends_on`, `owners`; no `release`). Run `acdd roadmap --spec backlog` to inspect them.

Do not add unknown frontmatter keys (`area`, `project`, `repository`) or legacy statuses (`queued`, `deferred`, `idea` as `status`) — ACDD rejects unknown schema fields fail-closed.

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

ACDD defines task and run stages governed by `.acdd/workflows/default.yaml` (and `.acdd/workflows/hotfix.yaml` / `.acdd/workflows/docs_update.yaml`).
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
7. `handoff` (role: `coordinator`, archives spec to `docs/milestones/archive/` with `save.post: commit` and writes `docs/memories/<spec.name>.md`)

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

- `doc_type` enables precise scoping in `search_docs`.
- Ordinary documentation uses `architecture`, `adr`, `api`, or `guide` (default `guide`). Spec collections registered in `acdd.yaml` use their schema-governed values (`contract` for milestones, `plan` for `docs/plans/`, `backlog` for `docs/plans/backlog/`).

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
  `search_docs` or `get_doc` (or `acdd_read`)
- Verify a changed page's commands and paths against current source and tests.
- Check local links and run documentation validation.
- After code and docs settle, run `scripts/collect-llm-context.sh` from the repository root and review the resulting diff.
