# ContextRouter architecture

ContextRouter compiles validated manifests into tenant-scoped LangGraph
execution and exposes the Router gRPC service on port `50050` by default. Source
is under `services/router/src/contextunity/router/`.

## Runtime layers

| Layer | Current location | Responsibility |
|---|---|---|
| gRPC boundary | `service/` | authentication, stream/request adaptation, server lifecycle |
| manifest compiler | `cortex/compiler/` | validation, topology, node construction, prompt/config resolution |
| graph runtime | `cortex/services/`, `cortex/dispatcher.py` | graph invocation, checkpoints, dispatch |
| security/shadowing | `cortex/shadower/masking/`, `cortex/secure_node.py` | masking, scope attenuation, secure node boundary |
| platform tools | `cortex/compiler/platform_tools/` | typed Brain, Worker, Shield, RAG, SQL, content and utility adapters |
| model registry | `modules/models/registry/` | provider/model resolution and fallback policy |
| conductor | `conductor/` | catalog, evidence, quality, selection, federated routing |
| CLI | `cli/` | `contextrouter serve` and registered commands |

Templates are under `cortex/compiler/templates/`. The manifest contract supports
the mutually exclusive graph forms defined by the current schema: inline graph,
YAML template reference, or supported builtin dispatcher mode. Reusable platform
graphs should prefer templates; inline graphs remain an implemented contract.

## Compile and execute

1. Parse and validate the manifest, including security and mutually exclusive
   graph-source rules.
2. Resolve prompts, model/tool configuration, topology, memory/trace settings,
   and runtime endpoints.
3. Construct nodes through the compiler and platform registry.
4. Execute through the secure graph boundary with tenant/token context.
5. Emit stream events/traces and persist configured checkpoints/memory through
   their service adapters.

No compiler success is sufficient without a production runtime caller. Missing
prompt evidence, invalid security configuration, unknown tools, or unresolved
models must fail before provider invocation.

## Brain-read control

The three secured DAG readers `brain_search`, `brain_memory_read`, and
`brain_synapse_query` resolve verified token authority and an immutable concrete
query before Brain I/O. Optional C0 controls under `memory.brain_reads` are
independent and default off: pure depth degradation, exact in-flight coalescing,
and a fair global/per-tenant bulkhead. Coalescing has independent global and
per-tenant in-flight limits and retains no completed process cache because Brain
does not expose a datastore consistency version; the
existing graph-local caches remain run-scoped and authority-keyed when enabled.
Only the coalesced owner consumes a bulkhead slot. Queueing and SDK execution use
one monotonic deadline, and native task cancellation removes a waiter while
preserving a shared owner until its last waiter leaves.

Controlled outcomes enter the active `RunRecorder` and terminal Execution Trace
without query text or result content. Execution outcome (`executed`, `coalesced`,
or `cache_hit`) and the degradation flag are orthogonal. Routine successful
execution does not enter UDB. Degradation, queue drop, deadline and Brain
unavailability produce one bounded linked UDB occurrence; enabling any Router
Brain-read control therefore requires Router UDB plus FaultSpool. A missing
direct UDB client falls back to FaultSpool. If neither path can durably preserve
the occurrence, the controlled caller fails with the typed
`BrainReadEvidenceUnavailableError`; gate-off callers preserve the direct
Phase-3 exception path.

Operator env keys are `CU_ROUTER_BRAIN_READS_BULKHEAD_ENABLED`,
`CU_ROUTER_BRAIN_READS_COALESCING_ENABLED`, and
`CU_ROUTER_BRAIN_READS_DEGRADATION_ENABLED`, with the bounded
`GLOBAL_LIMIT`, `PER_TENANT_LIMIT`, `DEADLINE_MS`, `MAX_QUEUE`,
`PER_TENANT_QUEUE_LIMIT`, `MAX_INFLIGHT`, `PER_TENANT_MAX_INFLIGHT`,
pressure-threshold, and max-degrade-step keys defined by `core/config/main.py`.
Invalid combinations fail config parsing. When only `MAX_INFLIGHT` is lowered,
the omitted per-tenant bound resolves to the smaller of 64 and that global
limit; an explicit per-tenant value above the global bound is rejected. A
zero-length bulkhead queue permits immediately runnable work but rejects every
request that would have to wait.

## Configuration

Router configuration lives under `core/config/`. Parsing is pure: Redis/mesh
discovery occurs only in the runtime resolve/startup path. Brain defaults to
`localhost:50051`, Worker to `localhost:50052`, and Shield to
`localhost:50054` unless configured/resolved otherwise.

Provider and model entries are resolved by `modules/models/registry/`. Additions
require configuration/model validation, adapter registration, invocation tests,
and fail-fast tests for missing credentials or unsupported capabilities.

## Security and observability

Every request derives tenant and authorization from the verified token/context;
payload tenant hints cannot widen it. Masking/encryption and pass-by-reference
middleware guard sensitive payload seams. Traces must preserve execution
identity without logging secrets or raw sensitive payloads.

## Development

```bash
contextrouter serve
uv run pytest services/router/tests
```

Manifest and API detail are documented in the current manifest reference,
protobuf contracts, and Code Map selectors. Roadmap claims belong to
`../planner/`, not this page.
