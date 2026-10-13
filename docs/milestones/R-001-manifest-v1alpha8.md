---
id: R-001
title: "Router manifest domains and toolkit identity"
doc_type: contract
repository: contextunity
project: contextunity
status: planned
owners:
  - packages/core/src/contextunity/core/manifest/
invariants:
  - "INV-MANIFEST-DOMAINS: contextunity.project.yaml parses through typed Router domains. router.config.policy is not a public wrapper."
  - "INV-TOOLKIT-IDENTITY: A toolkit tool identity is ToolkitName.tool_name."
depends_on: []
---

# Router manifest domains and toolkit identity

## Outcome and purpose

Admit the manifest plan `H-platform-manifest-v1alpha8-config-shape` for the commerce release.
Core owns the typed project manifest. Router consumes the generated bundle. Observability decommission and operator exporter profiles stay in that plan until a later slice.

## Tasks in this milestone

### task: router-domains

```yaml
task_ref: router-domains
target: Parse Router manifest domains as typed fields and reject the public router.config.policy wrapper
proof_policy: seam-test-first
scope:
  - packages/core/src/contextunity/core/manifest/
  - packages/core/tests/manifest/test_policy_contract.py
```

### task: toolkit-identity

```yaml
task_ref: toolkit-identity
target: Project toolkit tools as ToolkitName.tool_name through bundle generation
proof_policy: seam-test-first
depends_on:
  - router-domains
scope:
  - packages/core/src/contextunity/core/manifest/generators.py
  - packages/core/src/contextunity/core/sdk/toolkit.py
```
