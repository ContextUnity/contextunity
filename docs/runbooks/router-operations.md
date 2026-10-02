---
title: "Router operations"
doc_type: guide
---

# Router operations

## Start

```bash
contextrouter serve
```

`serve` starts the configured gRPC service. It does not accept HTTP-style
`--host`/`--port` flags; configure the service through Router/shared config and
environment mappings.

At startup, configuration is parsed first, runtime endpoints are resolved once,
plugins are scanned from configured paths, and the gRPC server starts. A config
parse should never require Redis or another service.

## Provider/model changes

Provider and model registration is under
`services/router/src/contextunity/router/modules/models/registry/`. For a new
entry, verify:

- typed config and credential validation;
- registry resolution and capability metadata;
- production invocation through the LLM node adapter;
- missing-key and unsupported-model failures before provider network calls;
- fallback behavior and observability redaction.

## Checks

```bash
uv run pytest services/router/tests
uv run pytest services/router/tests/unit/test_config_load_no_mesh_io.py
```

For stream changes, include integration coverage for event order, terminal
errors, tenant/trace preservation, and cancellation. For manifest changes,
regenerate protobufs when needed and test invalid/missing evidence paths as well
as the happy path.
