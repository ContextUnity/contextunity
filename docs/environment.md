---
title: "Development environment"
doc_type: guide
---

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

## Configuration and secrets

Start from checked-in `*.example` files. Keep credentials in the supported env,
credential, or vault layer; never place them in Markdown, committed YAML, shell
history examples, or generated LLM context. Service config parsing must stay
free of network discovery; endpoint resolution belongs to process startup.

Run the LLM-context collector only after source and prose have stabilized.
See [the documentation index](README.md) for generated artifacts.
