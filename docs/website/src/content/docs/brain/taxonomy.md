---
title: Taxonomy & Ontology
description: ltree-based hierarchical classification and AI-powered categorization.
---

ContextBrain manages hierarchical taxonomies using PostgreSQL's `ltree` extension for efficient tree operations.

## Taxonomy Structure

Taxonomies are tree-structured category hierarchies:

```
Electronics
├── Smartphones
│   ├── Apple
│   └── Samsung
├── Laptops
│   ├── Gaming
│   └── Ultrabooks
└── Audio
    ├── Headphones
    └── Speakers
```

Stored as ltree paths: `Electronics.Smartphones.Apple`

## gRPC Operations

### Upserting Taxonomy

```python
stub.UpsertTaxonomy(brain_pb2.UpsertTaxonomyRequest(
    tenant_id="my_project",
    domain="products",
    entries=[
        brain_pb2.TaxonomyEntry(
            path="Electronics.Smartphones.Apple",
            label="Apple",
            canonical_name="Apple iPhone",
        ),
    ],
))
```

### Querying Taxonomy

```python
response = stub.GetTaxonomy(brain_pb2.GetTaxonomyRequest(
    tenant_id="my_project",
    domain="products",
))

for entry in response.entries:
    print(f"{entry.path} → {entry.label}")
```

## Knowledge Graph Relations

Brain stores typed relationships between entities:

```python
stub.CreateKGRelation(brain_pb2.CreateKGRelationRequest(
    tenant_id="my_project",
    source="Positive Mental Attitude",
    target="Success",
    relation_type="CAUSES",
    metadata={"confidence": 0.92},
))
```

Relations are used during RAG retrieval to inject background facts into the generation prompt (see [Cortex Pipeline](/router/cortex/)).

## Ontology Filtering

An `ontology.json` configuration defines which relation types are surfaced during runtime:

```json
{
  "runtime_fact_labels": ["CAUSES", "REQUIRES", "ENABLES"],
  "hidden_labels": ["INTERNAL_LINK", "DEBUG"]
}
```

Only relations with labels in `runtime_fact_labels` are returned as graph facts during retrieval.
