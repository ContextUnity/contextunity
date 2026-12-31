---
id: P-311
title: "Core Runtime Drain, SDK Election Failover, Discovery Hygiene, Packaging Floors, and Core Test Matrices"
spec: contract
doc_type: contract
status: planned
services:
  - core
release: "0.6"
depends_on:
  - P-001
  - P-003
  - P-101
  - P-309
guidance:
  hitl: pro
owners:
  - packages/core/pyproject.toml
  - packages/core/src/contextunity/core/grpc_utils.py
  - packages/core/src/contextunity/core/concurrency.py
  - packages/core/src/contextunity/core/discovery/
  - packages/core/src/contextunity/core/service_health/reader.py
  - packages/core/src/contextunity/core/security/fetch.py
  - packages/core/src/contextunity/core/sdk/bootstrap/
  - packages/core/src/contextunity/core/sdk/client.py
  - packages/core/src/contextunity/core/sdk/identity.py
  - packages/core/tests/
invariants:
  - "INV-CORE-CANCEL-SAFE-LIFECYCLE: Cancelling a running gRPC server wait or health refresh drains and cancels all owned tasks, probes, and shutdown handles before propagating cancellation."
  - "INV-CORE-SDK-PROJECT-ISOLATION-AND-FAILOVER: Multi-project SDK bootstrap never shares mutable process-global worker bindings or latches failed startup as success, fails fast on terminal Worker schedule errors without blocking the tool stream, and maintains standby executor failover per ADR-0020 §2."
  - "INV-CORE-PACKAGING-HONESTY: packages/core/pyproject.toml declares runtime dependency minima matching generated gRPC/protobuf stubs and Core runtime modules import no undeclared third-party httpx library."
  - "INV-TEST-CANONICAL-FIXTURES: Core unit suites reuse contextunity.core.testing builders and parametrized matrices without duplicate ad-hoc fakes (folded from retired P-307)."
acceptance_criteria:
  - "AC-1: GIVEN gRPC server cancellation during stop_event.wait(), FairAsyncBulkhead with tenant A queued and a free global slot for tenant B, or cancelled ServiceHealthReader.read() WHEN executed THEN server.stop() and signal/heartbeat teardown always run, tenant B acquires the free slot, and cancelled health probes are cancelled/awaited with zero orphaned tasks (AUD-002 U2-029, U2-047, U2-048)."
  - "AC-2: GIVEN Redis service discovery and heartbeat refresh WHEN scanning keys or recovering from TTL expiry THEN discovery uses cursor-bounded SCAN (0 hits on AUDIT-PERF-NO-REDIS-KEYS-COMMAND; closes Core side of cross-package U2-037) and heartbeat distinguishes expiry from foreign ownership (AUD-002 U2-044)."
  - "AC-3: GIVEN two eligible host workers, interleaved multi-project bootstraps, failed standalone bootstrap under graceful_fallback=True, or terminal Worker schedule rejection WHEN exercised THEN standby workers autonomously take over on owner exit (ADR-0020 §2; AUD-002 U2-034), each loop uses its own WorkerBindingsBundle (0 hits on AUDIT-SDK-BOOTSTRAP-NO-GLOBAL-WORKER-BINDINGS), failed bootstrap does not latch _is_bootstrapped=True, and terminal schedule errors do not stall the federated tool stream indefinitely (Core side of cross-package U2-057, U2-103)."
  - "AC-4: GIVEN packages/core/pyproject.toml, service_health/reader.py, security/fetch.py, and packages/core/tests/ WHEN validated THEN grpcio/protobuf minimum versions match generated stubs (AUD-002 U2-067), httpx is removed from Core runtime modules in favor of stdlib transport (0 hits on AUDIT-ARCH-CORE-NO-UNDECLARED-HTTPX; Core side of cross-package U2-100), and Core unit suites consolidate duplicate mocks/payloads onto contextunity.core.testing and parametrized matrices (folded P-307 Core slice)."
required_skills:
  - acdd
  - contract-planning
  - test-suite-rules
  - code-quality
---

# P-311: Core Runtime Drain, SDK Election Failover, Discovery Hygiene, Packaging Floors, and Core Test Matrices

## Outcome and Purpose

Close six Core-owned `AUD-002` active findings (`U2-029`, `U2-034`, `U2-044`, `U2-047`, `U2-048`,
`U2-067`), address the Core side of four cross-package `AUD-002` findings (`U2-037`, `U2-057`,
`U2-100`, `U2-103`, which stay `planned` in `AUD-002` until sibling service callers are verified),
and absorb the Core unit test factory/matrix consolidation slice from retired `P-307` in one
cohesive Wave-3 Core milestone sequenced cleanly after `P-001`, `P-003`, `P-101`, and `P-309`.

## Quantified Baseline and Target

- Live audit lint hits in `packages/core`: `AUDIT-PERF-NO-REDIS-KEYS-COMMAND` (`2` -> `0`),
  `AUDIT-SDK-BOOTSTRAP-NO-GLOBAL-WORKER-BINDINGS` (`2` -> `0`), `AUDIT-ARCH-CORE-NO-UNDECLARED-HTTPX` (`13` -> `0`),
  `AUDIT-CONC-NO-SUPPRESS-CANCELLED-ERROR` in `grpc_utils.py` (`1` -> `0`).
- Open `AUD-002` findings closed in `packages/core`: **6 active** (`U2-029`, `U2-034`, `U2-044`,
  `U2-047`, `U2-048`, `U2-067`) + Core-side remediation of **4 cross-package findings** (`U2-037`,
  `U2-057`, `U2-100`, `U2-103`).
- `packages/core/tests/` consolidated onto shared `contextunity.core.testing` builders and
  `@pytest.mark.parametrize` matrices with zero lost edge cases (closing `P-307` Core work).

## Governing Decisions

| Decision | Constraint for this specification |
| --- | --- |
| Sequenced after `P-001`, `P-003`, `P-101`, `P-309` | Eliminates all `packages/core/` scope overlap across Waves 0–3 (`parallel-safe` alongside `R-104`). |
| Disjoint root-task test scopes | The three root tasks target dedicated test files; broad `packages/core/tests/` is held exclusively by the final task so sibling tasks have zero same-wave overlap. |
| Remove `httpx` from Core runtime | Replace `httpx` in `service_health/reader.py` and `security/fetch.py` with stdlib transport (never declaring `httpx` as a Core base dependency), guaranteeing `0` hits on `AUDIT-ARCH-CORE-NO-UNDECLARED-HTTPX`. |
| `uv.lock` protected-path approval | Raising `grpcio`/`protobuf` floors in `packages/core/pyproject.toml` may require updating `uv.lock` (a protected path); request explicit supervisor/operator approval during `blueprint_synthesis` if lockfile metadata changes. |
| ADR-0020 §2 failover fidelity | Standby runtimes maintain cancellation-bound lock contention until acquisition or shutdown so owner death triggers autonomous takeover without manual re-bootstrap. |

---

## Tasks in this specification

### task: core-grpc-drain-bulkhead-and-health-probes

```yaml
task_ref: core-grpc-drain-bulkhead-and-health-probes
target: "Make grpc_utils stop_event wait cancellation-safe (always running server.stop and teardown), fix FairAsyncBulkhead free-slot rejection when another tenant fills max_queue, and cancel/gather owned probes in ServiceHealthReader on timeout/cancellation (AUD-002 U2-029, U2-047, U2-048)"
contract_revision: 1
max_net_loc: 380
depends_on: []
tags: [default]
scope:
  - packages/core/src/contextunity/core/grpc_utils.py
  - packages/core/src/contextunity/core/concurrency.py
  - packages/core/src/contextunity/core/service_health/reader.py
  - packages/core/tests/test_grpc_drain_bulkhead_health.py
status: planned
invariants:
  - "INV-CORE-CANCEL-SAFE-LIFECYCLE"
acceptance_criteria:
  - "GIVEN cancelled serve() wait, contended bulkhead with free global slot, or cancelled health refresh WHEN exercised THEN server.stop and teardown execute, free global slot is admitted, and zero orphaned probe tasks survive."
```

### task: core-discovery-scan-and-heartbeat-reclaim

```yaml
task_ref: core-discovery-scan-and-heartbeat-reclaim
target: "Replace blocking Redis .keys(pattern) with cursor-bounded SCAN across discovery clients (Core side of cross-package U2-037) and distinguish expired registration keys from foreign runtime ownership during heartbeat refresh (AUD-002 U2-044)"
contract_revision: 1
max_net_loc: 320
depends_on: []
tags: [default]
scope:
  - packages/core/src/contextunity/core/discovery/
  - packages/core/tests/test_discovery_scan_heartbeat.py
status: planned
invariants:
  - "INV-CORE-CANCEL-SAFE-LIFECYCLE"
acceptance_criteria:
  - "GIVEN Redis discovery listing and transient key expiry during heartbeat WHEN exercised THEN cursor-bounded SCAN is used (0 hits on AUDIT-PERF-NO-REDIS-KEYS-COMMAND) and expired keys reclaim cleanly while genuine foreign ownership still fences."
```

### task: core-sdk-election-failover-and-bootstrap-isolation

```yaml
task_ref: core-sdk-election-failover-and-bootstrap-isolation
target: "Pass project-scoped WorkerBindingsBundle into SDK bootstrap loops, latch _is_bootstrapped only on confirmed startup, distinguish terminal vs transient Worker schedule rejections, and keep standby runtimes contesting executor lease for ADR-0020 §2 failover (AUD-002 U2-034; Core side of cross-package U2-057, U2-103)"
contract_revision: 1
max_net_loc: 420
depends_on: []
tags: [default]
scope:
  - packages/core/src/contextunity/core/sdk/bootstrap/
  - packages/core/src/contextunity/core/sdk/client.py
  - packages/core/src/contextunity/core/sdk/identity.py
  - packages/core/tests/sdk/test_election.py
  - packages/core/tests/sdk/test_election_failover_bootstrap.py
status: planned
invariants:
  - "INV-CORE-SDK-PROJECT-ISOLATION-AND-FAILOVER"
acceptance_criteria:
  - "GIVEN interleaved multi-project bootstraps, missing-then-valid manifest, terminal Worker rejection, and winner-process exit with a pre-existing standby WHEN tested THEN bindings never leak across projects (0 hits on AUDIT-SDK-BOOTSTRAP-NO-GLOBAL-WORKER-BINDINGS), failed bootstrap does not poison retry, terminal Worker errors surface without stalling tool streams, and standby autonomously takes over."
```

### task: core-packaging-floors-httpx-and-unit-matrices

```yaml
task_ref: core-packaging-floors-httpx-and-unit-matrices
target: "Align packages/core/pyproject.toml grpcio/protobuf version minima with generated stubs (AUD-002 U2-067), remove undeclared httpx imports from Core runtime modules (Core side of cross-package U2-100), and consolidate packages/core/tests/ onto shared contextunity.core.testing builders and parametrized matrices (folded P-307 Core slice)"
contract_revision: 1
max_net_loc: 380
depends_on:
  - core-grpc-drain-bulkhead-and-health-probes
  - core-discovery-scan-and-heartbeat-reclaim
  - core-sdk-election-failover-and-bootstrap-isolation
tags: [default]
scope:
  - packages/core/pyproject.toml
  - packages/core/src/contextunity/core/service_health/reader.py
  - packages/core/src/contextunity/core/security/fetch.py
  - packages/core/tests/
status: planned
invariants:
  - "INV-CORE-PACKAGING-HONESTY"
  - "INV-TEST-CANONICAL-FIXTURES"
acceptance_criteria:
  - "GIVEN Core wheel metadata, isolated imports, and packages/core/tests/ WHEN validated THEN declared grpcio/protobuf floors satisfy generated stub version checks, httpx is removed from Core runtime modules (0 hits on AUDIT-ARCH-CORE-NO-UNDECLARED-HTTPX), and Core unit suites pass using shared builders and parametrized matrices with zero lost edge cases."
```
