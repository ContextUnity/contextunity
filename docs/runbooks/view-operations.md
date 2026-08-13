# Forge dashboard and MCP operations

ContextView/Workshop are retired names. The implemented operator surface is
ContextForge.

## Minimal MCP for Codex or another local agent

```bash
contextunity local mcp
```

Use this as the MCP server command. Transport is stdio; the command owns or
reuses Brain and runs only the processes needed for Forge MCP. Its launcher
generates the scoped secret plus read and service Bearer credentials, so it
does not require local auth readiness.

## Full local environment

```bash
contextunity local up
contextunity tui
contextunity local mcp --http
```

The last form starts the separate MCP-only foreground runtime; it does not start the full local stack. It is not required for a
stdio agent-host integration.

## Standalone surfaces

```bash
python -m contextunity.forge                 # dashboard, port 8300 by default
contextunity local mcp                       # stdio MCP
contextunity local mcp --http                # HTTP MCP, port 8301 by default
contextunity-forge status
contextunity-forge traces
contextunity-forge memory
```

Use `--help` on each operational CLI command for its current filters. Do not
assume an HTTP port for the default stdio MCP transport.

## Security checks

- Stdio local MCP uses launcher-generated secret, read-Bearer, and service-Bearer
  credentials; it does not depend on local auth readiness.
- `FORGE_MCP_INSECURE=1` relaxes HTTP development startup/bind checks only;
  per-request Bearer authorization remains mandatory.
- All documentation roots stay under the launcher-validated, server-owned
  workspace.
- Brain is the only process that opens its SQLite store.
- External dashboard/MCP binds require the production security bootstrap.
