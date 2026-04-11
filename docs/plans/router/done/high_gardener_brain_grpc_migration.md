# gardener to brain grpc migration plan

## objective

Move Gardener retrieval/write paths from direct storage access to ContextBrain gRPC contracts.

## required changes

- replace direct data access in Gardener nodes with BrainClient calls
- preserve `ContextUnit` trace and security metadata
- enforce token propagation through Router graph execution

## done criteria

- no direct storage bypass remains in Gardener graph paths
- all knowledge operations use Brain gRPC
- integration tests validate access control and trace propagation
