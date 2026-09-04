# Router Test Instructions

Read [`../AGENTS.md`](../AGENTS.md), [`../../../TESTS.md`](../../../TESTS.md), and [`../../../tests/AGENTS.md`](../../../tests/AGENTS.md) before changing Router tests.

## Ownership Map

| Path | Owns | Must not contain |
| --- | --- | --- |
| Router test-root modules | Fast unit and Router-specific deterministic component behavior: configuration, parsing, typed contracts, registries, graph construction, and isolated external-boundary fakes | Real gRPC transport, Redis SSOT, Brain persistence, or live infrastructure assertions |
| `integration/` | Deprecated transitional directory; migrate every retained test to root `tests/` by its actual integration seam, then remove this directory | New tests of any kind |
| `../../../tests/integration_inproc/` Router modules | Real localhost gRPC, generated SDK, Router service/interceptor, Shield, and Brain seams | Mock-only transport proofs or private service calls |
| Root live Redis and Brain lanes | Redis SSOT replay, durable Brain readback, cross-service recovery, and failure behavior | Unit-only behavior that can run without infrastructure |

`test_local_factory.py` and manifest modules using `manifest/registration_support.py` are also migration candidates: they currently start localhost Router transport under service tests. Do not copy that pattern into new service-local tests.

Mark real localhost transport modules with `integration` and `inproc`. Mark live-backend tests with the repository's applicable live marker. Preserve every unique observable assertion when moving or deleting a test and record the stronger replacement nodeid.

## Test Seams

- Prefer public Router service, compiled graph, SDK, registry, and typed port seams.
- Fake only an unavailable external boundary. Do not patch Router private facades, mutate singleton internals, or assert private mock calls.
- Treat `GraphState` as data, never authentication authority. Seed verified tokens through the supported token/context fixture.
- Do not add Router Shield write helpers or write-path tests. Seed secrets through Shield-owned harnesses; Router tests cover read/verify behavior.
- Keep provider fakes outside the production model/Shield boundary. Test credential authorization through the in-process Shield lane.
- Restore global registries, cached gRPC stubs, and context tokens in every test that changes them.

## Fixtures And Imports

- Use package-qualified test-support imports. Do not mutate `sys.path`.
- Keep Redis disabled during ordinary collection. Select live Redis only through an explicit `integration_live` lane.
Use the commands and widening rules in [`../../../TESTS.md`](../../../TESTS.md).
