# Shield Test Instructions

Read [`../AGENTS.md`](../AGENTS.md), [`../../../TESTS.md`](../../../TESTS.md), and [`../../../tests/AGENTS.md`](../../../tests/AGENTS.md) before changing Shield tests.

## Ownership

| Path | Owns | Must not contain |
| --- | --- | --- |
| `services/shield/tests/` | Fast policy, PKI, firewall, crypto, deterministic SQLite, and component tests | Real gRPC transport or subprocess proof |
| `../../../tests/integration_inproc/shield/` | Real localhost `grpc.aio`, production Shield interceptors, generated clients, and public service seams | Mock-only transport proof |
| `../../../tests/integration/shield/` | Subprocess, process, or external-state Shield behavior | Fake-only component tests |

Do not create `unit/` under this directory. Mark real transport modules with `integration` and `inproc`; mark process tests with `integration` and add `integration_live` only when real external state is asserted.

## Test Boundaries

- Use the canonical root Shield in-process fixtures; do not retain a second server harness without a unique lifecycle assertion.
- Keep direct handler or store access only for deterministic component, corruption, persistence, or crypto behavior the public seam cannot observe.
- Derive identity and authorization from verified tokens, never payload fields or copied request context.
- Preserve policy, attenuation, revocation, path scope, malformed, denied-write non-mutation, and non-disclosure dimensions when relocating tests. Delete a test only with a recorded stronger replacement.

Use the commands and widening rules in [`../../../TESTS.md`](../../../TESTS.md).
