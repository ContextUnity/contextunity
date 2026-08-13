# Architecture Decision Records (ADR) Index

This directory contains the core doctrine of ContextUnity, formalized as Architecture Decision Records (ADRs). These decisions form the non-negotiable architectural principles that govern the platform.

The 2026-07-14 Phase 0–10 alignment clarified the scope of accepted decisions: ADR-0002 defines configuration authority as C0 deployment, C1 project, C2 graph, and C3 node layers; Brain owns durable cognitive memory/evidence rather than every service's state; Wiki-First and Graph-First are complementary retrieval layers; AOT-before-autonomy applies to L3+ autonomous/generated execution; ADR-0014 separates bounded Execution Trace, UDB negative-experience memory, technical telemetry, and domain-owned evidence; ADR-0015 confines application-level payload encryption to external object offload rather than Flat Memory fields; ADR-0016 separates Router-owned bounded GraphRun control from future Worker-owned durable GoalWorkflow state; ADR-0017 fixes the four auth runtime postures, signed project binding, secret ownership, and fail-closed platform/project distinction; ADR-0018 separates execution/trace evidence, Conversation History, protected Trace artifacts and policy-admitted cognitive-memory formation; and ADR-0019 separates local platform and managed MCP Brain lifecycles while preserving explicit vector-search degradation.

* [ADR-0001: Agentic Swarm Ecosystem](0001-agentic-swarm-ecosystem.md)
* [ADR-0002: Manifest-First Architecture](0002-manifest-first-architecture.md)
* [ADR-0003: Inversion of Control / Federated Execution](0003-inversion-of-control-federated-execution.md)
* [ADR-0004: Flat Memory as Medium](0004-flat-memory-as-medium.md)
* [ADR-0005: Hybrid gRPC + Brain](0005-hybrid-grpc-brain.md)
* [ADR-0006: Sandwich Architecture](0006-sandwich-architecture.md)
* [ADR-0007: Governance is not Storage](0007-governance-is-not-storage.md)
* [ADR-0008: Recovery is not Continuity](0008-recovery-is-not-continuity.md)
* [ADR-0009: No-Change is State](0009-no-change-is-state.md)
* [ADR-0010: Wiki-First Compilation](0010-wiki-first-compilation.md)
* [ADR-0011: Graph-First, Vector-Fallback](0011-graph-first-vector-fallback.md)
* [ADR-0012: AOT before L3+ Autonomy](0012-aot-before-l3-autonomy.md)
* [ADR-0013: Extensions do not block core phases](0013-extensions-do-not-block-core-phases.md)
* [ADR-0014: Execution Trace, UniversalDebugBus, and Observability are Separate Authorities](0014-execution-trace-udb-observability-boundary.md)
* [ADR-0015: Encrypt Payloads at the External Object-Offload Boundary](0015-encrypted-external-object-offload.md)
* [ADR-0016: Bounded GraphRun and Durable GoalWorkflow Are Separate Control Authorities](0016-bounded-graph-run-and-durable-goal-workflow.md)
* [ADR-0017: Auth Runtime Postures and Signed Project Binding](0017-auth-runtime-postures-and-signed-project-binding.md)
* [ADR-0018: Execution Evidence and Cognitive Memory Formation Are Separate Pipelines](0018-execution-evidence-and-memory-formation.md)
* [ADR-0019: Local Platform and MCP Brain Lifecycles Are Separate](0019-local-platform-and-mcp-brain-lifecycles.md)
