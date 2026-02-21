---
title: Memory System
description: Episodic and entity memory for AI agent context management.
---

ContextBrain provides three types of memory for AI agents:

## Memory Types

```mermaid
graph LR
    subgraph "Semantic Memory"
        SM["Long-term knowledge<br/>Documents, facts, articles"]
    end
    
    subgraph "Episodic Memory"
        EM["Conversation history<br/>Turn-by-turn interactions"]
    end
    
    subgraph "Entity Memory"
        FM["User facts & preferences<br/>Name, language, preferences"]
    end
    
    SM --- EM --- FM
```

### Semantic Memory
Long-term knowledge stored as vector embeddings. This is the main knowledge store — documents, articles, product descriptions, etc. Queried via `QueryMemory`.

### Episodic Memory
Conversation history. Each turn is stored as an episode linked to a session:

```python
# Add a conversation turn
stub.AddEpisode(brain_pb2.AddEpisodeRequest(
    tenant_id="my_project",
    session_id="conv_abc123",
    role="user",
    content="What is RAG?",
))

stub.AddEpisode(brain_pb2.AddEpisodeRequest(
    tenant_id="my_project",
    session_id="conv_abc123",
    role="assistant",
    content="RAG stands for Retrieval-Augmented Generation...",
))
```

Episodic memory is scoped by `session_id` and `tenant_id`, enabling agents to recall previous conversation context.

### Entity Memory
Persistent facts about entities (users, organizations, preferences):

```python
# Store a user preference
stub.UpsertFact(brain_pb2.UpsertFactRequest(
    tenant_id="my_project",
    entity_id="user_123",
    fact_type="preference",
    key="language",
    value="Ukrainian",
))
```

Entity facts persist across sessions and are automatically injected into agent context when relevant.

## Memory in the Agent Loop

```mermaid
sequenceDiagram
    participant User
    participant Router as ContextRouter
    participant Brain as ContextBrain

    User->>Router: "Remember I prefer Ukrainian"
    Router->>Brain: UpsertFact (entity=user_123, key=language, value=Ukrainian)
    Brain-->>Router: Stored
    Router-->>User: "Got it!"

    Note over User,Brain: Later conversation...

    User->>Router: "Translate this text"
    Router->>Brain: QueryMemory + GetFacts (entity=user_123)
    Brain-->>Router: Facts: {language: Ukrainian}
    Router->>Router: Generate (with language preference)
    Router-->>User: Translation in Ukrainian
```
