---
name: router-integration
description: Connect a consumer project to ContextRouter through the current manifest and SDK.
---

# Router Integration

`packages/core` owns manifest/bootstrap/client contracts and `services/router`
owns registration and graph execution. External projects connect to Router, not
directly to Brain, Shield, or Zero.

Start from `packages/core/src/contextunity/core/manifest/examples/contextunity.project.yaml`
and validate against `packages/core/src/contextunity/core/manifest/models.py`.
Use the current Router SDK client with an explicit graph and tenant-scoped token.
Register federated tools before bootstrap, and inspect the live bootstrap helpers
and client modules instead of copying a method list here.

Prove manifest rejection, authentication posture, federated binding resolution,
Router registration, one bounded graph invocation, and visible registration,
stream-interruption, and denied-invocation failures.
