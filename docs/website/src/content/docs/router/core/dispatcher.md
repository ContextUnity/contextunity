---
title: "Dispatcher Agent"
description: "The universal multi-modal entry point for ContextRouter, capable of dynamically discovering tools and dispatching graphs."
---

The **Dispatcher Agent** is the universal meta-agent serving as the primary entry point for ContextRouter. Instead of hardcoding static graphs for every project, the Dispatcher dynamically discovers all available tools, mounts them to an LLM, and orchestrates executions across different subgraphs.

## Architecture

The Dispatcher runs entirely via the `ContextRouter` service and acts as a central hub for logic execution:

```mermaid
graph TD
    A[gRPC/REST/Python API] --> B[DispatcherService]
    B --> C{Dispatcher Graph}
    C -->|Tool Call| D[Discovered Tools]
    C -->|Graph Call| E[Domain Graphs]
    
    subgraph "Tools"
        D1[Connector Tools]
        D2[Commerce Tools]
        D3[Memory Tools]
        D -.- D1
        D -.- D2
        D -.- D3
    end
    
    subgraph "Graphs"
        E1[RAG Retrieval]
        E2[News Harvester]
        E3[Data Analysis]
        E -.- E1
        E -.- E2
        E -.- E3
    end
```

## Core Features

### 1. Universal Tool Discovery
The Dispatcher automatically discovers and mounts tools from registered modules across the ecosystem:
- **Connector Tools**: Web search, web scraping, File access, RSS fetching, etc. (`contextrouter.modules.connectors`).
- **Commerce Tools**: Product matching, fetching products. (`contextrouter.cortex.graphs.commerce`).
- **Memory Tools**: Reading & writing Working Memory or Episodic Memory from Brain.
- **Privacy & Security Tools**: ContextShield validators and ContextZero standard tools.

```python
from contextrouter.modules.tools import discover_all_tools
tools = discover_all_tools() # Automatically grabs 20+ base tools
```

### 2. Multi-Modal Execution APIs
The Dispatcher translates requests and yields standardized `ContextUnit` protocols, integrating seamlessly over three interfaces:
1. **Python API** (`api/dispatcher.py`): Direct programmatic interactions.
2. **REST API**: HTTP endpoints (`POST /api/dispatcher/invoke`, `POST /api/dispatcher/stream`).
3. **gRPC Service**: The enterprise protocol boundary (`ExecuteDispatcher`, `StreamDispatcher`) protected by SecurityScopes.

### 3. Dynamic Sub-graph Invocation
If a user prompt requires more than a simple tool lookup, the Dispatcher triggers domain-specific subgraphs (like RAG Retrieval or external Project workflows). It forwards the state, intent, and ContextUnit metrics transparently.

## Security & Observability Integration

The Dispatcher relies on two key architectural patterns for enterprise deployment:
* **Token Verification**: Execution is halted unless the gRPC caller presents a `ContextToken` carrying the `dispatcher:execute` permission.
* **Provenance Tracking**: The Dispatcher builds the `chain_of_thought` on the outgoing `ContextUnit`, ensuring complete diagnostic trace visibility in ContextView.
