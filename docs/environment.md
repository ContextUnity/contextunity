# Development environment

Use the repository's `uv` workspace and service entrypoints. Exact dependency
groups and Python constraints are defined by `pyproject.toml` and `uv.lock`.

```bash
uv sync
uv run pytest <target>
uv run ruff check <target>
```

The full test lanes and pre-push behavior are documented in
`.agents/skills/contextunity-acdd/references/testing.md` and `scripts/hooks/README.md`. Do not replace
those gates with a prose-only command list.

## Local services

```bash
contextunity local up
contextunity tui
contextunity local mcp
```

The dedicated MCP command is the minimal Brain + Forge MCP stdio path.
`contextunity local mcp --http` is the equivalent MCP-only foreground supervisor
for loopback HTTP; plain `contextunity local up` starts the normal full local
platform. Authenticate with the CLI's local auth flow before using authenticated
MCP tools.

## Agent tooling

- `lean-ctx` is the shell/search wrapper used by repository agents. Follow the
  installed skill and run `lean-ctx setup` if integration is missing; do not
  copy package-manager-specific installation guesses into project docs.
- Forge MCP/CLI development follows
  `.agents/skills/forge-mcp-development/SKILL.md`.
- MemPalace changed-file updates follow
  `.agents/skills/mempalace-files-changed/SKILL.md`. Use the active MCP writer
  path; do not start a second daemon or writer against the same store.
- Architecture queries follow
  `.agents/skills/contextunity-code-map/SKILL.md`.

## Configuration and secrets

Start from checked-in `*.example` files. Keep credentials in the supported env,
credential, or vault layer; never place them in Markdown, committed YAML, shell
history examples, or generated LLM context. Service config parsing must stay
free of network discovery; endpoint resolution belongs to process startup.

Run documentation/API/LLM-context generators only after source and prose have
stabilized. See `docs/README.md` for generated artifacts.
