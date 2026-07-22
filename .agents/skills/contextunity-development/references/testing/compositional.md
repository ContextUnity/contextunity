# Compositional and combined gates

Load only for a shared wire/evidence field, strict payload, storage/export codec,
auth/token resolution, process-global config, or another matrix-owned
cross-boundary contract.

Separate service suites do not prove shared compatibility. Add a red/green test
through the applicable real path:

```text
producer → canonical wire → serializer/transport → strict consumer validator
→ storage/export → read/query projection
```

A producer serializer test plus a consumer fixture that omits the new field is
insufficient. Include applicable adversarial proofs from
`../architecture-review.md`.

After focused/component tests, run affected suites in one pytest process without
xdist and with pytest-randomly. Default Core + Brain + Router/Worker lane:

```bash
uv run --all-packages pytest \
  tests/integration_inproc \
  services/worker/tests \
  services/brain/tests \
  packages/core/tests \
  services/router/tests \
  -q --tb=short
```

Expand only for consumers named by the task matrices. In-process fixtures must
restore touched auth, signing, tenant/project identity, service config,
client/control-plane caches, ContextVars, and test-owned environment.
