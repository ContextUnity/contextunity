---
id: docs-graph-and-linter-alignment
title: ContextUnity Living Documentation, Code-Graph Linkage, and ACDD Linter Alignment
doc_type: plan
status: completed
services:
- core
- cli
- django
- brain
- router
- shield
- worker
- forge
closure:
  status: completed
  closed_at: 2026-11-29T17:34:59.445Z
  target_base: main
  target_base_commit: fa0531019a37f7a844912212bedf2d6abab5d46a
  task_receipts:
    component-readmes-and-agents:
      run_id: docs-graph-and-linte-20261129154748-2223846-1
      node_cursor: root:component-readmes-and-agents.deliver
      gate_id: deliver
      worker_id: codex-sol-6-2-high-t3r2
      claim_revision: 1
      contract_revision: 1
      candidate_tree: 77c2f793bc708b685d416f2a7dfc11bb332bf8ef
      accepted_at: 2026-11-29T16:48:21.616Z
      rollup:
        verified_invariants:
          applicable: []
          verified: []
    core-and-platform-architecture:
      run_id: docs-graph-and-linte-20261129154748-2223846-1
      node_cursor: root:core-and-platform-architecture.deliver
      gate_id: deliver
      worker_id: codex-sol-6-2-high-t1r4
      claim_revision: 1
      contract_revision: 1
      candidate_tree: 9979500c4211397b3ac48817511a1357298ade28
      accepted_at: 2026-11-29T16:20:26.094Z
      rollup:
        verified_invariants:
          applicable: []
          verified: []
    docs-standards-and-adr-invariants:
      run_id: docs-graph-and-linte-20261129154748-2223846-1
      node_cursor: root:docs-standards-and-adr-invariants.deliver
      gate_id: deliver
      worker_id: codex-sol-6-2-high-t4r3
      claim_revision: 1
      contract_revision: 1
      candidate_tree: db759b223596df55ad32bf3470a6b8b4e4f8c3c8
      accepted_at: 2026-11-29T17:01:39.688Z
      rollup:
        verified_invariants:
          applicable: []
          verified: []
    services-architecture-docs:
      run_id: docs-graph-and-linte-20261129154748-2223846-1
      node_cursor: root:services-architecture-docs.deliver
      gate_id: deliver
      worker_id: codex-sol-6-2-high-t2r4
      claim_revision: 1
      contract_revision: 1
      candidate_tree: e6008b73abf78a1de83e12d65327b00f8d84336a
      accepted_at: 2026-11-29T16:38:33.870Z
      rollup:
        verified_invariants:
          applicable: []
          verified: []
        review_summary: Delivered the independently reviewed service architecture documentation candidate.
  rollup:
    verified_invariants:
      applicable: []
      verified: []
    decisions:
    - 'SSOT Documentation & Linter Blueprint: (1) docs/architecture/*.md owns all canonical INV-* invariants (colon immediately after ID) and inline acdd-rule blocks; component READMEs (packages/*/README.md, services/*/README.md) carry YAML frontmatter (doc_type: guide), human I/O overviews, verified symbol tables, and SSOT links without duplicating INV-*: declarations. (2) .acdd/lint/zones.yaml + rules.yaml own cross-service isolation rules (ARCH-CORE-LEAF, ARCH-*-ISOLATION) and ARCH-DOCS-INTEGRITY; inline acdd-rule blocks in brain-service.md and router-architecture.md enforce sub-zone boundaries (brain_storage, router_cortex). (3) Disjoint task ownership: core-and-platform-architecture owns shared platform docs; services-architecture-docs owns the 5 service architecture docs + .acdd/lint/*; component-readmes-and-agents owns all 8 package/service READMEs; docs-standards-and-adr-invariants owns docs/AGENTS.md, ADR-0022, ADR-0023, and docs/plans/deferred-backlog.md.'
    - 'Amended SSOT Documentation & Linter Blueprint (resolving review findings on decision #1): (1) Canonical INV-*: ownership is split cleanly with zero overlap: ADR-0022 (docs/adr/0022-unified-model-pools-execution-strategies-and-gateway-decomposition.md) is the canonical owner of INV-GATEWAY-NO-RETRY-LOOPS and INV-VIRTUAL-POOL-COMPILATION; ADR-0023 (docs/adr/0023-unified-model-catalog-multimodal-tiers-and-pool-manifest-integration.md) is the canonical owner of INV-POOL-MODALITY-ENFORCEMENT and INV-FRONTIER-TIER-ISOLATION. docs/architecture/*.md may reference those 4 ADR IDs in prose/links without repeating ''INV-...:'' definitions. All new platform and service invariants are canonically owned by their respective docs/architecture/*.md pages; component READMEs never declare INV-*: definitions. (2) Verified sub-zone definitions for services-architecture-docs in .acdd/lint/zones.yaml and inline acdd-rule blocks: (a) zone ''brain_handlers'' = [''services/brain/src/contextunity/brain/service/handlers/**''] paired with inline rule INV-BRAIN-HANDLERS-NO-RAW-DB in docs/architecture/brain-service.md (forbid_dependency from zones:[brain_handlers] to external_symbols:[''psycopg'',''psycopg_pool'',''sqlite3'',''asyncpg'']) plus inline single_owner rule INV-BRAIN-STORAGE-OWNER (from zones:[brain] to external_symbols:[''psycopg'',''psycopg_pool''], owner_paths:[''services/brain/src/contextunity/brain/storage/**'']); (b) zone ''router_cortex'' = [''services/router/src/contextunity/router/cortex/**''] paired with inline rule INV-ROUTER-CORTEX-NO-PG in docs/architecture/router-architecture.md (forbid_dependency from zones:[router_cortex] to external_symbols:[''psycopg'',''psycopg_pool'',''asyncpg'',''sqlalchemy'']). Both rules were verified against live Python imports (0 violations) and every zone in zones.yaml is referenced by at least one rule.'
  metrics_summary:
    decisions_count: 2
    deferred_findings_count: 0
    failed_traces: 0
    passed_traces: 37
    task_receipts_count: 4
    tasks_cancelled: 0
    tasks_completed: 4
    tasks_total: 4
    total_claims: 46
    total_review_cycles: 4
    total_traces: 37
---

# ContextUnity Living Documentation, Code-Graph Linkage, and ACDD Linter Alignment

## Outcome and Purpose

Refactor ContextUnity platform and component documentation so every architecture page and component README serves two first-class audiences simultaneously:

1. **Human readers**: clear mental model of how the code works — abstractions, architectural decisions, component interactions, data/control flow, and exact inputs/outputs (gRPC/HTTP/CLI/SDK/config).
2. **ACDD code graph and architectural linter**: valid YAML frontmatter, focused `##`/`###` BM25 sections, verified `[`Symbol`](relative/path.py)` code claims creating bidirectional edges in `code-map.sqlite`, canonical `INV-*:` invariants (one SSOT owner per ID), and executable fenced `` ```acdd-rule `` blocks enforced by `acdd lint --categories arch,docs`.

---

## Tasks in this plan

### task: core-and-platform-architecture

```yaml
task_ref: core-and-platform-architecture
target: 'Align shared platform architecture docs (core, type boundaries, security, protocol, cell-source lifecycle, platform boundary, CLI) with dual-purpose human overview, verified symbol tables, canonical INV-*: invariants, and executable acdd-rule blocks'
scope:
- docs/architecture/index.md
- docs/architecture/core-contracts.md
- docs/architecture/type-boundaries.md
- docs/architecture/security-model.md
- docs/architecture/contextunit-protocol.md
- docs/architecture/cell-source-lifecycle.md
- docs/architecture/platform-boundary.md
- docs/architecture/cli-architecture.md
tags:
- docs
acceptance_criteria:
- GIVEN each shared platform architecture doc WHEN indexed by ACDD THEN it has valid YAML frontmatter, human-readable abstractions/inputs/outputs, verified [`Symbol`](relative/path.py) claims, and zero broken links or broken symbol claims under acdd lint --categories arch,docs.
- 'GIVEN canonical platform invariants declared in these docs WHEN scanned by acdd-index THEN each INV-*: has a unique ID, valid parser syntax (colon immediately after ID), and either a verified governing symbol link or a paired acdd-rule block.'
contract_revision: 1
status: completed
subtasks:
- subtask_ref: platform-core-contracts-and-boundaries
  title: 'Add verified symbol maps, I/O contracts, and INV-*: invariants to core-contracts, type-boundaries, contextunit-protocol, and platform-boundary'
  status: completed
  evidence: Accepted build revision 5 and independent review revision 4 bind candidate 9979500c4211397b3ac48817511a1357298ade28. Reviewed diff and indexed docs for core-contracts.md, type-boundaries.md, contextunit-protocol.md, and platform-boundary.md; verified symbol links, documented I/O contracts, canonical invariants, and the executable platform extension dependency rule. Architecture/docs lint and Markdown link checks passed.
- subtask_ref: security-lifecycle-cli-docs
  title: Align security-model, cell-source-lifecycle, cli-architecture, and architecture index with live code and ACDD indexing rules
  status: completed
  evidence: 'Accepted build revision 5 and independent review revision 4 bind candidate 9979500c4211397b3ac48817511a1357298ade28. Reviewed candidate docs security-model.md, cell-source-lifecycle.md, cli-architecture.md, and index.md with prior review evidence. Found finding #6 resolved against Shield handler pki_policy.py:28–64, Brain QueryCells tenant checks, and ADR-0017. Architecture/docs lint and Markdown link checks passed.'
receipt:
  run_id: docs-graph-and-linte-20261129154748-2223846-1
  node_cursor: root:core-and-platform-architecture.deliver
  gate_id: deliver
  worker_id: codex-sol-6-2-high-t1r4
  claim_revision: 1
  contract_revision: 1
  candidate_tree: 9979500c4211397b3ac48817511a1357298ade28
  accepted_at: 2026-11-29T16:20:26.094Z
  rollup:
    verified_invariants:
      applicable: []
      verified: []
```

### task: services-architecture-docs

```yaml
task_ref: services-architecture-docs
target: 'Refactor all five service architecture docs (Brain, Router, Shield, Worker, Forge) with component diagrams, I/O contracts, verified symbol maps, canonical INV-*: invariants, and executable acdd-rule blocks backed by .acdd/lint/zones.yaml'
scope:
- docs/architecture/brain-service.md
- docs/architecture/router-architecture.md
- docs/architecture/shield-service.md
- docs/architecture/worker-temporal.md
- docs/architecture/forge-service.md
- .acdd/lint/zones.yaml
- .acdd/lint/rules.yaml
tags:
- docs
acceptance_criteria:
- 'GIVEN each of the five service architecture docs WHEN indexed by ACDD THEN it documents responsibilities, inputs/outputs, key abstractions, verified [`Symbol`](relative/path.py) entrypoints, and canonical INV-*: invariants with zero lint errors.'
- GIVEN inline acdd-rule blocks and .acdd/lint/zones.yaml + rules.yaml WHEN running acdd lint --categories arch,docs THEN all rules compile and pass with 0 errors and 0 unused zones.
contract_revision: 1
status: completed
subtasks:
- subtask_ref: brain-and-router-architecture
  title: Refactor brain-service.md and router-architecture.md with sub-zone acdd-rule blocks and verified symbols
  status: completed
  evidence: Updated brain-service.md and router-architecture.md with brain_handlers/router_cortex zones, inline acdd-rule blocks, and verified symbols; acdd verify passed (11 rules, 0 warnings).
- subtask_ref: shield-worker-forge-architecture
  title: Refactor shield-service.md, worker-temporal.md, and forge-service.md with verified symbols and invariants
  status: completed
  evidence: 'Updated shield-service.md, worker-temporal.md, and forge-service.md with verified symbols and canonical INV-*: invariants; acdd verify passed (11 rules, 0 warnings).'
receipt:
  run_id: docs-graph-and-linte-20261129154748-2223846-1
  node_cursor: root:services-architecture-docs.deliver
  gate_id: deliver
  worker_id: codex-sol-6-2-high-t2r4
  claim_revision: 1
  contract_revision: 1
  candidate_tree: e6008b73abf78a1de83e12d65327b00f8d84336a
  accepted_at: 2026-11-29T16:38:33.870Z
  rollup:
    verified_invariants:
      applicable: []
      verified: []
    review_summary: Delivered the independently reviewed service architecture documentation candidate.
```

### task: component-readmes-and-agents

```yaml
task_ref: component-readmes-and-agents
target: 'Standardize all eight package and service READMEs with YAML frontmatter, accurate live inputs/outputs, verified [`Symbol`](relative/path.py) entrypoints, and SSOT links to docs/architecture/ without duplicating INV-*: definitions'
scope:
- packages/core/README.md
- packages/cli/README.md
- packages/django/README.md
- services/brain/README.md
- services/router/README.md
- services/shield/README.md
- services/worker/README.md
- services/forge/README.md
tags:
- docs
acceptance_criteria:
- 'GIVEN all eight package and service READMEs WHEN indexed by ACDD THEN every README starts with valid YAML frontmatter (title, doc_type: guide), links to its canonical docs/architecture/ page, references live verified [`Symbol`](relative/path.py) entrypoints, and passes acdd docs check and acdd lint --categories arch,docs with 0 errors.'
- 'GIVEN non-SSOT component READMEs WHEN scanned for invariants THEN they reference canonical architecture docs rather than duplicating INV-*: declarations.'
contract_revision: 1
status: completed
subtasks:
- subtask_ref: package-readmes
  title: Standardize packages/core, packages/cli, and packages/django READMEs
  status: completed
  evidence: Standardized packages/core, packages/cli, and packages/django READMEs with YAML frontmatter, verified symbol tables, Apache 2.0 LICENSE link, and SSOT architecture links.
- subtask_ref: service-readmes
  title: Standardize services/brain, router, shield, worker, and forge READMEs
  status: completed
  evidence: 'Standardized services/brain, router, shield, worker, and forge READMEs with YAML frontmatter, verified symbol tables, Apache 2.0 LICENSE links, and SSOT architecture links without duplicating INV-*: definitions.'
receipt:
  run_id: docs-graph-and-linte-20261129154748-2223846-1
  node_cursor: root:component-readmes-and-agents.deliver
  gate_id: deliver
  worker_id: codex-sol-6-2-high-t3r2
  claim_revision: 1
  contract_revision: 1
  candidate_tree: 77c2f793bc708b685d416f2a7dfc11bb332bf8ef
  accepted_at: 2026-11-29T16:48:21.616Z
  rollup:
    verified_invariants:
      applicable: []
      verified: []
```

### task: docs-standards-and-adr-invariants

```yaml
task_ref: docs-standards-and-adr-invariants
target: 'Update docs/AGENTS.md with exact INV-*: and acdd-rule authoring rules, normalize unindexed INV-* declarations in ADR-0022 and ADR-0023 with verified symbol links, and record the two tracked cross-service lint exclusions in docs/plans/deferred-backlog.md'
scope:
- docs/AGENTS.md
- docs/adr/0022-unified-model-pools-execution-strategies-and-gateway-decomposition.md
- docs/adr/0023-unified-model-catalog-multimodal-tiers-and-pool-manifest-integration.md
- docs/plans/deferred-backlog.md
tags:
- docs
acceptance_criteria:
- 'GIVEN docs/AGENTS.md WHEN read by authors or agents THEN it documents exact frontmatter, [`Symbol`](path) claims, INV-*: syntax (colon immediately after ID), and inline acdd-rule blocks.'
- GIVEN ADR-0022 and ADR-0023 WHEN indexed by ACDD THEN all four INV-* invariants are extracted with verified symbol links and pass acdd lint --categories arch,docs with 0 errors.
- GIVEN docs/plans/deferred-backlog.md WHEN reviewed THEN the two excluded cross-service imports (forge cost.py -> router pricing.py, router security_tools.py -> shield) are recorded as tracked deferred findings.
contract_revision: 1
status: completed
subtasks:
- subtask_ref: update-docs-agents-and-adrs
  title: 'Update docs/AGENTS.md and normalize ADR-0022/0023 INV-*: declarations'
  status: completed
  evidence: 'Updated docs/AGENTS.md with exact INV-*: and acdd-rule authoring rules and normalized all 4 INV-*: declarations in ADR-0022 and ADR-0023 with verified symbol links.'
- subtask_ref: record-lint-exclusions-in-backlog
  title: Record the two legacy cross-service lint exclusions in docs/plans/deferred-backlog.md
  status: completed
  evidence: Recorded DEF-003 (forge cost.py -> router pricing.py) and DEF-004 (router security_tools.py -> shield) in docs/plans/deferred-backlog.md.
receipt:
  run_id: docs-graph-and-linte-20261129154748-2223846-1
  node_cursor: root:docs-standards-and-adr-invariants.deliver
  gate_id: deliver
  worker_id: codex-sol-6-2-high-t4r3
  claim_revision: 1
  contract_revision: 1
  candidate_tree: db759b223596df55ad32bf3470a6b8b4e4f8c3c8
  accepted_at: 2026-11-29T17:01:39.688Z
  rollup:
    verified_invariants:
      applicable: []
      verified: []
```
