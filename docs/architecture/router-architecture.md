---
title: "ContextRouter architecture"
doc_type: architecture
---

# ContextRouter architecture

ContextRouter compiles validated manifests into tenant-scoped LangGraph
execution and exposes the Router gRPC service on port `50050` by default. Source
is under `services/router/src/contextunity/router/`. Model-pool execution
strategies and multimodal catalog invariants are canonically defined in
[ADR-0022](../adr/0022-unified-model-pools-execution-strategies-and-gateway-decomposition.md)
and [ADR-0023](../adr/0023-unified-model-catalog-multimodal-tiers-and-pool-manifest-integration.md).

> [!IMPORTANT]
> - INV-ROUTER-SERVICE-ISOLATION: [`DispatcherService`](../../services/router/src/contextunity/router/service/dispatcher_service.py), [`PlatformToolRegistry`](../../services/router/src/contextunity/router/cortex/compiler/platform_registry.py), and [`shield_scan`](../../services/router/src/contextunity/router/modules/tools/security_tools.py) interact with peer services exclusively through `contextunity.core` SDK/gRPC contracts and fail closed when a peer transport is unavailable (enforced by `ARCH-ROUTER-ISOLATION` in `.acdd/lint/rules.yaml`).
> - INV-ROUTER-CORTEX-NO-PG: Router cortex orchestration (`services/router/src/contextunity/router/cortex/**`) never imports PostgreSQL or SQLAlchemy drivers (`psycopg`, `psycopg_pool`, `asyncpg`, `sqlalchemy`); durable memory and traces are delegated to ContextBrain over gRPC.

## Key symbols and inputs/outputs

```mermaid
flowchart LR
  Callers["SDK / CLI / Worker Callers"] --> Interceptor["RouterPermissionInterceptor"]
  Interceptor --> Dispatcher["DispatcherService"]
  Dispatcher --> Compiler["cortex/compiler/* + PlatformToolRegistry"]
  Compiler --> Models["modules/models/* (Gateway / Pools)"]
  Compiler --> Peers["Brain / Worker / Shield gRPC Clients"]
  Dispatcher --> Recorder["RunRecorder (Execution Trace)"]
```

| Symbol | Role | Inputs / Outputs |
|---|---|---|
| [`DispatcherService`](../../services/router/src/contextunity/router/service/dispatcher_service.py) | Router gRPC servicer | `ContextUnit` requests -> unary `ContextUnit` responses (`RegisterManifest`, `ExecuteAgent`, `ExecuteTool`, `IntrospectRegistrations`) or streamed `ContextUnit` responses (`StreamAgent`) |
| [`RouterPermissionInterceptor`](../../services/router/src/contextunity/router/service/interceptors.py) | Router gRPC authz guard | gRPC metadata -> verified caller token context before dispatch (delegates `RegisterManifest` to handler-owned registration authority verification in `service/mixins/registration.py`) |
| [`PlatformToolRegistry`](../../services/router/src/contextunity/router/cortex/compiler/platform_registry.py) | Built-in platform tool registry | Tool name + manifest bindings -> typed Brain/Worker/Shield/generation callables |
| [`RunRecorder`](../../services/router/src/contextunity/router/modules/observability/run_recorder_port.py) | Bounded in-memory execution evidence port | Secured graph run events -> bounded in-memory `ControlEvidenceSnapshot` and, on close, one immutable `TerminalTraceSnapshot` (submitted to Brain persistence via the separate finalization path) |

## Runtime layers

| Layer | Current location | Responsibility |
|---|---|---|
| gRPC boundary | `service/` | authentication, stream/request adaptation, server lifecycle |
| manifest compiler | `cortex/compiler/` | validation, topology, node construction, prompt/config resolution |
| graph runtime | `cortex/services/`, `cortex/dispatcher.py` | graph invocation, checkpoints, dispatch |
| security/shadowing | `cortex/shadower/masking/`, `cortex/secure_node.py` | masking, scope attenuation, secure node boundary |
| platform tools | `cortex/compiler/platform_tools/` and `PlatformToolRegistry` | typed Brain, Worker, Shield, RAG, SQL, content and utility adapters |
| model registry | `modules/models/registry/` | provider/model resolution and fallback policy |
| conductor | `conductor/` | catalog, evidence, quality, selection, federated routing |
| Engram consolidation | `cortex/consolidation/` | bounded source prompt, model call, Brain-owned operation receipt |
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
3. Construct nodes through the compiler and `PlatformToolRegistry`.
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
per-tenant in-flight limits. Coalescing tracks active requests; the existing
graph-local caches remain run-scoped and authority-keyed when enabled.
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

## Engram consolidation

`RunEngramConsolidation`, `GetEngramConsolidationStatus`, and
`ExplainEngramConsolidation` accept exact Project or Tenant audiences through
the authenticated Router gRPC boundary. The caller must have a signed
`ProjectBound` identity and the requested tenant; a Project audience must also
match the caller's project. Router signs a narrower service request to Brain
for that audience and its registered producer project. Status and explanation
read Brain's typed operation receipt. Router has no receipt store.

When `memory.engram_consolidation.enabled` is true, Router starts a bounded
timer after registered projects have been restored. The timer schedules active
registered Project and Tenant scopes with deterministic operation identifiers
for each interval. Each run asks Brain for a bounded, grant-authorized source
selection, removes credential and contact data from source text, then records
the operation attempt in Brain. An empty or unusable selection is finalized as
`no_change` without invoking a model. Otherwise Router invokes the configured
model through its model gateway and submits the draft for Brain to validate and
commit. Brain remains the authority for grants, canonical engrams, and receipts;
 Router errors do not turn into a local success record.
For each Brain receipt, the timer emits a bounded Router completion log with
the same `operation_id`, receipt status, and optional `engram_id`. A failure
before a receipt emits the attempted operation ID and exception class only.
The log contains no source text, prompt, draft, or exception message. Brain's
receipt is the audit authority; background consolidation creates no Execution
Trace.
When `memory.engram_consolidation.model_id` is omitted, Router uses the C0
`models.default_llm` value. Startup checks the effective model against the C0
catalog and the configured worst-case cost limit before serving requests.

## Configuration

Router configuration lives under `core/config/`. Parsing is pure: Redis/mesh
discovery occurs only in the runtime resolve/startup path. Brain defaults to
`localhost:50051`, Worker to `localhost:50052`, and Shield to
`localhost:50054` unless configured/resolved otherwise.

Provider and model entries are resolved by `modules/models/registry/`. Additions
require configuration/model validation, adapter registration, invocation tests,
and fail-fast tests for missing credentials or unsupported capabilities.

### Operator-local CLI subscriptions

A single operator can serve text LLM calls from their own `claude`, `codex`, or
`gemini` CLI login. The transport is C0-only and off by default:

```yaml
# router.yml
models:
  cli_subscriptions:
    enabled: true
    providers: [claude, codex, gemini]
    timeout_sec: 300
```

When enabled,
[`ModelRegistry.resolve_llm_candidates`](../../services/router/src/contextunity/router/modules/models/registry/main.py)
places `claude-cli/*`, `codex-cli/*`, and `gemini-cli/*` candidates ahead of the
matching `anthropic/*`, `openai/*`, and `vertex/gemini*` API models. A call that
carries an API key, a Shield key name, or a tenant `api_keys/` capability keeps
the API candidates only, and an explicit `*-cli` key with such credentials raises
`SecurityError`.

[`require_operator_local`](../../services/router/src/contextunity/router/modules/models/llm/cli/transport.py)
admits an adapter only in local posture, on a loopback bind host, with at most
one configured tenant, outside Worker execution, and with a verified ingress
identity whenever an access token is present. Gemini additionally requires that
its system policy directory holds no `.toml` policy file and that inspecting the
path raises no unexpected error (an absent directory is accepted). Any other
posture raises `SecurityError`, so leave the transport disabled on shared
deployments.

Each turn runs as an argv subprocess in an empty temporary directory, with an
allowlisted environment and the prompt on stdin. Non-text parts raise
`ModelCapabilityError`. Quota exhaustion raises `ModelQuotaExhaustedError`,
which advances a fallback pool to its next candidate. Usage records
`billing_mode="subscription"` with token counts and no monetary cost.

A subscription attempt carries `billing_mode="subscription"` and
`cost_micros=None` through `UsageStats`, `SafeModelTelemetryRecord`,
`LangChainGateway`, and `BudgetManager` settlement. The `RunRecorder` and
`TraceUsageWire` contract is integer-only and has no billing mode, so both
recorder observers pass `0` to `RunRecorder.record_model_end`: the attempt adds
nothing to aggregate spend, and its persisted cost alone does not distinguish it
from a zero-cost API attempt. Adding `billing_mode` and an optional `cost_micros`
to that wire schema is deferred to a Core and Observability follow-up.

## Security and observability

> [!IMPORTANT]
> Invariant: Router derives tenant and authorization from verified token
> context; payload tenant hints cannot widen authority, and trace evidence does
> not expose secrets or raw sensitive payloads.

Every request derives tenant and authorization from the verified token/context;
payload tenant hints cannot widen it. Masking/encryption and pass-by-reference
middleware guard sensitive payload seams. Traces must preserve execution
identity without logging secrets or raw sensitive payloads.

## Development

```bash
contextrouter serve
uv run pytest services/router/tests
```

Manifest and API detail are documented in the protobuf contracts and live
source. Track future work in the current work record.
