# Development environment

Use the repository's `uv` workspace and service entrypoints. Exact dependency
groups and Python constraints are defined by `pyproject.toml` and `uv.lock`.

```bash
uv sync
uv run pytest <target>
uv run ruff check <target>
```

The full test lanes and pre-push behavior are documented in
[`TESTS.md`](../TESTS.md). Do not replace
those gates with a prose-only command list.

## Local services

```bash
contextunity local up
contextunity tui
```

`contextunity local up` starts the local platform, including the Forge
dashboard when installed.

## Agent tooling

- `lean-ctx` is the shell/search wrapper used by repository agents. Follow the
  installed skill and run `lean-ctx setup` if integration is missing; do not
  copy package-manager-specific installation guesses into project docs.
- MemPalace changed-file updates follow
  `.agents/skills/mempalace-files-changed/SKILL.md`. Use the active MCP writer
  path; do not start a second daemon or writer against the same store.

## Configuration and secrets

Start from checked-in `*.example` files. Keep credentials in the supported env,
credential, or vault layer; never place them in Markdown, committed YAML, shell
history examples, or generated LLM context. Service config parsing must stay
free of network discovery; endpoint resolution belongs to process startup.

Run documentation/API/LLM-context generators only after source and prose have
stabilized. See `docs/README.md` for generated artifacts.
