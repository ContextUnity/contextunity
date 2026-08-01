# Brain storage

Read the Brain [service instructions](../../../../AGENTS.md). `storage/`
implements Brain persistence behind `BrainStorageProtocol` across SQLite,
Postgres, portable, graph, and archive backends.

- Keep gRPC handlers on the storage protocol; backend queries and mutations
  live in their owning storage implementation.
- Apply tenant scope to every Postgres access and preserve equivalent
  authorization semantics across backends.
- Change Postgres DDL through `postgres/schema.py` and its paired migration.
- Keep archive, cell-edge, and graph operations typed through storage contracts.
- Add focused backend, migration, RLS, and parity tests under
  `services/brain/tests`.
