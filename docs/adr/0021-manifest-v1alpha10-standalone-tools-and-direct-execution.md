---
title: "ADR-0021: Decoupled Standalone Tool Execution Seam and Manifest Contract Boundary"
doc_type: adr
status: accepted
date: 2026-10-18
---

# ADR-0021: Decoupled Standalone Tool Execution Seam and Manifest Contract Boundary

## Context

ContextRouter originally coupled all model-driven capabilities to stateful workflow graphs (`router.graph`). In this topology, every execution required graph compilation, node state transitions, checkpointing, and terminal verdict evaluation. 

When applied to discrete, stateless operations—such as SKU classification, entity normalization, or single-turn vector transformations—this architecture introduced severe design defects:

1. **Stateful Graph Overhead for Stateless Invocations**: Discrete tool callers had to execute through an artificial single-node graph (e.g. `__start__ -> classify -> __end__`), incurring graph initialization, state checkpointing, and verdict evaluation overhead for simple request-response operations.
2. **Schema Impedance Mismatch**: Project manifests (`contextunity.project.yaml`) were forced to declare empty or synthetic graph topologies when their actual requirement was solely to expose discrete tools or classification endpoints.
3. **Absence of a Direct Invocation Seam**: Router's gRPC ingress lacked a dedicated, lightweight RPC for point-in-time tool execution, forcing callers to fabricate synthetic `ExecuteAgentPayload` envelopes.
4. **Permissive Ingress Security**: Invoking tools via graph nodes risked leaking execution scope (`router:execute_node`) or bypassing token attenuation.

---

## Decision

### 1. Dual Ingress Topology: Stateful Graphs vs. Stateless Standalone Tools

Router establishes a dual-seam execution topology:
- **Stateful Workflows (`ExecuteAgent`)**: Multi-step, agentic, checkpointed LangGraph workflows governed by graph runners, memory formation, and verdict evaluation (ADR-0016, ADR-0018).
- **Stateless Standalone Tools (`ExecuteTool`)**: Direct, low-latency execution seam for discrete platform and federated tools without graph compilation, checkpointing, or node traversal.

### 2. Declarative Tool Contract Boundary (`router.tools`)

In manifest schema `v1alpha10`, standalone tools are first-class architectural entities declared under `router.tools:`:

- **Optional Workflow Graph**: When a project only exposes discrete tools, `router.graph:` is entirely optional.
- **Mandatory Declaration Boundary**: Every tool invoked via `ExecuteTool` MUST resolve to an explicit declaration in `router.tools` (or project root `standalone_tools`). Direct invocation of undeclared platform tools (`platform:<name>`) without a manifest declaration is rejected fail-closed with `ConfigurationError` to prevent sandbox escapes and unmetered execution.
- **Declarative Tool Binding**: Tools declare their backing implementation (`tool: platform:<binding>` or `federated:<binding>`), instructions, and model binding.
- **Model Confinement**: A tool binds either to a specific model (`model`, `model_secret_ref`) or to a declared pool (`pool`). This establishes a strict, compile-time contract boundary: callers cannot invoke models outside the declared tool specification.

### 3. The `ExecuteTool` RPC Architecture

Router exposes a dedicated, typed gRPC seam:
`rpc ExecuteTool(ContextUnit) returns (ContextUnit)`

The execution lifecycle enforces the following architectural invariants:

1. **Authentication & Token Attenuation**:
   - The ingress boundary validates the caller's SPOT `ContextToken`, requiring `router:execute_tool` (or parent `router:execute`). It strictly denies `router:execute_node` access.
   - The handler derives `tenant_id` from the caller token and verifies project binding fail-closed: tokens cannot execute tools against unbound projects (ADR-0017).
   - The handler generates an attenuated downstream execution token with `agent_id = "tool:<tool_name>"`, injecting it into the execution context (`__token__`) to preserve tenant and security clamping.

2. **Fail-Closed Model and Pool Confinement**:
   - If a tool references a pool, the pool must exist and contain non-empty candidate models. If the caller supplies a runtime model override, it must belong to the pool's admitted candidates. Any unauthorized candidate triggers immediate `ConfigurationError` (gRPC `FAILED_PRECONDITION`) before model instantiation.
   - If a tool is pinned to a specific model, caller overrides conflicting with the pin are rejected fail-closed.
   - Declared credential references (`model_secret_ref`) are resolved and forwarded to provider factories via Shield capability paths (`shield_key_name`), preventing cross-provider credential bleed.

3. **Runtime Evidence & Governance Parity**:
   - Although stateless, standalone tool execution maintains complete governance parity with graph runs: each invocation is bound to a `RunRecorder`, emits an immutable `TerminalTraceSnapshot`, and persists to Brain before completing (ADR-0014, ADR-0022).

---

## Consequences

### Positive
- **Low Latency & High Throughput**: Eliminates graph compilation, state checkpointing, and verdict evaluation overhead for discrete operations.
- **Clean Manifest Contracts**: Projects declare only the tools they expose; artificial graph modeling is eliminated.
- **Robust Security Boundaries**: Attenuated SPOT tokens, strict permission separation (`execute_tool` vs `execute_node`), and fail-closed pool confinement prevent unauthorized model usage.
- **Uniform Governance**: Direct tool execution produces canonical trace evidence and respects project budget ceilings.

### Neutral / Negative
- Router maintains dual execution lifecycles: stateful graph execution and stateless tool execution.
- Tool declarations must define explicit model or pool bindings to guarantee confinement.
