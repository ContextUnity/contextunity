# Manifest-Driven Federated Tool Execution (BiDi Stream)

> **Status**: ACTIVE PLAN
> **Created**: 2026-02-18
> **Updated**: 2026-04-01
> **Priority**: HIGH
> **Scope**: Cross-cutting — Router, Core, All Projects

---

## 0. Executive Summary

**Manifest-Driven Federated Tool Execution** (Inversion of Control) transforms ContextRouter from a monolith that executes everything into a **Cognition Orchestrator**. The Router decides *what* to do, while the tenant projects decide *how* to execute it safely within their own boundaries.

Instead of passing sensitive credentials (like database DSNs) to the Router, projects declare their capabilities via `contextunity.project.yaml` and establish a **bidirectional gRPC stream** with the Router. The Router pushes execution Intents, and the project executes them locally, returning the results.

### Key Tenets
- **Zero-Knowledge Execution**: The Router never touches the project's database or holds its DSN.
- **Manifest-First**: All federated tools are explicitly declared in the project's YAML manifest with `execution: federated`.
- **Outbound Streams**: Projects open outbound gRPC streams to the ContextUnity cloud, bypassing the need for inbound firewall exceptions.
- **Blast Radius Control**: Validation and execution happen within the project's process, allowing the project to enforce strict security boundaries (e.g., read-only database connections).

---

## 1. Architecture Flow

1. **Manifest Registration**: On startup, the project SDK parses `contextunity.project.yaml`. It compiles the tool definitions and sends a registration payload to the Router. No credentials are included in this payload.
2. **BiDi Stream Establishment**: The project SDK immediately opens a long-lived bidirectional gRPC stream to the Router, announcing itself as ready to handle execution requests for its declared federated tools.
3. **Intent Dispatch**: When the LLM decides to use a federated tool (e.g., executing a SQL query), the Router routes the payload down the BiDi stream instead of attempting to execute it locally.
4. **Local Execution**: The project SDK receives the payload, hands it to the locally registered `@federated_tool` function, executes the logic against its local infrastructure, and streams the result back.

---

## 2. Use Cases Unlocked

### Enterprise On-Premise Integration
Deploy a lightweight container in the corporate network. The container opens an outbound stream to the ContextUnity cloud. The Router orchestrates intelligence, but all database transactions execute locally. This eliminates massive CISO objections regarding inbound ports and credential sharing.

### Bring Your Own Compute (BYOC)
For heavy processing tasks that do not require LLM reasoning (like bulk taxonomy categorization or image processing), the Router delegates the work via the BiDi stream to the project's infrastructure. ContextUnity acts purely as the cognitive brain.

### End-User Human-in-the-Loop (HITL)
Because the execution is handed back to the project process, the project can intercept critical Intents (e.g., "delete user", "send invoice"), push an approval notification to the end-user UI, and hold the BiDi stream until the human approves or rejects the action.

---

## 3. Stream Protocol Actions

The stream utilizes the native ContextUnit protobuf payload with explicit action tags.

**Project to Router (Outbound):**
- `ready`: Announces the project ID and available tool signatures.
- `result`: Returns the payload of a successfully executed Intent.
- `error`: Returns execution failure context.
- `heartbeat`: Keep-alive pings.

**Router to Project (Inbound to Stream):**
- `execute`: Delivers the invocation Intent (tool name, arguments).
- `keepalive`: Acknowledgment signals.

---

## 4. Security Model

- **DSN Isolation**: Database connections are maintained solely by the project.
- **Registration Auth**: Regulated by the `tools:register` scope within the `ContextToken`.
- **Stream Auth**: Regulated by the `tools:execute` scope.
- **Tool Confinement**: Federated tools only execute if explicitly defined in the project manifest `contextunity.project.yaml`. If an LLM hallucinates an unknown tool, it is blocked at the Router validation layer.
- **TLS**: Stream operates over the existing mTLS-hardened gRPC infrastructure.

---

## 5. Future Phases

### Universal Capability Discovery
Extend federated execution beyond simple stateless tools. Allow projects to federate long-running workflows, where the Router offloads heavy coordination to the project's local Temporal worker cluster instead of a synchronous BiDi stream.

### Native CLI Executors
Develop a standalone binary that developers can run locally, which establishes a BiDi stream and exposes local shell execution or filesystem access safely to the cloud Router for AI-assisted operations.
