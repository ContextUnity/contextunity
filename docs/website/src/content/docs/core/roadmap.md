---
title: "Architecture Roadmap & Future Plans"
description: "A transparent overview of upcoming high-priority architectural shifts across the ContextUnity open-source ecosystem."
---

The ContextUnity ecosystem is constantly evolving. While the foundational modules (`ContextCore`, `ContextRouter`, `ContextBrain`, and `ContextShield`) have stable functionalities documented in their respective sections, several critical enhancements exist either as *partially implemented* foundations or *future proposals* on our open-source roadmap.

Below is the trajectory for the next major releases across the ContextUnity modules.

---

## 🏗️ Partially Implemented

### 1. ContextRouter: Plugin Architecture
**Status**: Partial | **Scope**: `ContextRouter`

**Current State**: 
The Router natively supports an eager-loaded internal module system. Tool scanning dynamically discovers internal packages (like RAG tools, Semantic Memory, and Privacy components) by iterating through core directories and seamlessly registering `BaseTool` abstractions at runtime.

**Future Delta**:
- **YAML Manifests**: We are implementing formal YAML manifests (`plugin.yaml`) validating backward compatibilities prior to loading third-party community code.
- **Capability Sandboxing**: Implementing an explicit `PluginContext` layer ensuring third-party extensions cannot maliciously access ambient network variables or sensitive APIs without overt capability declaration.

### 2. ContextZero: Privacy Proxy & Persona Engine
**Status**: Partial | **Scope**: `ContextZero`

ContextZero acts as a standalone PII masking gateway, ensuring sensitive data (medical, financial) never hits external LLM APIs.
- **Current State**: Deterministic and symmetric token-based reversible PII redaction natively integrated with Router agents via Guard tools.
- **Future Delta**: Extending the **Persona Engine** to synthesize contextual impersonations securely across simulated test environments without compromising source integrity.

### 3. Lexicon AI Expansion (Commerce)
**Status**: Phase 1 Implemented | **Scope**: `ContextCommerce`

Lexicon currently drives SEO descriptions and structural entity extraction across e-commerce products synchronously. Upcoming phases shift its capability footprint:
- **Phase 2 (Multi-Language)**: Dynamic LangGraph translation nodes synchronizing base locales into secondary languages inherently.
- **Phase 5 (Multi-Modal Vision)**: Embedding Image-aware logic pipelines interpreting product photography as reasoning context to augment generated descriptions dynamically.

---

## 🔮 Planned Enhancements

### 1. ContextWorkshop: Pipeline Factory, Compiler & DevTools MCP
**Status**: Planned | **Scope**: `ContextWorkshop`

A dedicated visual and programmatic meta-compiler turning declarative YAML configuration blueprints into executable Temporal AI code.
- **DSL Compilation**: Transforming inputs like `source` (IMAP/Webhook) → `transform` (Zero PII mask) → `agent` (LangGraph reasoning) directly into generated Python scripts natively wrapped with Temporal properties.
- **Autonomous Deployments**: Native integration backing automated `docker-compose.yml` or Pulumi infrastructure deployments directly via an LLM.
- **Cross-Cutting DevTools MCP**: Exposing a Model Context Protocol (MCP) server managing the ingestion of technical documentation into ContextBrain, measuring staleness, and allowing agents to trigger linters or formatters autonomously.

### 2. ContextSpatial: Voice-AI & LiveKit Telephony
**Status**: Planned | **Scope**: `ContextSpatial`

Evolving ContextUnity beyond text-based capabilities by embedding a fully bidirectional WebRTC streaming backend.
- **LiveKit Integration**: Providing an ultra-low latency real-time proxy connecting browser/mobile microphones natively into an executing ContextRouter session utilizing OpenAI Realtime APIs or Gemini Bidi-streams.
- **State Fluency**: The agent directly manipulates ContextBrain's Semantic Memory via TTS/STT interrupts dynamically.

### 3. Ephemeral Docker Sandboxes & Always-On Dispatcher
**Status**: Planned | **Scope**: `ContextWorker` / `ContextShield`

Shifting towards a unified Always-On Dispatcher requires hardened zero-trust mechanisms for executing arbitrary tool logic emitted by LangGraph endpoints:
- **RunSandboxWorkflow (ContextWorker)**: A durable Temporal workflow designed to launch transient Docker Linux containers (`python:3.13-slim`). Arbitrary logic runs inside an isolated, network-disabled environment safely isolated from the host cluster.
- **HITL Verification (ContextShield)**: Establishing a defined `ToolRisk` enumeration (e.g., `ToolRisk.CONFIRM`). Destructive commands pause the routing pipeline, deferring to a Human-in-the-Loop decision gateway served securely on ContextView admin panels.

### 4. Rust/PyO3 Performance Core
**Status**: Planned | **Scope**: `ContextShield`

ContextShield evaluates every conversational execution layer, enforcing privacy masking, injection validations, and jailbreak preventions iteratively using powerful regex libraries. 
To accommodate massive-scale deployments synchronously, processing bottlenecks will be relieved by rewriting core validation classes into a compiled **Rust Crate (`contextshield-rs`)**.
- Uses the `Aho-Corasick` algorithm for single-pass multi-pattern scanning.
- **Target Metrics**: Benchmarking 10x-50x performance increases, natively exposed back to Python orchestrators invisibly by compiling PyO3 native wheels.

### 5. Secrets Vault & Pluggable Encryption Engine
**Status**: Planned | **Scope**: `ContextShield`

ContextShield will expand into a fully unified Secrets Management platform, enforcing `ContextToken` authorization before allowing access to API keys.
- **Shared Encryption Protocol**: Merging PII masking algorithms with data-at-rest encryption backends securely.
- **Modern At-Rest Encryption**: Implementing [age (X25519)](https://age-encryption.org/) and Google Cloud KMS Transit backends to secure PostgreSQL vault stores independent of instance configuration.

### 6. Tailscale Service Mesh
**Status**: Planned | **Scope**: `ContextCore` / Infrastructure

The microservices cluster currently binds dynamically via explicitly provisioned IP addresses.
- **Implementation**: Enforcing a secure, managed topology utilizing **Tailscale MagicDNS** to unify intra-node connection mappings natively, dropping brittle `.env` hardcoded host addresses and paving the way for transparent Health Checks combined with ContextShield mTLS layers.
