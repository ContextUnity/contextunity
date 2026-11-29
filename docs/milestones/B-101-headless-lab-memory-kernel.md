---
id: B-101
title: "Headless Lab Read-Only Memory Kernel and Blueprint Indexing"
doc_type: contract
status: planned
services:
  - brain
  - router
  - cli
  - core
release: "0.8"
owners:
  - packages/core/src/contextunity/core/sdk/headless_lab.py
  - services/brain/src/contextunity/brain/headless_lab/
  - services/router/src/contextunity/router/headless_lab/
  - packages/cli/src/contextunity/cli/commands/lab.py
  - services/forge/src/contextunity/forge/mcp_lab/
depends_on:
  - B-001
invariants:
  - "INV-HEADLESS-LAB-READONLY: Headless Lab memory kernel indexes allowlisted blueprints exclusively into _doc BrainCells and answers source-linked architecture queries without proposing patches, writing production state, or accessing DB/secrets directly."
  - "INV-HEADLESS-LAB-CONFINED: Path escape, symlink traversal outside allowlisted roots, oversized/binary files, secret-like content, caller-supplied tenant overrides, and unknown lab:// resource schemes fail closed."
  - "INV-HEADLESS-LAB-DEFAULT-OFF: router.yml lab.headless.enabled defaults to false; gate-off rejects indexing and queries with zero writes."
---

# Headless Lab Read-Only Memory Kernel and Blueprint Indexing

## Outcome and Purpose

Deliver the read-only Headless Lab memory kernel (`CU-390`) that indexes allowlisted architecture docs, rules, and runbooks into `_doc` BrainCells (`scope_path = system.blueprints...`) and exposes contract-equivalent CLI (`lab index-blueprints`, `lab ask`) and MCP (`lab://blueprints|experience|negative|engram|step0`) surfaces consumed by `RouterArchitect` (`R-301`) and Forge Lab (`0.12`).

---

## Tasks in this milestone

### task: headless-lab-application-service-and-blueprint-indexer

```yaml
task_ref: headless-lab-application-service-and-blueprint-indexer
target: "Implement default-off Headless Lab read-only memory application service, confined blueprint indexer into _doc, and lab:// resource resolver"
contract_revision: 1
depends_on:
  - B-001
tags: [default]
scope:
  - packages/core/src/contextunity/core/sdk/headless_lab.py
  - services/brain/src/contextunity/brain/headless_lab/
  - services/router/src/contextunity/router/headless_lab/
  - services/router/tests/test_headless_lab.py
  - services/brain/tests/test_headless_lab.py
status: planned
invariants:
  - "INV-HEADLESS-LAB-READONLY"
  - "INV-HEADLESS-LAB-CONFINED"
  - "INV-HEADLESS-LAB-DEFAULT-OFF"
acceptance_criteria:
  - "GIVEN lab.headless.enabled=true and allowlisted blueprint roots WHEN indexing and querying run THEN docs index into _doc BrainCells with verified scope_path and lab ask returns source-linked Graph-First answers with Execution Trace evidence."
  - "GIVEN symlink escape, secret-like content, unknown lab:// scheme, or gate-off posture WHEN invoked THEN the service fails closed with zero writes."
subtasks:
  - subtask_ref: confined-blueprint-indexer
    title: "Add root-confined, symlink-safe, secret-checked blueprint indexer targeting _doc BrainCells"
  - subtask_ref: lab-resource-resolver-and-qa
    title: "Add lab://blueprints|experience|negative|engram|step0 resolver and Graph-First architecture Q&A service"
```

### task: headless-lab-cli-and-mcp-parity

```yaml
task_ref: headless-lab-cli-and-mcp-parity
target: "Expose contract-equivalent CLI (lab index-blueprints, lab ask) and bounded MCP surfaces over Headless Lab service"
contract_revision: 1
depends_on:
  - headless-lab-application-service-and-blueprint-indexer
tags: [default]
scope:
  - packages/cli/src/contextunity/cli/commands/lab.py
  - services/forge/src/contextunity/forge/mcp_lab/
  - packages/cli/tests/test_headless_lab_cli.py
  - services/forge/tests/test_headless_lab_mcp.py
status: planned
invariants:
  - "INV-HEADLESS-LAB-READONLY"
  - "INV-HEADLESS-LAB-CONFINED"
acceptance_criteria:
  - "GIVEN equivalent CLI and MCP index/ask requests WHEN executed THEN both paths enforce identical auth, gate-off, and fail-closed rejection behavior with zero proposal or mutation capabilities."
subtasks:
  - subtask_ref: cli-lab-index-and-ask
    title: "Add contextunity lab index-blueprints and lab ask commands"
  - subtask_ref: mcp-lab-read-parity-tests
    title: "Expose bounded MCP read tools/resources and add CLI/MCP contract parity tests"
```
