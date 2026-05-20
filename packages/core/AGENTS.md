# ContextCore — Agent Instructions

Kernel package of the platform containing shared types (`ContextUnit`, `ContextToken`), gRPC contracts, signing backends, authorization engine, service SDKs, and exceptions.

## Always-On Invariants

1. **Pure Infrastructure (Zero Business Logic)**: Core must remain completely generic. Never reference specific project domains (e.g. nszu, traverse), tenant IDs, or product-specific schemas in code.
2. **Strict Dependency Bound**: Heavy dependencies (e.g., encryption backends, KMS clients) must be loaded lazily to keep the core package load times minimal.
3. **Protobuf Evolution Policy**: If you modify any `.proto` file in `protos/`, you MUST immediately run:
   ```bash
   uv run python scripts/build_protos.py
   ```
   Never modify generated `*_pb2.py` or `*_pb2_grpc.py` files directly.
4. **Exception Hierarchy**: All exceptions must inherit from `ContextUnityError`. Map all gRPC endpoints to standard codes using the centralized `ErrorRegistry`.
5. **Config Isolation**: All environment variables and settings must be accessed via centralized configs (`SharedConfig` or `SharedSecurityConfig`). No bare `os.getenv()` in logic files.
6. **Universal Envelope**: All gRPC RPC handlers must use `ContextUnit` as the universal envelope message. Domain-specific data resides in the `payload` dictionary.

## Primary Skill Routing

Choose at most **1 primary skill** based on the target task:
- **Adding/Editing protobuf schemas** → `proto-change`
- **Core exceptions or registry changes** → `core-contract-change`
- **Type definitions / Pydantic validation** → `type-validation`
- **Security interceptors / Authz engine changes** → `security-implementation`
- **File additions / structural updates** → `mempalace-files-changed`

## Workflow Routing Table (Slash Commands)

- **Documentation Standards** → [/documentation-standard](file:///.agents/workflows/documentation-standard.md)
- **gRPC Brain Client SDK** → [/brain-sdk](file:///.agents/workflows/brain-sdk.md)
