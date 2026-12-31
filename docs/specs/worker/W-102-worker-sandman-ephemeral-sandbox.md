---
id: W-102
title: WorkerSandman Ephemeral Linux Sandbox Provider and Constitution-Gated ExecuteCode
doc_type: contract
status: planned
services:
- worker
- core
release: '0.11'
depends_on:
- W-001
- S-101
- S-202
guidance:
  hitl: pro
owners:
- services/worker/src/contextunity/worker/service.py
- services/worker/src/contextunity/worker/sandman/
- services/worker/src/contextunity/worker/config.py
- services/worker/tests/test_sandman_provider.py
- packages/core/src/contextunity/core/sdk/sandman.py
- services/worker/tests/test_sandman_rpc.py
invariants:
- 'INV-SANDMAN-NO-HOST-FALLBACK: Untrusted code execution runs exclusively inside an isolated ephemeral sandbox provider (default C0 sandman.provider=none, worker.sandman.enabled=false) with zero host-process fallback; missing or unhealthy provider fails closed.'
- 'INV-SANDMAN-CONSTITUTION-AND-EFFECT-GATED: Every ExecuteCode launch validates a Shield-signed execution manifest + S-202 Constitution allow_sandbox verdict and verifies a fresh S-101 SandboxExecutionIntent EffectAuthorizationDecision immediately before process start; externalized oversized outputs use ADR-0015 EncryptedExternalObjectRef.'
---

# `WorkerSandman` Ephemeral Linux Sandbox Provider and `Constitution`-Gated `ExecuteCode`

## Outcome and Purpose

Consolidate the Linux ephemeral sandbox provider foundation and `WorkerSandman` production admission in `0.11` directly after `S-101` (`Effect Authorization` + `ADR-0015`) and `S-202` (`Shield Constitution`):

1. **Linux ephemeral sandbox provider (`worker.yml: worker.sandman.enabled=false`, `sandman.provider=none`)**: engine-neutral `SandboxProvider` SPI (`SandboxProfile`, `PreparedSandbox`, `SandboxResult`) and isolated Linux process adapter (namespaces, cgroups/rlimits, read-only root/ephemeral tmpfs, network off by default, strict stdout/stderr and wall-clock caps, unconditional `finally` teardown, and operator sandbox probe).
2. **`WorkerSandman` actor & `ExecuteCode` RPC**: verify signed execution manifest + `S-202` `Constitution` verdict, obtain and verify `SandboxExecutionIntent` -> `EffectAuthorizationDecision` (`S-101`) immediately before launch, and return bounded inline/`TrustedLocalObjectRef` output or `ADR-0015` `EncryptedExternalObjectRef` when externalized to S3/R2.

---

## Tasks in this milestone

### task: linux-ephemeral-sandbox-provider

```yaml
task_ref: linux-ephemeral-sandbox-provider
target: "Implement closed SandboxProvider SPI, isolated Linux ephemeral process sandbox adapter, C0 profile config (sandman.provider=none default), and operator probe"
contract_revision: 2
depends_on:
  - W-001
tags: [default]
scope:
  - services/worker/src/contextunity/worker/config.py
  - services/worker/src/contextunity/worker/sandman/
  - services/worker/tests/test_sandman_provider.py
status: planned
invariants:
  - "INV-SANDMAN-NO-HOST-FALLBACK"
acceptance_criteria:
  - "GIVEN untrusted code executed through the Linux sandbox provider on PATH L or PATH T WHEN run THEN filesystem writes stay confined to an ephemeral workspace, network egress is blocked by default, descendants terminate on timeout/cancel, and unconditional cleanup leaves zero leaked state."
  - "GIVEN sandman.provider=none, worker.sandman.enabled=false, or missing kernel isolation prerequisites WHEN invoked THEN preparation fails closed without falling back to bare subprocess execution."
  - "W6 (sandbox passthrough of the whole contextunity namespace): GIVEN a sandboxed process WHEN it imports modules THEN only an explicit allowlist is importable and contextunity service internals are not visible."
subtasks:
  - subtask_ref: sandbox-provider-interface-and-linux-impl
    title: "Define SandboxProvider/SandboxProfile/SandboxResult contracts and isolated Linux ephemeral process adapter"
  - subtask_ref: sandbox-isolation-and-probe-tests
    title: "Add operator sandbox probe and tests proving confinement, process-tree kill, output truncation, cleanup fault separation, and PATH L/T parity"
```

### task: sandman-actor-and-execute-code-rpc

```yaml
task_ref: sandman-actor-and-execute-code-rpc
target: "Wire WorkerSandman and WorkerService.ExecuteCode through S-202 Constitution verdict, S-101 SandboxExecutionIntent EffectAuthorization, and ADR-0015 external output refs"
contract_revision: 2
depends_on:
  - linux-ephemeral-sandbox-provider
  - S-101
  - S-202
tags: [default]
scope:
  - packages/core/src/contextunity/core/sdk/sandman.py
  - services/worker/src/contextunity/worker/service.py
  - services/worker/src/contextunity/worker/sandman/
  - services/worker/tests/test_sandman_rpc.py
status: planned
invariants:
  - "INV-SANDMAN-NO-HOST-FALLBACK"
  - "INV-SANDMAN-CONSTITUTION-AND-EFFECT-GATED"
acceptance_criteria:
  - "GIVEN ExecuteCode with a valid signed execution manifest, S-202 allow_sandbox Constitution verdict, and fresh S-101 EffectAuthorizationDecision WHEN processed by WorkerSandman THEN code runs in the ephemeral sandbox and returns bounded result or ciphertext-only ADR-0015 EncryptedExternalObjectRef."
  - "GIVEN denied/missing Constitution verdict, denied/stale/review Shield EffectAuthorizationDecision, or Sandman disabled WHEN ExecuteCode is called THEN zero sandbox processes and zero S3 calls occur."
  - "W8 (ExecuteCode always raises; timeout_seconds ignored): GIVEN an allowed ExecuteCode request with timeout_seconds WHEN it runs past the timeout THEN the sandbox process tree is killed at that timeout and a typed timeout result returns; the unconditional raise is gone."
subtasks:
  - subtask_ref: sandman-intent-constitution-and-rpc-wiring
    title: "Enforce token-derived tenant, signed manifest + S-202 Constitution check, S-101 SandboxExecutionIntent gate, and ADR-0015 external output ref on ExecuteCode"
  - subtask_ref: sandman-zero-launch-deny-tests
    title: "Add in-process tests proving zero sandbox launches and zero external writes on all deny/review/unavailable/gate-off paths"
```
