---
name: taxonomy_manager
description: Manage product taxonomy, normalization, and AI enrichment via ContextWorker
---

# Taxonomy Manager

This skill provides workflows for managing Product Taxonomy across the ContextUnity ecosystem.

## Architecture

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                              ContextBrain DB                                 │
│  ┌─────────────────┐  ┌─────────────────┐  ┌─────────────────────────────┐  │
│  │ catalog_taxonomy │  │ gardener_pending│  │ knowledge_nodes (pgvector)  │  │
│  │ (Gold Standard)  │  │ (Review Queue)  │  │ (Semantic Search)           │  │
│  └─────────────────┘  └─────────────────┘  └─────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────────────────┘
         ▲                       ▲ WRITE                    ▲ QUERY
         │ READ                  │                          │
┌────────┴────────────┐ ┌────────┴─────────────────────────┴───────────────────┐
│  ContextCommerce    │ │                   ContextWorker                       │
│  (Django PIM)       │ │  Gardener Agent (Daemon)                              │
│                     │ │  - Polls gardener_pending                             │
│  - harvester_run    │ │  - Enriches via LLM (ContextRouter)                   │
│    → TaxonomyService│ │  - Writes proposals back                              │
│    → BrainClient    │ │                                                       │
└─────────────────────┘ └───────────────────────────────────────────────────────┘
```

## Data Flow

### 1. Stock Import (Commerce)

```bash
python manage.py harvester_run supplier_code --transform
```

During transform:
1. `TaxonomyService.normalize()` checks local cache (from Brain)
2. If match found (confidence >= 1.0) → write to `normalized_*` field
3. If no match → `BrainTaxonomyClient.create_pending_item()` queues to `gardener_pending`

### 2. AI Classification (Worker)

```bash
python -m contextworker --agent gardener
```

Gardener daemon:
1. Polls `gardener_pending` WHERE status='pending'
2. Enriches with product context (name, SKU, description)
3. Sends batch to ContextRouter (LLM)
4. Updates `gardener_pending.proposal`

### 3. Manual Approval (Brain Admin or Commerce Admin)

1. Admin reviews proposals in `gardener_pending`
2. Approves → INSERT INTO `catalog_taxonomy`
3. Rejects → DELETE FROM `gardener_pending`

### 4. Re-sync

Next `harvester_run` will find new approved terms in Brain and match products.

## Configuration

### ContextCommerce (.env)

```bash
REDIS_URL=redis://localhost:6379/0
REDIS_SECRET_KEY=your-encryption-key
BRAIN_DATABASE_URL=postgres://user:pass@localhost:5432/contextbrain
# Optional bypass: CONTEXTBRAIN_GRPC_URL=localhost:50051
```

### ContextWorker (.env)

```bash
REDIS_URL=redis://localhost:6379/0
REDIS_SECRET_KEY=your-encryption-key
BRAIN_DATABASE_URL=postgres://user:pass@localhost:5432/contextbrain
COMMERCE_DATABASE_URL=postgres://user:pass@localhost:5432/contextcommerce
# Optional bypass: CONTEXTROUTER_GRPC_URL=localhost:50050
GARDENER_POLL_INTERVAL_SEC=60
GARDENER_BATCH_SIZE=50
```

## Troubleshooting

- **Products not normalizing**: Check if term exists in `catalog_taxonomy` (Brain)
- **Gardener not processing**: Check `gardener_pending` status, Worker logs
- **LLM proposals wrong**: Review proposals in Admin, reject bad ones
