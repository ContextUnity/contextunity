---
id: R-202
title: "Router Bidirectional Channel-Transport Connectors"
doc_type: contract
status: planned
services:
  - router
  - core
release: "0.9"
owners:
  - packages/core/src/contextunity/core/sdk/interfaces.py
  - services/router/src/contextunity/router/modules/connectors/
  - services/router/src/contextunity/router/core/registry.py
  - services/router/src/contextunity/router/core/plugins.py
depends_on:
  - R-103
  - P-205
invariants:
  - "INV-CHANNEL-TRANSPORT-SEPARATION: Bidirectional channel transports implement a closed ChannelTransport contract distinct from ingestion BaseConnector and FlowManager."
  - "INV-CHANNEL-PROJECT-BOUND: Every inbound channel update resolves an authenticated project/tenant binding before invoking registered Router graphs; unverified updates fail closed."
---

# Router Bidirectional Channel-Transport Connectors

## Outcome and Purpose

Introduce a reusable Router-owned bidirectional channel-transport connector category (starting with Telegram) so consumer projects declare channel identity and conversation bindings without building bespoke bot servers or overloading ingestion `BaseConnector`.

---

## Tasks in this milestone

### task: channel-transport-contract-and-lifecycle

```yaml
task_ref: channel-transport-contract-and-lifecycle
target: "Define closed bidirectional ChannelTransport contract and register it under Router connector lifecycle with authenticated project/tenant bindings"
contract_revision: 1
depends_on:
  - R-103
  - P-205
tags: [default]
scope:
  - packages/core/src/contextunity/core/sdk/interfaces.py
  - services/router/src/contextunity/router/modules/connectors/
  - services/router/src/contextunity/router/core/registry.py
  - services/router/src/contextunity/router/core/plugins.py
  - services/router/tests/connectors/
status: planned
invariants:
  - "INV-CHANNEL-TRANSPORT-SEPARATION"
  - "INV-CHANNEL-PROJECT-BOUND"
acceptance_criteria:
  - "GIVEN a registered ChannelTransport binding WHEN an authenticated inbound event arrives THEN Router dispatches the bound registered graph and streams OutboundChannelReply events; unverified or unbound updates fail closed."
subtasks:
  - subtask_ref: channel-transport-interfaces
    title: "Add closed ChannelTransport, InboundChannelEvent, and OutboundChannelReply contracts separate from ingestion BaseConnector"
  - subtask_ref: router-channel-lifecycle-registry
    title: "Manage channel connector startup, health, graceful shutdown, and tenant/project binding resolution in Router registry"
```

### task: telegram-channel-connector

```yaml
task_ref: telegram-channel-connector
target: "Ship reusable Telegram ChannelTransport adapter (webhook + polling) with authenticated project/tenant dispatch and Shield/C0 secret resolution"
contract_revision: 2
depends_on:
  - channel-transport-contract-and-lifecycle
tags: [default]
scope:
  - services/router/src/contextunity/router/modules/connectors/
  - services/router/tests/connectors/
status: planned
invariants:
  - "INV-CHANNEL-PROJECT-BOUND"
acceptance_criteria:
  - "GIVEN mocked Telegram webhook and polling updates WHEN processed by the Telegram ChannelTransport adapter THEN updates execute through Router graph dispatch with secret-safe token resolution; unverified or unbound updates fail closed."
subtasks:
  - subtask_ref: telegram-channel-adapter
    title: "Implement Telegram ChannelTransport (webhook + polling) with Shield/C0 secret resolution"
  - subtask_ref: telegram-channel-contract-tests
    title: "Add unit and webhook/polling dispatch tests proving authenticated routing and fail-closed rejection"
```
