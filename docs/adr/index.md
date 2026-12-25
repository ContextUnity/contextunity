---
title: "Architecture Decision Records (ADR) Index"
doc_type: adr
---

# Architecture Decision Records (ADR) Index

This directory records the accepted architecture decisions that govern the current ContextUnity system.

## Current decision summary

### Configuration and ownership

`ADR-0002` defines configuration authority from deployment through project,
graph, and node scope. Brain owns durable memory and evidence records; Router
owns graph execution.
### Compilation and retrieval

Wiki-first compilation and graph-first retrieval work together under
`ADR-0010` and `ADR-0011` when Router's default-off graph-first gate is enabled.

### Evidence, execution seams, and model architecture

`ADR-0014` separates Execution Trace,
UniversalDebugBus, technical telemetry, and domain evidence. `ADR-0015` records a
design-only general-purpose external object protection boundary; it does not
describe the separate trace-artifact archive or a general-purpose upload or
download path. `ADR-0016` separates bounded Router graph-run control from durable
workflow state. `ADR-0017` defines authentication postures, signed project
binding, service-to-Shield caller token propagation, and domain authority boundaries. `ADR-0018` separates execution evidence from policy-admitted memory
formation. `ADR-0019` codifies the Router model hierarchy, providers, and capability-based
tool dispatch. `ADR-0020` establishes the embedded SDK runtime, single-worker election, and
host framework contract boundaries. `ADR-0021` establishes the `v1alpha10` manifest schema,
first-class standalone tools (`router.tools`), and the `ExecuteTool` direct execution seam.
`ADR-0022` codifies unified modality-agnostic model pools, dynamic execution strategies
(`fallback`, `first_win`, `parallel`), 3-level budget hierarchy, and the decomposition
of `ModelInvocationGateway`. `ADR-0023` establishes the unified authoritative model catalog
as SSOT, four-tier LLM capability hierarchy with frontier isolation, execution service tiers (Fast mode multipliers),
manifest pool modality typing (`type: llm | classifier | embedding`), native embeddings, and zero-cost local execution.
`ADR-0025` defines the unified testing architecture across four test tiers, co-located `*.testing`
subpackages for extension inheritance, unit-test factory/matrix conventions, and ratcheted ACDD lint guards.

## Accepted decision records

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
* [ADR-0014: Execution Trace, UDB, and Observability Boundaries](0014-execution-trace-udb-observability-boundary.md)
* [ADR-0015: Protect Payloads at the External Object Boundary](0015-encrypted-external-object-offload.md)
* [ADR-0016: Bounded GraphRun and Durable GoalWorkflow Are Separate Control Authorities](0016-bounded-graph-run-and-durable-goal-workflow.md)
* [ADR-0017: Auth Runtime Postures and Signed Project Binding](0017-auth-runtime-postures-and-signed-project-binding.md)
* [ADR-0018: Execution Evidence and Cognitive Memory Formation Are Separate Pipelines](0018-execution-evidence-and-memory-formation.md)
* [ADR-0019: Router Model Hierarchy, Providers, Configuration, and Tool Capability Dispatch](0019-router-model-hierarchy-providers-and-capability-dispatch.md)
* [ADR-0020: Embedded SDK Runtime, Single-Worker Election, and Host Framework Contract Boundaries](0020-embedded-sdk-runtime-and-host-framework-contracts.md)
* [ADR-0021: Manifest v1alpha10, Standalone Tools, and Direct Tool Execution Seam](0021-manifest-v1alpha10-standalone-tools-and-direct-execution.md)
* [ADR-0022: Unified Model Pools, Dynamic Execution Strategies, and Gateway Decomposition](0022-unified-model-pools-execution-strategies-and-gateway-decomposition.md)
* [ADR-0023: Authoritative Model Pricing Catalog, Multimodal Capability Tiers, and Manifest Pool Typing](0023-unified-model-catalog-multimodal-tiers-and-pool-manifest-integration.md)
* [ADR-0024: `contextunity` as the Control Centre Over Installed Services, Named Targets, and Light/Full Run Modes](0024-single-platform-command-targets-and-run-modes.md) (proposed)
* [ADR-0025: Unified Testing Architecture — Harnesses, Unit Factories, Extension Inheritance, and ACDD Lint Guards](0025-unified-testing-architecture-harnesses-factories-and-lint-guards.md) (proposed)
