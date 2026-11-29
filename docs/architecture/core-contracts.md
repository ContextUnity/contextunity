---
title: "Core contracts"
doc_type: architecture
---

# Core contracts

`packages/core` is the shared contract kernel. It must remain independent of
service implementations and extensions.

> [!IMPORTANT]
> - INV-CORE-SHARED-LEAF: Services and extensions consume shared Core contracts ([`ServiceConfig`](../../packages/core/src/contextunity/core/config/models.py), [`to_protobuf`](../../packages/core/src/contextunity/core/sdk/contextunit.py), [`TokenBuilder`](../../packages/core/src/contextunity/core/tokens.py)); Core never imports monorepo services/CLI/Django (enforced by `ARCH-CORE-LEAF` in `.acdd/lint/rules.yaml`) or external domain extensions (enforced by `INV-PLATFORM-NO-EXTENSION-COUPLING` in [platform-boundary.md](platform-boundary.md)).
> - INV-CORE-CONFIG-NO-NETWORK: Configuration loading via [`load_service_config`](../../packages/core/src/contextunity/core/config/factory.py) performs zero network or mesh probes (it reads local YAML/dotenv files and may synchronize `CU_CONFIG_DIR` in `os.environ`); network discovery runs only in an explicit runtime resolve step.

## Key symbols and inputs/outputs

| Symbol | Role | Inputs / Outputs |
|---|---|---|
| [`ServiceConfig`](../../packages/core/src/contextunity/core/config/models.py) | Base typed service configuration | YAML + env overrides -> validated Pydantic `ServiceConfig` |
| [`load_service_config`](../../packages/core/src/contextunity/core/config/factory.py) | Layered C0 config loader (network-free) | `(cls, service_name, env_mappings)` -> validated config instance (loads local dotenv; may set `CU_CONFIG_DIR`) |
| [`to_protobuf`](../../packages/core/src/contextunity/core/sdk/contextunit.py) / [`from_protobuf`](../../packages/core/src/contextunity/core/sdk/contextunit.py) | `ContextUnit` wire conversion methods | Envelope fields (`unit_id`, `trace_id`, `parent_unit_id`, `modality`, `payload`, `provenance`, `chain_of_thought`, `metrics`, `security`, `created_at`) <-> protobuf wire |
| [`TokenBuilder`](../../packages/core/src/contextunity/core/tokens.py) | Token minting & attenuation | Principal, tenant, scopes -> unsigned `ContextToken` object (wire signing happens via [`serialize_token`](../../packages/core/src/contextunity/core/token_utils/serialization.py)) |
| [`get_grpc_status_code`](../../packages/core/src/contextunity/core/grpc_error_classification.py) | Canonical error-to-gRPC mapping | `ContextUnityError` -> `grpc.StatusCode` |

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

Configuration loading is layered and network-free (reading local YAML/dotenv files and optionally setting `CU_CONFIG_DIR` in `os.environ`). Network discovery belongs to an explicit runtime resolve step, followed by installation of the resolved config singleton. A YAML/env field with no production reader and caller is dead config, not a delivered feature.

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
