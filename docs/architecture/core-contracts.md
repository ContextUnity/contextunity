---
title: "Core contracts"
doc_type: architecture
---

# Core contracts

`packages/core` is the shared contract kernel. It must remain independent of
service implementations and extensions.

> [!IMPORTANT]
> Invariant: Services and extensions consume shared Core contracts; Core does
> not import service implementations or optional extensions.

## Owned surfaces

- protobuf contracts and generated stubs in `packages/core/protos/` and
  `packages/core/src/contextunity/core/`;
- SDK models and clients under `sdk/`;
- unified configuration primitives under `config/`;
- tokens, operator auth, tenant policy, documentation contracts, discovery,
  logging, and shared exceptions;
- manifest models and validators.

The canonical exception namespace is `contextunity.core.exceptions`. Services
may translate domain failures at their boundary but should not invent a second
copy of a core contract.

## Dependency direction

Core may depend on general-purpose libraries and generated protobuf modules. It
must not import Router, Brain, Worker, Shield, Forge, or an extension. Services
consume core; extensions consume public platform contracts. Platform code may
not import an extension to make a core feature work.

Configuration loading is layered and pure. Network discovery belongs to an
explicit runtime resolve step, followed by installation of the resolved config
singleton. A YAML/env field with no production reader and caller is dead config,
not a delivered feature.

## Protobuf workflow

Edit contracts in `packages/core/protos/`, then run:

```bash
cd packages/core
./compile_protos.sh
```

The script regenerates all core stubs and normalizes imports/formatting. Do not
maintain manual `sed` recipes in runbooks. Contract and generated code change
together, followed by SDK adapter, service implementation, runtime caller, and
reject-path tests.

## Boundary requirements

- Convert protobuf messages to typed SDK/domain models at adapters.
- Preserve tenant, trace, provenance, and security fields across conversions.
- Validate reserved tenant and documentation policy through shared core helpers.
- Resolve secrets through the supported credential/config layer; never include
  credentials in logs or generated docs.
- Keep optional provider SDKs behind narrow adapters and extras.

Inspect `packages/core/src/contextunity/core/`, `packages/core/protos/`, and
their tests for exact contract details.
