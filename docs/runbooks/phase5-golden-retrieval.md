---
title: "Phase 5 golden retrieval runbook"
doc_type: guide
---

# Phase 5 golden retrieval runbook

The Phase 5 golden path uses one exact tenant scope. It reads canonical
SearchCells and explains graph-first retrieval through the canonical Brain
surface.

## Search authorized Cells

Use `contextunity memory cells search --help` to inspect the canonical Cell
search command and its required selector options. Supply the required tenant
selector and query. Select `tenant`, `exact`, or `descendants` scope mode;
`exact` requires `--scope-path`, while `descendants` also requires
`--scope-max-depth`.

```bash
contextunity memory cells search \
  --tenant tenant-a \
  --query "deployment policy" \
  --scope-mode descendants \
  --scope-path project \
  --scope-max-depth 2 \
  --source-type documentation \
  --limit 10
```

### Search behavior and failure handling

The command forwards one bounded canonical `SearchCells` request to Brain. It
renders canonical Cells in order followed by exactly one terminal summary.
Use `--json` when automation needs the same ordered Cells and summary in JSON.
Brain verifies `brain:read` and the tenant selector against the bearer token
before use-case I/O. A rejected selector, credential, or RPC exits non-zero and
does not produce success data. A `gate_off` summary is a terminal policy result;
do not bypass it through another caller.

## Explain bounded retrieval

Use `contextunity memory retrieve --help` to inspect the canonical retrieval
options. The admitted command form requires `--explain` and never renders raw
context items, facts, or evidence references.

```bash
contextunity memory retrieve \
  --explain \
  --query "deployment policy" \
  --scope-mode exact \
  --scope-path project.release
```

### Retrieval result

Brain derives tenancy from the bearer token. The command renders the canonical
redacted explanation: a graph-first result or at most one vector fallback. An
unavailable result exits non-zero; a
degraded or `no_evidence` explanation remains distinct in the canonical output.
