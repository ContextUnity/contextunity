---
title: "Semantic Cache & NLP Ingestion"
description: "How ContextBrain optimizes vector embeddings and applies zero-shot NLP topic enrichment natively during the ingestion pipeline."
---

When documents are ingested into ContextBrain, the pipeline not only extracts semantic embeddings for search but optionally enriches the payload locally using lightweight **Natural Language Processing (NLP)** models to populate the Knowledge Graph.

## 1. Redis Semantic Cache

Generating vector embeddings (e.g., via OpenAI `text-embedding-3-small`) on every repetitive user query wastes money and significantly inflates response latency. 

ContextBrain incorporates an explicit **Semantic Cache** for vectors backed by Redis (`REDIS_URL`).
When the Router queries Brain for `"contextcore SDK architecture"`:
1. Brain hashes the query string directly via SHA-256 (`emb:338a...`).
2. If absent in Redis, Brain computes the embedding via OpenAI and caches it with a 7-day TTL.
3. If present, it retrieves the vector locally (sub-millisecond latency) saving exactly 100% of the API cost and HTTP round-trip delay.

## 2. Ingestion NLP Pipeline

Historically, entity extraction required LLM inference during ingestion. Now, ContextBrain supports an optional `[nlp]` dependency bundle running fast, local semantic extractions without triggering third-party AI APIs.

### Local Entity Extraction (spaCy)
The `EntityExtractor` uses `spaCy` (e.g., `en_core_web_sm` / `uk_core_news_sm`) to discover explicitly Named Entities inside standard textual chunks at speeds exceeding 1,000 documents a second locally.
- **Entity Types**: `PERSON`, `ORG`, `GPE` (locations), `DATE`, `PRODUCT`, `EVENT`.
- These are attached to the `knowledge_nodes` schema inherently as conceptual facts.

### Topic Classification (KeyBERT)
ContextBrain applies **KeyBERT** alongside Zero-Shot Classification (`all-MiniLM-L6-v2`) to derive metadata tags automatically. Since the system already computed the original context embeddings, KeyBERT runs utilizing the exact same embedding model without generating alternative representations.

#### Pipeline Flow
```mermaid
graph LR;
    Document-->spaCy_NER;
    spaCy_NER-->Extract_Entities;
    Extract_Entities-->KnowledgeGraph_Nodes;
    Document-->KeyBERT;
    KeyBERT-->Document_Tags;
```

This ensures that any raw data ingested (whether articles, product catalogues, or internal wiki pages) are intrinsically indexed, classified, and graph-ready completely autonomously prior to a human or agent executing a single query.
