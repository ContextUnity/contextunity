---
title: ContextForge dashboard operations
doc_type: guide
---

# ContextForge dashboard operations

## Local startup

ContextForge provides the operator dashboard and operational CLI. Start the
local platform with `contextunity local up`, then use `contextunity tui`
for the local operations view.

## Direct Forge commands

To start Forge directly:

```bash
python -m contextunity.forge
contextunity-forge status
contextunity-forge traces
contextunity-forge memory
```

Add `--json` to an operational command to get raw JSON on stdout for scripts.

## Login is rejected

`/login/` shows `Access token is required.` for blank input and
`Invalid or insufficient access token.` for every other rejected token. For a
rejected token, check in this order:

1. The token is unexpired, has an expiry, and carries `admin:read`.
2. Redis is reachable. With Redis enabled but down, Forge treats a revocable
   token as revoked and logs the failed check.
3. The token is not revoked. Mint a new one as described in
   [operator authentication](../reference/operator-auth.md).

## Service boundary

The dashboard binds `127.0.0.1:8300` by default. Use `--help` on each
operational CLI command for current filters. Forge uses Brain gRPC clients;
Brain alone opens its database.
