---
title: "Environment variables and ports"
doc_type: guide
---

# Environment variables and ports

This page lists the environment variables operators set for ContextUnity
services, the CLI, and the SDK. Defaults come from the config models; "empty"
means the field default is an empty string or unset.

## Development setup

Use the repository's `uv` workspace. Python is pinned to `==3.13.*` in
`pyproject.toml`; the root `.mise.toml` provides Python 3.13 and `uv` for
contributors who use mise.

```bash
uv sync --all-packages
uv run contextunity local init   # config skeleton + .env with CU_PLATFORM_SECRET
uv run contextunity local up     # Brain, Router, Worker in-process, plus Forge when installed
```

Test lanes and gates live in [`TESTS.md`](../TESTS.md).

## How configuration resolves

Each service builds its config with
[`load_service_config`](../packages/core/src/contextunity/core/config/factory.py)
in this order (later wins):

1. The service config file `<service>.yml` or `<service>.toml`, found through
   `CU_<SERVICE>_CONFIG_FILE`, then `CU_CONFIG_DIR`, then the working directory,
   then `/etc/contextunity/`. Secret-like keys in config files are stripped.
2. The nearest `.env` from the working directory or a parent
   ([`load_dotenv_chain`](../packages/core/src/contextunity/core/config/env.py)).
   It never overrides a variable already set in the process environment.
3. Env mappings resolved by
   [`read_credential`](../packages/core/src/contextunity/core/config/env.py):
   `$CREDENTIALS_DIRECTORY/<lower_case_name>` (systemd `LoadCredential*`) first,
   then the upper-case environment variable.
4. `<SERVICE>_HOST` and `<SERVICE>_PORT` (for example `BRAIN_PORT`) for the gRPC
   bind address.

`contextunity local init` writes `CU_CONFIG_DIR`, `DEV_MODE=true`, and a
generated `CU_PLATFORM_SECRET` into `.env` in the current directory, and writes
`contextunity.yml` into `CU_CONFIG_DIR` (default `~/.contextunity`).

Local service databases live in owner-only (`0700`) directories under
`<config dir>/db/`: `brain.sqlite3`, `worker.sqlite3` (local Huey queue),
`forge/agents.sqlite3`, and `forge/grid_prefs.sqlite`. Explicit paths
(`CU_BRAIN_SQLITE_PATH`, `FORGE_DATA_DIR`) are used as given. Databases at the
previous default paths (`~/.contextunity/brain_local.sqlite3`,
`~/.contextunity/worker_local.sqlite3`, `~/.contextunity/forge/`) are not used
or modified; to keep old local data, stop the services and move the file to the
new path yourself.

Keep credentials in `.env` files outside version control, systemd credentials,
or Shield. Never place them in Markdown, committed YAML, or project manifests.

## Ports

| Service | Default port | Override |
| --- | --- | --- |
| Router gRPC | `50050` | `ROUTER_PORT` |
| Brain gRPC | `50051` | `BRAIN_PORT` |
| Worker gRPC | `50052` | `WORKER_PORT` |
| Shield gRPC | `50054` | `SHIELD_PORT` |
| Forge HTTP (Starlette) | `8300` | `forge.http_port` in `forge.yml` (Compose maps the host side with `FORGE_HTTP_PORT`) |
| Temporal frontend | `7233` | `TEMPORAL_HOST` (client); `TEMPORAL_PORT` (Compose host mapping) |
| Temporal UI (Compose) | `8233` | `TEMPORAL_UI_PORT` |
| PostgreSQL (Compose) | `5432` | `POSTGRES_PORT` |
| Redis (Compose) | `6379` | `REDIS_PORT` |

gRPC services bind `0.0.0.0` by default (`<SERVICE>_HOST`). Compose publishes
service and UI ports on `BIND_HOST` (default `127.0.0.1`) and always publishes
PostgreSQL, Redis, and Temporal on `127.0.0.1`.

## Shared: identity, secrets, and config paths

Read by every service through
[`SharedConfig`](../packages/core/src/contextunity/core/config/models.py) and by
the CLI.

| Variable | Default | Read by | Purpose |
| --- | --- | --- | --- |
| `CU_CONFIG_DIR` | `./.contextunity` if present, else `~/.contextunity` | Core config, CLI | Directory holding `contextunity.yml`, per-service YAML, `credentials.json`, and local service databases under `db/`. `CONTEXTUNITY_CONFIG_DIR` is a legacy alias. The CLI also accepts `--config-dir`. |
| `CU_<SERVICE>_CONFIG_FILE` | unset | Core config | Explicit config file for one service (for example `CU_BRAIN_CONFIG_FILE`). |
| `CU_PLATFORM_SECRET` | empty | All services, CLI | Platform HMAC root for no-Shield signing and local platform operator tokens. Required by `contextunity local up`. |
| `CU_PROJECT_SECRET` | empty | All services, SDK | Per-project Shield bootstrap secret; a no-Shield alias only. |
| `CU_DJANGO_MCP_BEARER` | empty | `contextunity-django` | Dedicated bearer token of the built-in verifier for the [Django MCP endpoint](../packages/django/README.md#mcp-server--httpasgi-authentication). The Django setting of the same name takes precedence. When both are empty, the built-in verifier accepts no bearer token. A configured `auth_verifier` replaces this verifier under the same request guards and does not use the variable. |
| `DEV_MODE` | `false` | All services, CLI | Developer tooling such as hot reload. Never an authentication switch. |
| `CU_MANIFEST_PATH` | empty (SDK: `contextunity.project.yaml`) | Services, SDK | Path to the project manifest. |
| `CU_SDK_RUNTIME_DIR` | `.contextunity/runtime` | SDK | Process-shared runtime files, including the executor election lock. |
| `CU_PLATFORM` | unset | All services | Platform identifier for observability. |
| `SERVICE_NAME`, `SERVICE_VERSION` | unset | All services | Observability identity overrides. |
| `LOG_LEVEL` | `INFO` | All services | `DEBUG`, `INFO`, `WARNING`, `ERROR`, or `CRITICAL`. |
| `LOG_JSON` | `false` | All services | JSON log format. |
| `GRPC_REUSE_PORT` | `false` | All services | `SO_REUSEPORT` on the gRPC server. |
| `CREDENTIALS_DIRECTORY` | set by systemd | `read_credential` | systemd credential directory checked before env vars. |

## Operator credentials (CLI)

See [operator authentication](reference/operator-auth.md) for the login flows.

| Variable | Default | Read by | Purpose |
| --- | --- | --- | --- |
| `CU_TOKEN` | unset | CLI | Bearer token for one invocation; bypasses stored profiles. Rejected by `contextunity tui`. |
| `CU_OPERATOR_PROFILE` | `local` | CLI, Core | Stored credentials profile. `CU_PROFILE` is an alias. |
| `CU_OPERATOR_CREDENTIALS` | `<CU_CONFIG_DIR>/credentials.json` | CLI, Core | Explicit credentials file. |
| `CU_FORGE_BOOTSTRAP_BEARER` | unset | Forge, CLI | Operator token for Forge background clients. `contextunity local up` sets it; Forge rejects it on a non-loopback bind. |

## Service endpoints and discovery

Read by `SharedConfig` and by
[`ProjectBootstrapConfig.from_env`](../packages/core/src/contextunity/core/sdk/config.py).

| Variable | Default | Read by | Purpose |
| --- | --- | --- | --- |
| `CU_ROUTER_GRPC_URL` | `localhost:50050` | Services, SDK, CLI | Router endpoint. |
| `CU_BRAIN_GRPC_URL` | `localhost:50051` | Services, SDK, CLI, Forge | Brain endpoint. |
| `CU_WORKER_GRPC_URL` | `localhost:50052` | Services, SDK | Worker endpoint. |
| `CU_SHIELD_GRPC_URL` | empty | Services, SDK, Forge | Shield endpoint. Empty disables Shield authority; signing falls back to HMAC with `CU_PLATFORM_SECRET`. |
| `REDIS_ENABLED` | `true` | All services | Redis connectivity for token revocation checks, discovery, registration state, and caching. |
| `REDIS_URL` | `redis://localhost:6379/0` | All services | Redis URL; `rediss://` enables TLS, `unix://` is accepted. |
| `CU_FEDERATED_DELIVERY_RESUME_WINDOW_SECONDS` | `300` | SDK | Project-side federated tool stream resume window. |
| `CU_FEDERATED_DELIVERY_MAX_CACHE_ENTRIES` | `1024` | SDK | Project-side delivery cache bound. |
| `CU_FEDERATED_DELIVERY_MAX_MESSAGE_BYTES` | `262144` | SDK | Project-side message size bound. |

## gRPC TLS

Read by `SharedConfig` and enforced by
[`tls_enabled`](../packages/core/src/contextunity/core/grpc_utils.py) and the channel and server helpers in `grpc_utils.py`. TLS is off
by default; when enabled, a service fails at startup on partial TLS settings.

| Variable | Default | Read by | Purpose |
| --- | --- | --- | --- |
| `GRPC_TLS_ENABLED` | `false` | All services, SDK | Switch gRPC channels and servers to TLS. |
| `GRPC_TLS_CA_CERT` | unset | All services, SDK | CA certificate path. Required when TLS is on. |
| `GRPC_TLS_SERVER_CERT` | unset | All services | Server certificate path. Required for a TLS server. |
| `GRPC_TLS_SERVER_KEY` | unset | All services | Server private key path. Required for a TLS server. |
| `GRPC_TLS_CLIENT_CERT` | unset | All services, SDK | Client certificate path for mTLS. Set together with the key. |
| `GRPC_TLS_CLIENT_KEY` | unset | All services, SDK | Client private key path for mTLS. Set together with the certificate. |
| `GRPC_TLS_REQUIRE_CLIENT_AUTH` | `true` | All services, SDK | Require client certificates (mTLS). Set `false` for server-only TLS. |

## Router

Read by the Router config loader in
[`core/config/main.py`](../services/router/src/contextunity/router/core/config/main.py).
Common variables:

| Variable | Default | Purpose |
| --- | --- | --- |
| `ROUTER_HOST`, `ROUTER_PORT` | `0.0.0.0`, `50050` | gRPC bind address. |
| `ROUTER_INSTANCE_NAME` | `default` | Instance name for discovery. |
| `CU_ROUTER_DEFAULT_LLM` | `openai/gpt-5.6-luna` | Default model reference. |
| `CU_ROUTER_ALLOW_GLOBAL_FALLBACK` | config default | Allow fallback to global model configuration. |
| `CU_ROUTER_CONDUCTOR_MODELS_CATALOG_PATH` | config default | Path to the `models.yml` catalog. |
| `CU_ROUTER_CONDUCTOR_CATALOG_ROOTS` | unset | Allowed roots for the catalog path. |
| `CU_ROUTER_MEMORY_AUTO_EXTRACT_ENABLED` | `false` | Router memory auto-extraction; `CU_ROUTER_MEMORY_AUTO_EXTRACT_*` tune it. |
| `CU_ROUTER_UDB_ENABLED`, `CU_ROUTER_UDB_FAULT_SPOOL_ENABLED`, `CU_ROUTER_UDB_FAULT_SPOOL_ROOT` | config default | UDB reporting and the local fault spool. |
| `CU_ROUTER_VERDICT_*` | config default | Run verdict budgets (attempts, tokens, cost, wall time). |
| `CU_ROUTER_FEDERATED_DELIVERY_*` | config default | Router-side federated stream bounds. |
| `CU_ROUTER_BRAIN_READS_*` | config default | Brain read bulkhead, coalescing, and degradation. |
| `CU_ROUTER_PII_ENCRYPTION_TTL_SEC`, `CU_ROUTER_ALLOW_PLAINTEXT_PII` | config default | PII masking store behaviour. |
| `GCS_DEFAULT_BUCKET` | empty | Default bucket for the GCS tools. |
| `VERTEX_PROJECT_ID`, `VERTEX_LOCATION`, `VERTEX_CREDENTIALS_PATH` | empty | Vertex AI provider. |

Provider credentials: `OPENAI_API_KEY`, `OPENAI_ORGANIZATION`,
`ANTHROPIC_API_KEY`, `OPENROUTER_API_KEY`, `GROQ_API_KEY`, `RUNPOD_API_KEY`,
`HF_TOKEN`, `INCEPTION_API_KEY`, `PERPLEXITY_API_KEY`, `SERPER_API_KEY`,
`GOOGLE_CSE_API_KEY`, `GOOGLE_CSE_CX`, `SUBQ_API_KEY`, `TYPESAFE_API_KEY`;
`*_BASE_URL` variants override provider endpoints, and
`LOCAL_OLLAMA_BASE_URL` / `LOCAL_VLLM_BASE_URL` point at local model servers.
The loader's `env_mappings` dict is the complete list.

## Brain

Read by the Brain config loader in
[`core/config/main.py`](../services/brain/src/contextunity/brain/core/config/main.py).

| Variable | Default | Purpose |
| --- | --- | --- |
| `BRAIN_HOST`, `BRAIN_PORT` | `0.0.0.0`, `50051` | gRPC bind address. |
| `POSTGRES_DSN` | empty | PostgreSQL DSN. Required by standalone `contextbrain serve`. |
| `POSTGRES_POOL_MIN_SIZE`, `POSTGRES_POOL_MAX_SIZE` | `2`, `10` | Connection pool bounds. |
| `POSTGRES_RLS_ENABLED` | `true` | Row-level security for tenant isolation. |
| `PGVECTOR_DIM` | embedding dimension | Must equal `CU_BRAIN_EMBEDDING_DIMENSION`. |
| `BRAIN_SCHEMA` | `brain` | PostgreSQL schema. |
| `BRAIN_INSTANCE_NAME` | `shared` | Instance name for discovery. |
| `CU_BRAIN_SQLITE_PATH` | `<config dir>/db/brain.sqlite3` | SQLite database used by `contextunity local up`. |
| `CU_BRAIN_DEBUG` | `false` | Debug mode; required for the `deterministic` embedder. |
| `CU_BRAIN_EMBEDDING_PROVIDER` | `onnx` | Embedding provider. `CU_BRAIN_EMBEDDING_PROFILE`, `_MODEL`, `_DIMENSION`, `_ENDPOINT`, `_API_KEY`, `_DEVICE`, `_MODEL_CACHE_DIR` configure it. The ONNX model cache defaults to `$XDG_CACHE_HOME/contextunity/huggingface` (`~/.cache/contextunity/huggingface` when `XDG_CACHE_HOME` is unset or relative). |
| `CU_BRAIN_EMBEDDING_ENRICHMENT_ENABLED` | `false` | Durable embedding jobs in Brain. `contextunity local up` leaves it off unless you set it. |
| `CU_BRAIN_SYNAPSES_ENABLED` | `false` | BrainSynapse RPCs. |
| `CU_BRAIN_SYNAPSES_AGING_ENABLED` | `false` | Synapse Q-value aging; also needs `CU_BRAIN_SYNAPSES_ENABLED`. No RPC or schedule starts a cycle. |
| `CU_BRAIN_SYNAPSES_AGING_STALE_AFTER_SECONDS` | `2592000` | Age since the last update before a Synapse decays (60 to 315360000). |
| `CU_BRAIN_SYNAPSES_AGING_DECAY_FACTOR` | `0.95` | Share of the distance to the neutral Q-value kept per cycle (between 0 and 1, exclusive). |
| `CU_BRAIN_SYNAPSES_AGING_NEUTRAL_Q` | `0.5` | Q-value that aging moves toward (0 to 1). |
| `CU_BRAIN_SYNAPSES_AGING_IDEMPOTENCY_WINDOW_SECONDS` | `86400` | UTC window in which a Synapse ages at most once (60 to 31536000). |
| `CU_BRAIN_SYNAPSES_AGING_MAX_CANDIDATES_PER_CYCLE` | `100` | Synapses evaluated per cycle (1 to 1000). |
| `CU_BRAIN_UDB_ENABLED` | config default | UniversalDebugBus storage and queries. |
| `CU_BRAIN_SOURCE_PURGE_ENABLED` | config default | Source purge RPCs. |
| `BRAIN_CELL_EDGES_ENABLED`, `BRAIN_ENGRAMS_ENABLED`, `BRAIN_ENGRAM_VIEW_ENABLED` | config default | CellEdge, Engram, and Engram View feature gates. |
| `HF_HUB_OFFLINE` | unset | Load ONNX models from the local cache only. |

`CU_BRAIN_READ_BULKHEAD_*`, `CU_BRAIN_SEARCH_CELLS_*`,
`CU_BRAIN_SOURCE_LIFECYCLE_*`, `CU_BRAIN_GRAPH_ENRICHMENT_*`, and
`CU_BRAIN_SYNAPSES_*` tune their subsystems; the loader's `env_mappings` dict is
the complete list.

## Worker

Read by [`load_config`](../services/worker/src/contextunity/worker/config.py).
Configuration fails when only one of the client certificate and key is set, or
when any `TEMPORAL_TLS_*` path or server name is set without
`TEMPORAL_TLS_ENABLED=true`. An unreadable certificate or key file fails the
Temporal connection with a configuration error.

| Variable | Default | Purpose |
| --- | --- | --- |
| `WORKER_HOST`, `WORKER_PORT` | `0.0.0.0`, `50052` | gRPC bind address. |
| `WORKER_ENGINE` | `temporal` | `temporal` starts Temporal pollers with the gRPC server; `huey` runs the local engine. `contextunity local init` writes `huey` into `contextunity.yml`. |
| `TEMPORAL_HOST` | `localhost:7233` | Temporal frontend (shared config). |
| `TEMPORAL_NAMESPACE` | `default` | Temporal namespace. |
| `TEMPORAL_TLS_ENABLED` | `false` | Connect to the Temporal frontend over TLS. When `false` outside local mode, the Worker logs a warning that the connection is unauthenticated. |
| `TEMPORAL_TLS_CA_CERT` | unset | PEM CA bundle path for the Temporal frontend; system roots when unset. |
| `TEMPORAL_TLS_CLIENT_CERT`, `TEMPORAL_TLS_CLIENT_KEY` | unset | PEM client certificate and key paths for Temporal mTLS. Set both or neither. |
| `TEMPORAL_TLS_SERVER_NAME` | unset | TLS server-name override for the Temporal frontend certificate. |
| `WORKER_TENANTS` | empty | Comma-separated tenants served by this Worker. |
| `WORKER_MODULES` | empty | Comma-separated extra modules that define `register_all`, loaded after `contextunity.worker.jobs`. |
| `WORKER_INSTANCE_NAME` | `default` | Instance name. |
| `WORKER_MEMORY_SYNTHESIS_ENABLED` | `false` | Memory synthesis workflow; `WORKER_MEMORY_SYNTHESIS_*` tune trigger mode (default `admin`), schedule, batch size, and observability. |
| `WORKER_EMBEDDING_ENRICHMENT_ENABLED` | `false` | Embedding enrichment schedule; `WORKER_EMBEDDING_*` tune batch size, attempts, backoff, cron, and DLQ path. |

## Shield

Read by [`load_config`](../services/shield/src/contextunity/shield/config.py).
See [Shield service](architecture/shield-service.md) for behaviour.

| Variable | Default | Purpose |
| --- | --- | --- |
| `SHIELD_HOST`, `SHIELD_PORT` | `0.0.0.0`, `50054` | gRPC bind address. |
| `SHIELD_MASTER_KEY` | empty | Root Fernet key from which Shield derives one key per encryption purpose. Validated at config load; required outside dev mode. |
| `SHIELD_SECRET_STORE_KEY_VERSION`, `SHIELD_SESSION_MATERIAL_KEY_VERSION` | `1` | Key versions of stored secrets and of project keys. Change them only with [`contextshield rotate-purpose-key`](architecture/shield-service.md#rotate-one-purpose-key). |
| `SHIELD_TRACE_ARTIFACT_KEY_VERSION` | `1` | Key version of trace artifacts. Artifacts of another version are unreadable. |
| `SHIELD_SCAN_MAX_CHARS` | `100000` | Largest accepted combined length of scanned text and context. A longer input fails with `INVALID_ARGUMENT`. |
| `SHIELD_SCAN_BLOCK_SEVERITY` | `HIGH` | Lowest finding severity that blocks a scanned request: `LOW`, `MEDIUM`, `HIGH`, or `CRITICAL`. |
| `SHIELD_MASTER_KEY_FILE` | `/data/shield/master.key` (container) | Read only by the Docker entrypoint (`infrastructure/docker/shield/entrypoint.sh`): loads the key from this file, or generates and stores one when `SHIELD_MASTER_KEY` is unset. The Python service does not read it. |
| `SHIELD_DB_PATH` | `data/shield.db` | SQLite path of the project key and secret database (relative to the working directory). |
| `SHIELD_SECRET_BACKEND` | `sqlite` | Secret store selector: `sqlite`, or `env` in dev mode only. `postgres` and `vault` are not implemented and stop the service at startup. |
| `SHIELD_SECRET_DSN` | empty | Reserved for the unimplemented `postgres` secret backend. |

## Forge

Read by [`load_config`](../services/forge/src/contextunity/forge/config.py) and
the Forge entrypoint.

| Variable | Default | Purpose |
| --- | --- | --- |
| `FORGE_HTTP_HOST` | `127.0.0.1` | HTTP bind host for every launch path (`python -m contextunity.forge` and `uvicorn contextunity.forge.app:app`). A non-loopback host requires `FORGE_HTTP_TLS_MODE` other than `off`. |
| `FORGE_HTTP_TLS_MODE` | `off` | `off` (loopback only), `native` (Forge serves TLS from the cert/key files), `proxy` (a TLS-terminating proxy fronts Forge), or `local-dev-plaintext` (explicit dev-only plaintext on a non-loopback bind). `native` and `proxy` mark session and CSRF cookies `Secure`. |
| `FORGE_HTTP_TLS_CERT_FILE` / `FORGE_HTTP_TLS_KEY_FILE` | unset | Readable PEM certificate and key; required for and only accepted with `FORGE_HTTP_TLS_MODE=native`. |
| `FORGE_SESSION_SECRET` | empty (loopback uses a built-in dev key) | Starlette session cookie signing key. Required for a non-loopback bind. |
| `FORGE_DATA_DIR` | `<config dir>/db/forge` | Runtime data directory holding `agents.sqlite3` and `grid_prefs.sqlite`. |
| `FORGE_PROJECT_ID` | `contextforge` | Shield project id. |

## Compose-only variables

The root [`docker-compose.yml`](../docker-compose.yml) and
[`.env.example`](../.env.example) also use `POSTGRES_USER`, `POSTGRES_PASSWORD`,
`POSTGRES_DB`, `REDIS_PASSWORD`, `TEMPORAL_VERSION`, `TEMPORAL_UI_VERSION`, and
`BIND_HOST` to build the PATH T stack. Services do not read them directly.

`POSTGRES_PASSWORD`, `REDIS_PASSWORD`, and `FORGE_SESSION_SECRET` have no
Compose defaults; Compose refuses to render without them. Local development
values live only in
[`infrastructure/docker/local-dev.env`](../infrastructure/docker/local-dev.env):
pass it with `docker compose --env-file infrastructure/docker/local-dev.env`, or
use `scripts/cu-docker.sh`, which loads it and rejects unsafe values. Compose
embeds passwords verbatim in connection URLs, so they use only
`[A-Za-z0-9._~-]`. Redis always requires `REDIS_PASSWORD`.

## Test-only variables

| Variable | Purpose |
| --- | --- |
| `BRAIN_TEST_DSN` | Dedicated PostgreSQL DSN for live Brain tests. |
| `CU_REQUIRE_LIVE` | Make live gates fail instead of skip when infrastructure is absent. |
| `CU_TEST_ALLOW_DOTENV` | Let pytest load local `.env` files. |

See [`TESTS.md`](../TESTS.md) and
[local/production parity](architecture/local-prod-parity.md).
