---
title: "Mutation testing runbook"
doc_type: guide
---

# Mutation testing runbook

## Scope

Mutation testing is a targeted confidence tool, not an unconditional gate for
every service and every change. The required lanes are defined by
[`TESTS.md`](../../TESTS.md) and the pre-push hook.

## Run changed-code mutants

The repository provides `scripts/gremlins-changed.sh` for supported changed-code
runs. Inspect its options and installed `pytest-gremlins` version before copying
flags from external examples:

```bash
scripts/gremlins-changed.sh
```

## Review surviving mutants

Use mutation testing for high-risk policy, security, boundary, and branching
logic where ordinary coverage can pass without proving assertions are strong.
Classify surviving mutants individually: add a test for observable behavior or
document why the mutation is equivalent. Import/runtime errors are not
automatically equivalent and require review.

Do not publish fixed runtime estimates or cache-speed claims; they vary with the
selected source, tests, plugin version, and host.
