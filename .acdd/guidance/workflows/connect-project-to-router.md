---
description: Connect a consumer project to ContextRouter through the current manifest and SDK
---

# Connect a project to ContextRouter

**Owners:** `packages/core` defines the manifest/bootstrap/client contract;
`services/router` owns registration and graph execution. External projects
connect to Router rather than calling Brain, Shield, or Zero directly.

## 1. Install and start from the canonical manifest

Depend on `contextunity.core` and copy the current example from:

```text
packages/core/src/contextunity/core/manifest/examples/contextunity.project.yaml
```

Do not copy a manifest schema into agent guidance. The live Pydantic authority is
`packages/core/src/contextunity/core/manifest/models.py`; the currently accepted
version is `contextunity/v1alpha8`. Validate graph fields against the model and
example—edge keys are `from_node`/`to_node`, and project-level policy lives under
`router.config.policy`.

## 2. Select the authentication posture

- Shield enabled: use the per-project `CU_PROJECT_SECRET` only for Shield session
  bootstrap and configure `CU_SHIELD_GRPC_URL`.
- Shield disabled: use `CU_PLATFORM_SECRET`; `CU_PROJECT_SECRET` is only a
  deprecated compatibility alias for this posture.

Keep model secret names in `model_secret_ref`; never commit secret values. The
canonical posture table and failure behavior are in `packages/core/README.md`,
`auth_posture.py`, and the signing tests.

## 3. Register tools before bootstrap

```python
from contextunity.core.sdk.tools import federated_tool

@federated_tool("lookup")
async def lookup(query: str) -> dict[str, object]:
    return {"query": query}
```

Import the module containing decorators before bootstrap so `ToolRegistry` can
satisfy every `federated:<name>` binding.

For Django, call `bootstrap_django()` from the owning `AppConfig.ready()`; for a
standalone process call `bootstrap_standalone()`. Pass `manifest_path` only when
auto-discovery is not appropriate. Their exact arguments and executor behavior
are defined in `packages/core/src/contextunity/core/sdk/bootstrap/helpers.py`.
Use `register_and_start()` only when the high-level wrappers cannot express an
owned requirement.

## 4. Invoke Router

Use the Router SDK client with an explicit graph, tenant-scoped token, and the
payload required by that graph. Inspect the current client surface under
`packages/core/src/contextunity/core/sdk/clients/router/` and the consuming
project's graph tests; do not assume every graph returns a `messages` list.

## 5. Evidence before claiming success

Verify:

1. manifest validation rejects the intended invalid variant;
2. authentication posture is unambiguous and no secret enters generated output;
3. every federated binding resolves before registration;
4. Router accepts the manifest and opens the executor stream when enabled;
5. one bounded graph invocation succeeds with the expected tenant/permission;
6. registration, stream interruption, and denied invocation fail visibly.

Use the consuming project's own `AGENTS.md` for project-specific bootstrap paths
and tests. Update this reference only when the cross-project Core/Router
boundary changes.
