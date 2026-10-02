---
title: "Test Failure Recovery"
doc_type: contract
---

# Test Failure Recovery

## Reproduce and classify

Stop widening when a required test fails, flakes, times out, emits an unsupported
warning, or disagrees by suite order. Reproduce the same narrow target once with
`--lf -q --tb=short`, then classify the owning failure before changing code.

## Repair evidence

For each failure, record the command, scope, current diff, observed behavior,
and the runtime or test authority that proves the repair. Do not suppress a
failure with broad mocks, retries, skipped tests, or a wider green suite. A
required failure invalidates earlier green evidence for the changed seam.

## Stale index recovery

For stale documentation or index evidence, inspect current source first, restart
the managed MCP once after a live-symbol import failure, refresh the smallest
affected documentation path, and require a ready nonzero search result before
citing the refreshed index.
