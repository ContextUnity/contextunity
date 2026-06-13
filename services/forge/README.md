# ContextForge

Consolidated **Forge Mode** (observability UI) and **Lab Mode** (compiler, MCP, devtools).

Authoritative plan: [planner/plans/active/forge/H-forge-contextforge-consolidation-view-workshop-starlette-grid-view-spec.md](../../planner/plans/active/forge/H-forge-contextforge-consolidation-view-workshop-starlette-grid-view-spec.md)

## Auth (local)

```bash
contextunity local auth login
contextunity local up    # sets bearer + local HMAC verifier env for Forge
```

Standalone — see [docs/reference/operator-auth.md](../../docs/reference/operator-auth.md) and
`services/forge/.env.example`.

## Development

```bash
uv run pytest services/forge/tests -q
```

See [docs/runbooks/forge-provisioning.md](../../docs/runbooks/forge-provisioning.md).
