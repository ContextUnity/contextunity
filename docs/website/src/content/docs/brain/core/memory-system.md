---
title: "Agent Memory System (5-Layer)"
description: "How ContextUnity provides temporal persistence and agent reasoning continuity through a 5-tier Unified Memory Architecture."
---

When autonomous Agents interface via ContextRouter, they lack intrinsic native memory across continuous execution runs. Rather than maintaining massive rolling conversational context windows scaling infinitely in the active session, ContextUnity implements a **5-Layer Agent Memory System** embedded in `ContextBrain`.

This structure separates fast, semantic, and rigid memory spaces for hybrid usage.

## The Memory Layers

```
Layer 1: Working Memory (Redis)
Layer 2: Episodic Memory (Postgres)
Layer 3: Semantic/Fact Memory (Postgres pgvector)
Layer 4: Procedural Memory (Postgres - Tools)
Layer 5: Enterprise Declarative (Postgres - RAG DB)
```

### 1. Working Memory (Hot State)
**Managed By**: ContextRouter
**Storage**: Redis
**Purpose**: Transient, session-scoped key-value state store directly controlled by the LangGraph execution agents. It captures intermediate reasoning, sub-task tracking, or fast user preferences specific to an active task (accessed via tools inside `router/modules/tools/redis_memory.py`).
**Latency**: Sub-millisecond. Dropped when the session expires based on strictly configurable TTL constraints.

### 2. Episodic Memory (Recent History)
**Storage**: PostgreSQL (`episodic_events` Table)
**Purpose**: Summarized "What happened during our last interaction".
Instead of keeping 40 interaction turns directly in the Prompt Context, an agent utilizes an internal LLM summarization hook to compile a `ContextUnit` into an **Episode**. These episodes are queried later to establish conversational intent without burning significant tokens.

### 3. Semantic Memory (Facts)
**Storage**: PostgreSQL RAG vector embeddings (`agent_facts` / `knowledge_nodes`)
**Purpose**: Permanent "What I know about X".
This includes user preferences, learned constraints, or dynamic variables like `"User works at Company A"`. These are vectorized for hybrid retrieval and continuously appended natively during `extract_facts` agent reasoning tools.

### 4. Procedural Memory
**Storage**: PostgreSQL & Configs
**Purpose**: "How do I accomplish X task?".
This handles permissions and `SecureTool` metadata dynamically injected into the Router configuration so the Agent comprehends its capabilities contextually.

### 5. Declarative Memory (Corpus)
**Storage**: PostgreSQL (`knowledge_nodes`, `knowledge_edges`)
**Purpose**: Authoritative Domain Knowledge.
The actual massive corpus documents, wikis, standard operating procedures, and Knowledge Graph inferences generated natively via the Ingestion Pipeline.

## Memory Compilation (The Context Unit)

When a `ContextRouter` triggers a new execution run, it does not query each memory mechanism directly.

Instead, the `BrainClient SDK` compiles a composite context dynamically utilizing the **`compile_context`** gRPC RPC.
1. The Brain receives a query, retrieving the user's `tenant_id` and `session_id`.
2. It fetches all active Working Memory states.
3. It limits the Episodic logs to the Top 3 recent summaries.
4. It executes a Semantic Search to extract 5 highly relevant Background facts.
5. The combined payload is attached natively to the LangGraph execution space, equipping the agent with synthesized awareness directly out of the box.
