---
title: "Gardener Enrichment Subgraph"
description: "How the Gardener agent automatically categorizes products and enriches their specifications using a dual-mode (Batch + Agentic) architecture."
---

**Gardener** is a specialized LangGraph subgraph integrated inside `ContextRouter`. It enriches raw products from the Commerce database with proper taxonomy classifications, Named Entity Recognition (NER), extracted parameters, and links to the internal Knowledge Graph.

The Gardener enrichment system uses a **Hybrid Approach**, balancing extremely low-latency deterministic tagging (for obvious cases) with deep LLM reasoning (for ambiguous hardware/products).

## Architecture & Flow

```mermaid
graph TD
    A[Raw Unmapped Product] --> B{Mode Selection}
    
    B -->|Confidence > 0.7| C[Batch Mode Pipeline]
    B -->|Confidence < 0.7| D[Agentic Mode ReAct]
    
    subgraph "Batch Mode (Deterministic)"
        C --> C1[classify_taxonomy]
        C1 --> C2[extract_ner]
        C2 --> C3[update_kg]
        C3 --> C4[write_results]
    end
    
    subgraph "Agentic Mode (Adaptive)"
        D --> D1((Agent LLM))
        D1 -->|Action| D2[search_taxonomy]
        D1 -->|Action| D3[extract_entities]
        D1 -->|Action| D4[query_knowledge_graph]
        D2 --> D1
        D3 --> D1
        D4 --> D1
        D1 -->|Review Needed| D5[request_human_review]
    end
    
    C4 --> F[Mapped PIM Product]
    D1 -->|Update| F
```

### 1. Batch Mode — Fast & Deterministic
The `graph.py` implementation is a straightforward, non-looping pipeline ideal for processing thousands of products asynchronously.

1. **`classify_taxonomy`**: Guesses the category using the product title and an immediate embedding search against the existing `catalog_taxonomy` tree.
2. **`extract_ner`**: Extracts Brands, Manufacturers, and standard Parameters from text descriptions.
3. **`update_kg`**: Identifies node relations.
4. **`write_results`**: Publishes the mapped metadata back to the DB payload.

**Trigger**: It is invoked by bulk actions (e.g., cron jobs pulling pending products or the generic `POST /api/gardener/batch` endpoint). 
**Fallback**: If the model evaluates `taxonomy_confidence < 0.7`, it writes nothing and re-queues the product into the Agentic Queue.

### 2. Agentic Mode — Deep Reasoning (ReAct)
Implemented in `agentic_graph.py`, this relies on an LLM agent capable of self-correction. 

Instead of a fixed sequence, the Agent loops between *thinking* and *acting*, utilizing various explicitly provided tools:
- **`search_taxonomy`**: Allows the LLM to search for category hints multiple times across different tree depths.
- **`extract_entities`**: Allows querying specific structural data out of vague chunks.
- **`query_knowledge_graph`**: Allows verifying if a brand belongs to a specific parent company.

This mode resolves conflicts like *"Is Apple an agricultural fruit or an electronics manufacturer in this context?"*

**Review Mechanism**:
If the Agent reaches its loop limit or still cannot determine the proper classification with high confidence, it uses the `request_human_review(reason, priority)` tool, pushing the product into the Manual Verification queue on the ContextCommerce dashboard.

## Metrics & Tuning

Administrators track specific confidence thresholds to optimize the hybrid system:

- If the Manual Queue grows too quickly → Increase threshold (forces more products to use the slower Agentic Mode rather than failing out of Batch).
- If AI Cost is too high → Decrease threshold (allows the cheaper Batch Mode to absorb more borderline classifications).
