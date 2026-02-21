---
title: Lexicon Content Generation
description: AI-powered product content generation subgraph for the Commerce domain.
---

**Lexicon** is a specialized LangGraph subgraph integrated within the Commerce graph family (executed by ContextRouter) that automatically generates high-quality, SEO-optimized AI content for products.

## Overview

Lexicon processes raw product data fetched from ContextBrain and enriches it by generating:
- **SEO-optimized titles**
- **Marketing descriptions** (150-300 words)
- **Key feature lists**
- **SEO keywords**

It includes built-in quality validation gates to ensure the content meets basic standards before it is written back into the knowledge graph.

## Architecture & Flow

The Lexicon subgraph is defined in `contextrouter/cortex/graphs/commerce/lexicon/` and follows a strict four-step flow:

```mermaid
graph LR
    A[analyze] --> B[generate]
    B --> C[validate]
    C --> D[write_results]
    D --> END
```

1. **Analyze (`analyze_products_node`)**
   Fetches products from Brain via `BrainClient.get_products()` and constructs standardized `ContentRequest` objects.
2. **Generate (`generate_content_node`)**
   Invokes the LLM using the ContextRouter models registry, injecting the product data, and parses the structured JSON response into a `GeneratedContent` model.
3. **Validate (`validate_content_node`)**
   Enforces structural quality gates:
   - Title must be ≤ 80 characters.
   - Description must be ≥ 100 characters.
   - At least 2 key features must be produced.
4. **Write (`write_results_node`)**
   Commits the validated content back to ContextBrain using `BrainClient.update_enrichment()`.

## Integration Points

Lexicon can be invoked in multiple ways across the ContextUnity ecosystem:

### 1. As a Subgraph
It is natively embedded into the larger Commerce intent graph. When a user requests content generation (e.g., `intent="generate_content"`), the dispatcher routes the state through Lexicon.

```python
# contextrouter/cortex/graphs/commerce/graph.py
workflow.add_node("lexicon", create_lexicon_subgraph())
```

### 2. Standalone Runner
For bulk operations or asynchronous jobs, Lexicon can be compiled and invoked directly:

```python
from contextrouter.cortex.graphs.commerce.lexicon import compile_lexicon_graph

async def run_lexicon_extraction(tenant_id, text, domain):
    graph = compile_lexicon_graph()
    result = await graph.ainvoke({
        "tenant_id": tenant_id,
        "brain_url": "grpc.contextbrain.local:50051",
        "product_ids": [101, 102],
        "language": "uk"
    })
```

## Exception Handling & State

All ContextCore exceptions (`ProviderError`, `ModelError`) are appropriately caught and accumulated in the `LexiconState["errors"]` array to ensure partial failures in a batch of products do not crash the entire subgraph execution. 

Each generated chunk specifies a `ValidationResult` reflecting passes and holds, keeping human operators informed of AI hallucinations or shortfalls.
