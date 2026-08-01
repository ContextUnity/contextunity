# Forge workspace

Read the Forge [service instructions](../../../../AGENTS.md). `workspace/`
provides trusted-checkout Code Map, structural search, source snapshots, and
checkpoint receipts for local MCP tools.

- Return strict, bounded result models for every public tool response.
- Query only the canonical checkout through fixed-argv local operations.
- Represent stale or pending Code Map state explicitly; refresh returns a
  durable job receipt instead of blocking a read.
- Build checkpoints from the exact changed set and report unowned paths.
- Add focused Code Map, snapshot, checkpoint, and MCP-contract tests in
  `services/forge/tests`.
