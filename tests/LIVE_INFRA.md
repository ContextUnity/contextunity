# Optional live infrastructure tests

Use **`@pytest.mark.integration_live`** (see root `pyproject.toml`) only when a
scenario depends on **real external state** that in-process gRPC cannot model:

| Concern | Typical location | Marker |
|--------|------------------|--------|
| **Postgres + pgvector** (Brain storage, retrieval semantics) | `services/brain/tests/integration/` | `integration_live` where applicable |
| **Redis-backed revocation** (shared deny cache across processes) | `services/shield/tests/test_revocation.py` (`TestRevocationStoreAsync`) | Skips if Redis down; optional dedicated Redis job |

Do **not** add new root-level suites that require Docker Compose for “mesh”
coverage unless both **contract** (`tests/contracts/`) and **in-process**
(`tests/integration_inproc/`) are insufficient.
