# ContextForge

Consolidated **Forge Mode** (observability UI) and **Lab Mode** (compiler, MCP, devtools).

Authoritative plan: [planner/plans/active/forge/H-forge-contextforge-consolidation-view-workshop-starlette-grid-view-spec.md](../../planner/plans/active/forge/H-forge-contextforge-consolidation-view-workshop-starlette-grid-view-spec.md)

## Provisioning

```bash
contextshield create-forge
# → CU_PROJECT_SECRET in forge.yaml / .env
# → CU_SHIELD_GRPC_URL for Enterprise session tokens
```

See [docs/runbooks/forge-provisioning.md](../../docs/runbooks/forge-provisioning.md).

## Development

```bash
uv run pytest services/forge/tests -q
```
