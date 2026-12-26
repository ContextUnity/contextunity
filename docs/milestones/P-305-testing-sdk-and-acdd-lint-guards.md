---
id: P-305
title: "Core Testing SDK (contextunity.core.testing) and Extension Inheritance Proof"
doc_type: contract
status: planned
services:
  - core
release: "0.14"
owners:
  - packages/core/src/contextunity/core/
  - packages/core/tests/
  - services/router/src/contextunity/router/service/
  - services/router/tests/
  - services/shield/src/contextunity/shield/service/handlers/
  - services/shield/tests/
  - tests/integration_inproc/
  - tests/contracts/
  - docs/adr/
  - docs/architecture/testing-standards.md
  - TESTS.md
depends_on:
  - P-306
invariants:
  - "INV-TEST-EXTENSION-SDK-BOUNDARY"
  - "INV-TEST-INPROC-HARNESS"
  - "INV-TEST-HARNESS-ASSERTION-INTEGRITY"
  - "INV-TEST-CANONICAL-FIXTURES"
---

# Core Testing SDK (`contextunity.core.testing`) and Extension Inheritance Proof

## Outcome and Purpose

Extensions install the canonical manifest builders, isolated project-auth test context, and
protocol-level loopback Router harness from `contextunity.core.testing` instead of copying private
`tests/` helpers or pulling platform service packages (`services/router`, `services/brain`) into
extension dependencies, per
[ADR-0025](../adr/0025-unified-testing-architecture-harnesses-factories-and-lint-guards.md).
The milestone builds on the in-process suite settled by
[P-306](archive/P-306-inproc-legacy-test-migration-and-ratchet-burn-down.md) while keeping full
service harnesses (`RouterHarness`, `BrainHarness`) internal to the platform monorepo.

## Boundaries

- `contextunity.core.testing` is the sole published testing subpackage. It imports only
  `contextunity.core` and existing Core dependencies (`grpcio`, `protobuf`, `pydantic`,
  `cryptography`, `PyYAML`) — zero new Core dependencies, zero optional extras, and zero upward
  imports (`ARCH-CORE-LEAF`).
- The testing package simplifies test setup and holds no runtime decisions. Project identity, auth
  posture, signing, token verification, bundle validation, and registration rules run through the
  production functions of Core. A rule that production keeps inline or in a service moves
  to one Core function that production and the harness both call, without a change in behavior.
- The harness replaces only what lies outside the process under test: the Shield server with its
  key, policy, and revocation stores, and the handlers behind the Router RPCs. The flow of
  `IssueSessionToken` and `GetProjectPublicKey`, from request to answer, is one Core function each
  over a key, policy, and revocation store interface. Shield supplies its database stores and the
  harness supplies in-memory stores; the harness reads no request payload and builds no answer.
- `contextunity.core.testing` owns:
  - Transport-free builders: `ManifestBundleBuilder`, `terminal_trace`, and
    `terminal_trace_with_artifact_user`.
  - Isolated project auth test context that starts a loopback Shield for a Shield project, installs
    the project through Core's bootstrap functions, and restores the earlier state in `try/finally`.
  - Protocol-level `LoopbackRouterHarness` built purely on Core's
    `router_pb2_grpc.RouterServiceServicer`, `ContextUnit`, `compute_registration_bundle_hash`,
    and token/tenant verification over `127.0.0.1:0` (supporting `RegisterManifest`, `ExecuteTool`,
    `ExecuteAgent`, and `StreamAgent` with caller-supplied handlers and fail-closed permission /
    tenant checks).
- Service-internal harnesses (`RouterHarness` backed by `DispatcherService`, `BrainHarness` backed
  by `BrainService`) and service-internal doubles (`StaticModelRegistry`, `PromptEvidenceGraph`,
  `RetryAfterCommitTerminalWriter`) stay under `tests/integration_inproc/` and out of the published
  interface.
- Moving a builder leaves one implementation: `tests/integration_inproc/router/harness.py`
  re-exports `ManifestBundleBuilder` from `contextunity.core.testing`;
  `tests/integration_inproc/trace_terminal_harness.py` is removed and `BrainHarness` + trace
  importers import `terminal_trace` and `terminal_trace_with_artifact_user` from
  `contextunity.core.testing`.
- Changes in extension repositories are out of scope (tracked in `EC-005`, `BS-006`, `TR-003`).

## Edge cases

| Condition | Expected outcome |
| --- | --- |
| `contextunity.core.testing` imported with only `contextunity-core` installed | Import succeeds with zero service packages installed |
| Production module imports `contextunity.core.testing` | Lint fails on `INV-TEST-EXTENSION-SDK-BOUNDARY` |
| Caller mutates a built bundle from `ManifestBundleBuilder` | The builder and later builds are unaffected |
| Caller invokes `LoopbackRouterHarness` with missing, expired, unprivileged, or cross-tenant token | Fails closed at gRPC status `UNAUTHENTICATED` / `PERMISSION_DENIED` before invoking handler |
| Token of an execution call lacks only `trace:write` | As in the Router, the handler runs and the call then fails closed with `INTERNAL` / `TRACE_PERSISTENCE_UNAVAILABLE` |
| Extension registers its live manifest with Shield enabled, disabled, or absent | Registration succeeds unchanged; the auth posture is the one Core resolves, and a Shield project accepts session tokens and refuses platform HMAC tokens |
| Manifest that `register_and_start` refuses, such as one without a `router` section | The harness raises the same error from the same Core function |
| Test raises inside auth context or `LoopbackRouterHarness` | Signing backend, project identity, and gRPC server/channel state are restored cleanly (`BEFORE == AFTER`) |

---

## Tasks in this milestone

### task: core-testing-builders

```yaml
task_ref: core-testing-builders
target: "Move ManifestBundleBuilder and the terminal trace factories into contextunity.core.testing and point RouterHarness, BrainHarness, and trace importers at it"
contract_revision: 3
depends_on: []
tags: [default]
scope:
  - packages/core/src/contextunity/core/testing/
  - packages/core/tests/
  - tests/integration_inproc/
  - docs/architecture/testing-standards.md
status: planned
invariants:
  - "INV-TEST-EXTENSION-SDK-BOUNDARY"
  - "INV-TEST-CANONICAL-FIXTURES"
acceptance_criteria:
  - "GIVEN an environment with only contextunity-core installed WHEN contextunity.core.testing is imported THEN ManifestBundleBuilder, terminal_trace, and terminal_trace_with_artifact_user are available without a new Core dependency."
  - "GIVEN the in-process suites WHEN they run against the moved builders THEN they pass, tests/integration_inproc/trace_terminal_harness.py is removed, and one definition of each builder exists in the repository."
```

### task: core-testing-project-auth

```yaml
task_ref: core-testing-project-auth
target: "Add the isolated project auth/signing test context to contextunity.core.testing, covering platform HMAC and Shield session signing through Core's bootstrap, signing, and interceptor functions, with a loopback Shield as the only substitute"
contract_revision: 5
depends_on:
  - core-testing-builders
tags: [default]
scope:
  - packages/core/src/contextunity/core/testing/
  - packages/core/src/contextunity/core/sdk/bootstrap/
  - packages/core/src/contextunity/core/security/
  - packages/core/src/contextunity/core/config/
  - packages/core/src/contextunity/core/ed25519.py
  - services/shield/src/contextunity/shield/service/handlers/
  - services/shield/tests/
  - packages/core/tests/
  - tests/integration_inproc/
status: planned
invariants:
  - "INV-TEST-EXTENSION-SDK-BOUNDARY"
  - "INV-TEST-HARNESS-ASSERTION-INTEGRITY"
acceptance_criteria:
  - "GIVEN the project auth context for a project with Shield enabled, disabled, or absent WHEN it mints a token and Core's interceptor verifies it over real gRPC THEN the token family of that posture is accepted, and the other family, forged, and expired tokens fail closed."
  - "GIVEN the project auth context WHEN it installs a project THEN identity, worker bindings, required services, posture, and signing backend come from the Core functions that register_and_start and its bootstrap loops call, a Shield session carries the manifest's allowed tenants, and the testing package defines no second rule for them."
  - "GIVEN one table of IssueSessionToken and GetProjectPublicKey requests, including padded, blank, non-string, unknown, and missing project ids, WHEN services/shield and the loopback Shield answer them for the same project policy THEN both return the same grant, key answer, or error, and both answers come from the same Core function."
  - "GIVEN a test that raises inside the auth context WHEN the context exits THEN the global signing backend, project identity, the cached Core config object, and verifier server resources are restored to their exact earlier state."
  - "GIVEN the packaged modules under packages/core/src/contextunity/core/testing/ WHEN basedpyright --warnings and acdd lint --categories arch,syntax --severity error run THEN both pass, zero services.* imports exist, and no packaged module exceeds 600 lines."
```

### task: core-testing-loopback-router

```yaml
task_ref: core-testing-loopback-router
target: "Add protocol-level LoopbackRouterHarness (pure Core router_pb2_grpc + token/tenant checks + RegisterManifest/ExecuteTool/ExecuteAgent/StreamAgent) to contextunity.core.testing on top of the project auth context"
contract_revision: 4
depends_on:
  - core-testing-project-auth
tags: [default]
scope:
  - packages/core/src/contextunity/core/
  - packages/core/tests/
  - services/router/src/contextunity/router/service/
  - services/router/tests/
  - tests/integration_inproc/
status: planned
invariants:
  - "INV-TEST-EXTENSION-SDK-BOUNDARY"
  - "INV-TEST-HARNESS-ASSERTION-INTEGRITY"
acceptance_criteria:
  - "GIVEN LoopbackRouterHarness and the project auth context imported from contextunity.core.testing WHEN an extension-style test compiles a manifest bundle via ArtifactGenerator, with Shield enabled, disabled, or absent, registers it via RouterClient/RegisterManifest, and calls ExecuteTool, ExecuteAgent, and StreamAgent THEN authorized calls round-trip over real gRPC protobuf wire contracts and unprivileged, expired, or cross-tenant tokens fail closed."
  - "GIVEN one scenario table WHEN it runs against RouterHarness and LoopbackRouterHarness THEN gRPC status and error code match, except for differences that the harness documentation names."
  - "GIVEN RegisterManifest and the execution RPCs on LoopbackRouterHarness WHEN they validate a bundle, a token, or a tenant THEN they call the Core functions that services/router calls."
  - "GIVEN a test that raises inside LoopbackRouterHarness WHEN the context exits THEN global signing backend, project identity, and gRPC server resources are restored cleanly."
  - "GIVEN the packaged modules under packages/core/src/contextunity/core/testing/ WHEN basedpyright --warnings and acdd lint --categories arch,syntax --severity error run THEN both pass, zero services.* imports exist, and no packaged module exceeds 600 lines."
```

### task: extension-inheritance-proof-and-docs

```yaml
task_ref: extension-inheritance-proof-and-docs
target: "Prove the built contextunity-core wheel from an extension's position without services/router or services/brain installed, verify INV-TEST-EXTENSION-SDK-BOUNDARY, document the published coordinates, and accept ADR-0025"
contract_revision: 3
depends_on:
  - core-testing-loopback-router
tags: [default]
scope:
  - tests/contracts/
  - docs/architecture/testing-standards.md
  - docs/adr/
  - TESTS.md
status: planned
invariants:
  - "INV-TEST-EXTENSION-SDK-BOUNDARY"
acceptance_criteria:
  - "GIVEN a wheel built from packages/core and installed outside the monorepo source tree with neither contextunity-router nor contextunity-brain installed WHEN a sample extension test builds a manifest bundle, registers it through LoopbackRouterHarness, and invokes RouterClient.execute_tool and execute_agent THEN it passes without importing any tests.* or services.* module."
  - "GIVEN a production module that imports contextunity.core.testing WHEN acdd lint --categories arch --severity error runs THEN it fails on INV-TEST-EXTENSION-SDK-BOUNDARY; without that import it passes."
  - "GIVEN the updated documents WHEN acdd docs check runs THEN every link resolves and ADR-0025 is accepted in its file and in docs/adr/index.md."
```
