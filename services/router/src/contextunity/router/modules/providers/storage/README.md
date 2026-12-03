---
title: "Router storage providers"
doc_type: guide
---

# Router storage providers

Router storage providers implement [`BaseProvider`](../../../core/interfaces.py)
for generic read and write operations. Router does not own canonical memory:
the built-in provider delegates to the ContextBrain gRPC service.

| Provider | Registry name | Module | Purpose |
| --- | --- | --- | --- |
| [`BrainProvider`](brain.py) | `brain` | `brain.py` | Searches and upserts BrainCells through `BrainClient` with a tenant-scoped Brain service token. |
| [`GCSProvider`](gcs.py) | — | `gcs.py` | Uploads, downloads, and lists Google Cloud Storage objects for the GCS tools. |

[`ComponentFactory.create_provider`](../../../core/registry.py) resolves a
provider by name: registered dynamic factories first, then the built-in
`brain` provider. Unknown names fail with `RouterRegistryError`.

## Configuration

| Variable | Default | Read by | Purpose |
| --- | --- | --- | --- |
| `CU_BRAIN_GRPC_URL` | `localhost:50051` | Shared config (`brain_url`) | Brain gRPC endpoint used by `BrainProvider`. A database URL is rejected with `ConfigurationError`. |
| `GCS_DEFAULT_BUCKET` | empty | Router config (`router.gcs_default_bucket`) | Default bucket for the GCS tools when a call names no bucket. |

`BrainProvider.read` requires an explicit `tenant_id` filter and raises
`SecurityError` without one. Every Brain call runs with a service token scoped
to that tenant.

See [the environment reference](../../../../../../../../docs/environment.md)
for the complete variable list.
