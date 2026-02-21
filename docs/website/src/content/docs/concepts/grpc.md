---
title: gRPC Contracts
description: Protocol Buffer service definitions that bind the ContextUnity ecosystem.
---

All ContextUnity services communicate via **gRPC** — a high-performance RPC framework using Protocol Buffers for type-safe serialization. The `.proto` files are defined in [ContextCore](https://github.com/ContextUnity/contextcore) and compiled into stubs used by every service.

## Proto File Structure

```
contextcore/protos/
├── context_unit.proto   # ContextUnit message (shared by all)
├── brain.proto          # BrainService RPCs
├── router.proto         # RouterService RPCs
├── worker.proto         # WorkerService RPCs
├── commerce.proto       # CommerceService RPCs
├── shield.proto         # ShieldService RPCs
├── admin.proto          # AdminService RPCs (ContextView)
└── zero.proto           # ZeroService RPCs
```

## Service Definitions

### BrainService

```protobuf
service BrainService {
    rpc QueryMemory(QueryMemoryRequest) returns (QueryMemoryResponse);
    rpc Upsert(UpsertRequest) returns (ContextUnit);
    rpc AddEpisode(AddEpisodeRequest) returns (ContextUnit);
    rpc UpsertFact(UpsertFactRequest) returns (ContextUnit);
    rpc UpsertTaxonomy(UpsertTaxonomyRequest) returns (ContextUnit);
    rpc GetTaxonomy(GetTaxonomyRequest) returns (GetTaxonomyResponse);
    rpc CreateKGRelation(CreateKGRelationRequest) returns (ContextUnit);
    rpc GetProducts(GetProductsRequest) returns (GetProductsResponse);
    rpc UpdateEnrichment(UpdateEnrichmentRequest) returns (ContextUnit);
    rpc UpsertNewsItem(UpsertNewsItemRequest) returns (ContextUnit);
    rpc GetNewsItems(GetNewsItemsRequest) returns (GetNewsItemsResponse);
    rpc UpsertNewsPost(UpsertNewsPostRequest) returns (ContextUnit);
}
```

### RouterService

```protobuf
service RouterService {
    rpc Route(ContextUnit) returns (ContextUnit);
    rpc StreamRoute(ContextUnit) returns (stream ContextUnit);
    rpc ToolExecutorStream(stream ToolMessage) returns (stream ToolMessage);
}
```

### WorkerService

```protobuf
service WorkerService {
    rpc TriggerWorkflow(TriggerWorkflowRequest) returns (ContextUnit);
    rpc GetWorkflowStatus(WorkflowStatusRequest) returns (ContextUnit);
}
```

## Connecting to Services

```python
from contextcore import create_channel_sync
from contextcore import brain_pb2_grpc, router_pb2_grpc, worker_pb2_grpc

# Create channels
brain_channel = create_channel_sync("localhost:50051")
router_channel = create_channel_sync("localhost:50052")
worker_channel = create_channel_sync("localhost:50053")

# Create stubs
brain_stub = brain_pb2_grpc.BrainServiceStub(brain_channel)
router_stub = router_pb2_grpc.RouterServiceStub(router_channel)
worker_stub = worker_pb2_grpc.WorkerServiceStub(worker_channel)
```

## Compiling Protos

After editing any `.proto` file, regenerate Python stubs:

```bash
cd services/contextcore
./compile_protos.sh
```

:::caution[Proto Compatibility Rules]
- **Never** remove or renumber existing fields
- Add new fields as `optional` for backward compatibility
- After editing protos, all downstream services must update their stubs
:::

## Token Transmission

Authorization tokens are passed via gRPC metadata:

```python
metadata = [("authorization", f"Bearer {token.serialize()}")]
response = stub.QueryMemory(request, metadata=metadata)
```

Every service has a `TokenValidationInterceptor` that extracts and verifies the token before the RPC handler runs.
