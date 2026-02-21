# ContextUnity Ecosystem: Full Overview and Roadmap

## 1. Vision: The Digital Entity

**ContextUnity** is not just a collection of services, but a modular ecosystem for building autonomous AI systems that act as a "Digital Entity". It combines memory (Brain), reasoning (Router), actions (Worker), and domain expertise (Commerce) into a single cohesive organism.

The core idea is the transition from simple chatbots to autonomous agents that possess long-term memory, can execute complex tasks in the background, and are deeply integrated into business processes.

---

## 2. System Components

The ecosystem consists of peer services, each responsible for a specific aspect of the system's "consciousness".

### 🧠 ContextBrain (Knowledge & Memory)
**Role:** Sovereign memory and Knowledge Graph.
**Functionality:**
- Vector data storage (Vector Store) and semantic search.
- Construction and maintenance of the Knowledge Graph.
- RAG (Retrieval-Augmented Generation) engine.
- ETL pipelines for document loading and indexing.
**Technologies:** Postgres + pgvector, LanceDB, GraphRAG.

### 🔀 ContextRouter (Reasoning & Orchestration)
**Role:** AI Gateway and decision-making center.
**Functionality:**
- Agent orchestration (via LangGraph).
- Request routing to LLMs (OpenAI, Anthropic, Gemini).
- Semantic request caching.
- Voice assistant (STT/TTS).
**Technologies:** FastAPI, LangGraph, Redis.

### 🛍️ ContextCommerce (Domain Expertise)
**Role:** E-commerce platform and host for business agents.
**Functionality:**
- Product information management (PIM), orders, and customers.
- Integration with external providers.
- Admin panel for content management.
- Data enrichment agents (Gardener, Matcher).
**Technologies:** Django, Oscar, Wagtail.

### ⚙️ ContextWorker (Action & Execution)
**Role:** The "Hands" of the system — performing background and heavy tasks.
**Functionality:**
- Data scraping and price list processing (Harvester).
- Running periodic tasks (Cron).
- Isolated code execution (Code Interpreter).
- Ensuring reliability of long-running processes (Durable Workflows).
**Technologies:** Python, Temporal.io, APScheduler.

### Shield & Zero

- **🛡️ ContextShield:** Security, prompt injection protection, and action auditing (Rust).
- **🎭 ContextZero:** Privacy, data anonymization, and persona management.

---

## 3. Interaction and Connections

Components communicate with each other using strictly defined protocols, forming a unified mesh network.

### Protocols
1.  **gRPC:** The main protocol for fast cross-service communication (defined in `contextcore`).
2.  **ContextUnit:** Universal message format carrying data, metadata, and Chain of Thought history.
3.  **ContextToken:** Security token for cross-service request authorization.

---

## Roadmap & Status

Below are the ecosystem-wide active priorities based on recent plan updates.

### 🟢 Done

- **Core & Protobufs:** ContextUnit unification, protocol implementation, migration parity.
- **Security Enforcements:** Ed25519 signing, Token validation, KMS HSM integration.
- **Agent Orchestration:** Gardener architecture, Dispatcher security improvements, trace handling.
- **Privacy:** PII masking gateway, persona engine proxy.

### 🟡 Planned / In Progress

- **Router Plugins:** Agent architecture using a plugin manifest with capability isolation (~60% implemented).
- **ContextShield Performance:** Migrating critical paths to Rust/PyO3 for high-throughput AI Firewall operations.
- **Cross-Component Unity:** Auto-registration of components, idempotent deploy playbooks, and Temporal.io database configuration for unified task management.
- **Enterprise Analytics:** BI dashboarding.
