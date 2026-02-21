---
title: NLP Enrichment Pipeline
description: Overview of ContextBrain's NLP enrichment capabilities using spaCy, KeyBERT, and zero-shot classification.
---

ContextBrain enriches documents during ingestion with three built-in **NLP pipelines**. 
All of these are run **locally** (requiring no external LLM API calls) and degrade gracefully if missing.

## Overview of Capabilities

| Pipeline | Technology | Purpose | Default Model |
|----------|------------|---------|---------------|
| **NER (Entities)** | spaCy | Entity extraction (ORG, GPE, PERSON, etc.) | `en_core_web_sm` / `uk_core_news_sm` |
| **Topics** | KeyBERT | Keyword and semantic topic extraction | `all-MiniLM-L6-v2` |
| **Classification** | sentence-transformers | Zero-shot categorization into predefined labels | `all-MiniLM-L6-v2` |

These capabilities are heavily utilized by the `IntelligenceHub` coordinator, which seamlessly runs data through these models during ingestion to map semantic metadata onto the Vector and Knowledge Graph records.

---

## 1. Entity Extraction (NER via spaCy)

The `EntityExtractor` uses [spaCy](https://spacy.io/) to find Named Entities in plain text. It extracts geographic locations (GPE), organizations (ORG), people (PERSON), and other semantic entities, which are then added to the ContextUnity Knowledge Graph as formal nodes.

### Features
- **Lazy Loading**: Models are not loaded into memory until the first API request.
- **Multilingual**: Supports standard fallback logic, differentiating `en` (English) and `uk` (Ukrainian) models depending on the ContextUnit payload.
- **Deduplication**: Automatically deduplicates overlapping or repetitive entities within the same run.

---

## 2. Topic Extraction (KeyBERT)

The `TopicExtractor` leverages [KeyBERT](https://maartengr.github.io/KeyBERT/) and `sentence-transformers` for extraction.

### Concept Reuse
What makes ContextBrain's approach highly efficient is that KeyBERT **reuses** the internal embedding model. There are zero additional external API calls — the text is converted into vector representations locally, and topics are derived by comparing n-gram similarity against the parent document's semantic pool.

This pipeline outputs high-quality tags for documents automatically, improving traditional Database and Knowledge Graph filtering.

---

## 3. Zero-Shot Classifier

The `ZeroShotClassifier` performs local zero-shot document classification using cosine similarity. Every ingested document is aligned to specific labels representing the system domain.

### Predefined Labels
ContextBrain ships with default labels suited for the ContextUnity ecosystem, but these are overridable via Code injections or system configurations:
- `commerce`, `infrastructure`, `security`, `documentation`, `data engineering`
- `machine learning`, `web development`, `devops`, `api design`, `database`
- `observability`, `testing`

### How It Works
1. When Brain initializes, the predefined label definitions are vectorized into memory embeddings (computed only once).
2. For each incoming string of document text, Brain embeds the document locally.
3. Brain computes the strict cosine similarity between the document and the in-memory array of labels.
4. Threshold filters apply (default `0.2`), mapping the document to its best-fit domains.

---

## Activating the Pipelines

The NLP libraries are **optional** to keep the core `ContextBrain` lightweight. To use them, you must install the `nlp` group and ensure models are accessible:

```bash
# Install NLP support (KeyBERT, spaCy, sentence-transformers)
uv pip install contextbrain[nlp]

# Provide spaCy default models
uv run python -m spacy download en_core_web_sm
```

If the packages are missing in the environment, ContextBrain's `IntelligenceHub` will automatically fall back to its legacy RegExp-based extraction engines without failing the runtime.
