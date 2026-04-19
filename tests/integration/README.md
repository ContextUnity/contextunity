# Legacy `tests/integration/` directory

Cross-service tests that previously lived here only asserted **client metadata**
and in-memory `ContextUnit` fields — they did not perform real gRPC round-trips.

That coverage has moved to:

- [`../contracts/`](../contracts/) — fast contract smoke (`@pytest.mark.contract`)
- [`../integration_inproc/`](../integration_inproc/) — strict in-process gRPC
  integration (`@pytest.mark.inproc`)

Do not add new “fake integration” tests here; pick one of the layers above.
