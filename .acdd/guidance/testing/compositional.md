# Compositional and combined gates

Load only for a shared wire/evidence field, strict payload, storage/export codec,
auth/token resolution, process-global config, or another matrix-owned
cross-boundary contract.

Separate service suites do not prove shared compatibility. At the proof-policy
selected time, add a sensitivity-backed contract-seam test through the
applicable real path:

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
UV_CACHE_DIR=/tmp/contextunity-uv-cache \
  uv run --all-packages pytest \
  tests/integration_inproc \
  services/worker/tests \
  services/brain/tests \
  packages/core/tests \
  services/router/tests \
  -q --tb=line
```

Keep `-q --tb=line`. Expand paths only for consumers named by the task matrices.
This lane is **heavy** — run outside lean-ctx’s default shell timeout; poll
60–120s. On fail: same paths with `--lf -q --tb=short` once.
Expand only for consumers named by the task matrices. In-process fixtures must
restore touched auth, signing, tenant/project identity, service config,
client/control-plane caches, ContextVars, and test-owned environment.
