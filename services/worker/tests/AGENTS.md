# Worker Test Instructions

Read [`../AGENTS.md`](../AGENTS.md), [`../../../TESTS.md`](../../../TESTS.md), and [`../../../tests/AGENTS.md`](../../../tests/AGENTS.md) before changing Worker tests.

## Ownership

| Path | Owns | Must not contain |
| --- | --- | --- |
| `services/worker/tests/` | Fast deterministic config, dispatch, workflow validation, local composition, and fake-boundary tests | Real gRPC, Temporal environment, subprocess, or live persistence proof |
| `../../../tests/integration_inproc/worker/` | Real localhost `grpc.aio`, production Worker interceptors, generated clients, and SDK transport seams | Mock-only transport proof |
| `../../../tests/integration/worker/` | Temporal runtime, subprocess, Docker, or other process-backed Worker behavior | Fake-only component tests |

Do not create `unit/` under this directory. Keep root tests at the owning service seam. Mark real transport modules with `integration` and `inproc`; mark process tests with `integration` and `integration_live` only when external state is asserted.

## Test Boundaries

- Use the canonical root in-process fixtures and generated clients for Worker RPC proofs.
- Keep a fake only behind the actual asserted boundary; do not replace an interceptor, generated client, or transport claimed by the test.
- Keep direct engines, stores, and Temporal handles only for persistence, retry, cleanup, or runtime assertions they uniquely expose.
- Preserve accepted, denied, malformed, cleanup, retry, and non-mutation dimensions when relocating tests. Delete a test only with a recorded stronger replacement proving the same observable contract.

Use the commands and widening rules in [`../../../TESTS.md`](../../../TESTS.md).
