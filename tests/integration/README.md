# Root integration tests

This owner admits real repository-level, cross-process integration tests marked
`@pytest.mark.integration`. Tests must cross a production boundary and assert
observable lifecycle, persistence, transport, or cleanup behavior.

`cli/` owns the public `contextunity local mcp` process scenarios. They launch
the CLI, exercise stdio, SQLite-backed runtime state, and child-process cleanup,
so they compose CLI, Brain, and Forge ownership rather than remaining fast
package contract/unit tests.

`brain/postgres/` owns migrated Brain tests that require real PostgreSQL for
migrations, transactions, persistence, or RLS. Its fixtures reuse the existing
Brain migrated-store helper through a package import and resolve the endpoint
only through root `tests/conftest.py`. Run the fail-closed lane with:

```bash
python3 scripts/test_gate.py live brain
```

Do not add fake integration tests here. Use [`../contracts/`](../contracts/) for
fast static contracts or [`../integration_inproc/`](../integration_inproc/) for
strict in-process gRPC coverage.
