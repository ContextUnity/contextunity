---
id: P-101
title: CLI Secret-Safe Diagnostics, Manifest Hygiene, and Live BiDi Stream Contract
doc_type: contract
status: planned
services:
- cli
- core
- router
release: '0.6'
depends_on:
- P-003
- P-102
- P-309
- R-103
guidance:
  hitl: pro
owners:
- packages/cli/src/contextunity/cli/diagnostics.py
- packages/cli/src/contextunity/cli/watcher.py
- packages/cli/src/contextunity/cli/local/supervisor.py
- packages/cli/src/contextunity/cli/local/supervisor_process.py
- packages/cli/src/contextunity/cli/local/systemd.py
- packages/cli/src/contextunity/cli/tui/projects.py
- packages/core/src/contextunity/core/manifest/models.py
- packages/core/src/contextunity/core/sdk/streaming/bidi.py
- packages/core/src/contextunity/core/exceptions.py
- services/router/src/contextunity/router/service/mixins/stream.py
- packages/cli/tests/test_diagnostics.py
- packages/core/src/contextunity/core/manifest/examples/contextunity.project.yaml
- packages/core/tests/manifest/
- tests/integration_inproc/core/
- docs/specs/audit/AUD-001-platform-deferred-defects.md
- packages/core/src/contextunity/core/security/
- services/router/src/contextunity/router/cortex/compiler/platform_tools/
- tests/contracts/test_exception_hygiene.py
- packages/core/src/contextunity/core/permissions/
- packages/core/src/contextunity/core/grpc_metadata.py
- packages/core/src/contextunity/core/token_utils/grpc.py
- packages/cli/src/contextunity/cli/
- packages/core/tests/
invariants:
- 'INV-CLI-SECRET-SAFE-OUTPUT: CLI-owned terminal errors and live managed-child streams never expose raw CLI-known secret values, raw captured subprocess output, or unredacted caught exception text; short CLI-known secrets suppress the affected line.'
- 'INV-MANIFEST-NO-DEAD-FIELDS: ContextUnity project manifest schemas contain only fields with active runtime consumers; schema-only dead fields fail closed.'
- 'INV-BIDI-STREAM-CLEANUP: Router BiDi stream handlers verify authentication before registering stream state or unconditionally untrack in try/finally, and SDK StreamLoopControl cancellation terminates live gRPC streams without extra reconnect attempts.'
- 'INV-EXCEPTION-AND-CODEBASE-HYGIENE: Service boundary errors raise typed ContextUnityError subclasses rather than bare Python exceptions, silent except-Exception swallows are eliminated with lint enforcement, and pre-0.6 duplicate/dead/legacy tails are audited and cleaned via ACDD code-map checks.'
---

# CLI Secret-Safe Diagnostics, Manifest Hygiene, and Live BiDi Stream Contract

## Outcome and Purpose

Close three concrete, independent platform hygiene debts verified in live `packages/cli`, `packages/core`, and `services/router` source before higher-layer milestones stack on top:

1. **CLI secret-safe output boundary** (distilled from `H-platform-universal-cli-diagnostics`, excluding the retired Python Forge MCP launcher): close remaining raw terminal output leaks in `watcher.py`, `local/supervisor_process.py`, `local/systemd.py`, and `tui/projects.py`.
2. **Dead manifest schema cleanup**: remove `ObservabilitySection.health_probe`, `readiness_check_mode`, and `expected_tools` in `packages/core/src/contextunity/core/manifest/models.py` (zero runtime consumers) and tighten broad `except Exception` catches in touched Core/CLI paths.
3. **Live BiDi stream contract & `DEF-001`**: fix the `track_stream()` auth-denial registration leak in `services/router/src/contextunity/router/service/mixins/stream.py` and add the real in-process live Router gRPC cancel/reconnect contract test for `StreamLoopControl`.
4. **Exception hygiene and Core/CLI dead code**: typed boundary exceptions with lint enforcement, then a Core/CLI dead-tail sweep after [P-003](P-003-core-token-verification-and-transport-hardening.md) and [P-102](archive/P-102-cli-operator-credential-hardening.md) settle the same files.

---

## Tasks in this milestone

### task: cli-safe-diagnostics

```yaml
task_ref: cli-safe-diagnostics
target: "Route CLI managed-child output, systemd errors, watcher errors, and TUI logger diagnostics through one bounded secret-safe formatting boundary"
contract_revision: 1
depends_on:
  - P-102:cli-isolation-lint
tags: [default]
scope:
  - packages/cli/src/contextunity/cli/watcher.py
  - packages/cli/src/contextunity/cli/local/supervisor_process.py
  - packages/cli/src/contextunity/cli/local/systemd.py
  - packages/cli/src/contextunity/cli/local/supervisor.py
  - packages/cli/src/contextunity/cli/tui/projects.py
  - packages/cli/src/contextunity/cli/diagnostics.py
  - packages/cli/tests/test_diagnostics.py
status: planned
invariants:
  - "INV-CLI-SECRET-SAFE-OUTPUT"
acceptance_criteria:
  - "GIVEN a synthetic CLI-known secret injected into supervisor child stdout/stderr, systemd failure output, watcher exceptions, or TUI introspection failures WHEN formatted for terminal display THEN raw secret values and raw captured subprocess stderr never appear on terminal output while stable reason codes and numeric exit status are preserved."
  - "GIVEN a short CLI-known secret appearing on a live supervisor stream line WHEN stream_output processes that line THEN the entire line is suppressed rather than partially leaked."
subtasks:
  - subtask_ref: shared-cli-diagnostic-formatter
    title: "Add bounded secret-safe CLI diagnostic formatter reusing contextunity.core.logging redaction"
  - subtask_ref: wire-child-and-error-routes
    title: "Route supervisor_process, systemd, watcher, and tui/projects through the safe diagnostic boundary"
  - subtask_ref: synthetic-secret-matrix-tests
    title: "Add focused CLI unit/process tests proving secret redaction and line suppression across all wired routes"
```

### task: manifest-observability-cleanup

```yaml
task_ref: manifest-observability-cleanup
target: "Remove schema-only dead ObservabilitySection fields (health_probe, readiness_check_mode, expected_tools) and update manifest examples/tests"
contract_revision: 1
depends_on: []
tags: [default]
scope:
  - packages/core/src/contextunity/core/manifest/models.py
  - packages/core/src/contextunity/core/manifest/examples/contextunity.project.yaml
  - packages/core/tests/manifest/
status: planned
invariants:
  - "INV-MANIFEST-NO-DEAD-FIELDS"
acceptance_criteria:
  - "GIVEN a manifest containing legacy health_probe, readiness_check_mode, or expected_tools under observability WHEN parsed by ContextUnityProject THEN validation rejects them fail-closed under extra='forbid'."
  - "GIVEN valid v1alpha10 manifests with observability.tracing WHEN parsed THEN validation and existing manifest suites pass with zero regressions."
subtasks:
  - subtask_ref: prune-dead-observability-fields
    title: "Remove health_probe, readiness_check_mode, and expected_tools from ObservabilitySection and example YAML"
  - subtask_ref: manifest-rejection-tests
    title: "Add fail-closed manifest schema tests rejecting the removed dead fields"
```

### task: bidi-stream-live-contract

```yaml
task_ref: bidi-stream-live-contract
target: "Close DEF-001 stream registration leak on Router auth denial and prove live gRPC StreamLoopControl cancellation without extra reconnect"
contract_revision: 1
depends_on: []
tags: [default]
scope:
  - services/router/src/contextunity/router/service/mixins/stream.py
  - packages/core/src/contextunity/core/sdk/streaming/bidi.py
  - tests/integration_inproc/core/
  - docs/specs/audit/AUD-001-platform-deferred-defects.md
status: planned
invariants:
  - "INV-BIDI-STREAM-CLEANUP"
acceptance_criteria:
  - "GIVEN an unauthenticated BiDi stream call reaching Router stream handler WHEN rejected with UNAUTHENTICATED THEN StreamManager retains zero leaked queues or asyncio.Event entries."
  - "GIVEN an active SDK run_stream_loop connected to a real in-process Router gRPC server WHEN StreamLoopControl.cancel() is invoked THEN the live gRPC stream and channel close cleanly without initiating another reconnect session."
subtasks:
  - subtask_ref: fix-def-001-track-stream
    title: "Guard track_stream() behind auth verification and try/finally untrack in stream.py and prune DEF-001"
  - subtask_ref: live-grpc-cancel-contract-test
    title: "Add real in-process Router gRPC contract test verifying StreamLoopControl cancellation and reconnect closure"
```

### task: exception-hygiene-and-lint

```yaml
task_ref: exception-hygiene-and-lint
target: "Replace bare builtin raises on Core auth and service-boundary paths with ContextUnityError subclasses, eliminate silent except-Exception swallows in Router platform tools, and add lint enforcement"
contract_revision: 2
depends_on:
  - P-003:token-verification-and-session-caching
tags: [default]
scope:
  - packages/core/src/contextunity/core/exceptions.py
  - packages/core/src/contextunity/core/security/
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/
  - tests/contracts/test_exception_hygiene.py
status: planned
invariants:
  - "INV-EXCEPTION-AND-CODEBASE-HYGIENE"
acceptance_criteria:
  - "GIVEN silent except-Exception swallows in Router cortex/compiler/platform_tools and bare raise ValueError/TypeError/RuntimeError at service boundaries WHEN audited and fixed THEN typed ContextUnityError subclasses and narrowed, logged catches apply under automated Ruff/lint enforcement."
  - "K14 (builtin PermissionError/ValueError on Core auth paths vs the ContextUnityError invariant): GIVEN an authentication or authorization failure in Core security WHEN raised THEN it is a ContextUnityError subclass mapped by the central gRPC error mapper."
subtasks:
  - subtask_ref: exception-hygiene-fixes
    title: "Replace builtin raises on auth/service boundaries and narrow silent catches in Router platform tools"
  - subtask_ref: exception-lint-rule
    title: "Wire the Ruff/contract lint rule that keeps the boundary exception invariant enforced"
```

### task: core-and-cli-dead-code-cleanup

```yaml
task_ref: core-and-cli-dead-code-cleanup
target: "Remove verified dead and legacy Core/CLI code found by ACDD duplicates and dead_tails scans, including the audit-listed Core dead helpers"
contract_revision: 1
depends_on:
  - exception-hygiene-and-lint
  - cli-safe-diagnostics
  - P-003:permission-attenuation-closure
  - P-003:token-verification-and-session-caching
  - P-102
tags: [default]
scope:
  - packages/core/src/contextunity/core/permissions/
  - packages/core/src/contextunity/core/grpc_metadata.py
  - packages/core/src/contextunity/core/token_utils/grpc.py
  - packages/cli/src/contextunity/cli/
  - packages/core/tests/
status: planned
invariants:
  - "INV-EXCEPTION-AND-CODEBASE-HYGIENE"
acceptance_criteria:
  - "GIVEN ACDD duplicates and dead_tails scans over packages/core and packages/cli WHEN cleanup completes THEN verified dead code, legacy remnants, and duplicated helpers are removed or consolidated with zero test regressions."
  - "K15 (dead extract_* gRPC helpers in token_utils/grpc.py, NAMESPACE_PROFILES, ToolPolicy.denied_patterns, legacy aliases): GIVEN the cleanup WHEN code_map_impact reports zero production callers THEN each is deleted; any symbol with a live caller is kept and recorded."
subtasks:
  - subtask_ref: core-cli-dead-tail-removal
    title: "Remove K15 dead helpers and other verified Core/CLI dead tails with impact proofs"
```

The token-verification hotfix of 2026-12-03 (audit `C4`) edits
`token_utils/grpc.py`; re-verify that file before removing the `extract_*`
helpers. Router, Brain, Shield, Worker, and Forge dead code belongs to their
hardening milestones ([R-104](../router/R-104-router-runtime-hardening.md),
[B-002](../brain/B-002-brain-storage-and-handler-hardening.md),
[S-003](../shield/archive/S-003-shield-service-hardening.md),
[W-002](../worker/archive/W-002-worker-runtime-hardening.md),
[F-001](../forge/F-001-forge-posture-legacy-cleanup-and-lineage-views.md)).
