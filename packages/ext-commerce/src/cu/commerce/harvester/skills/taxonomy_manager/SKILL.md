---
name: taxonomy_manager
description: Manage product taxonomy, normalization, and AI enrichment via cu.worker
---

# Taxonomy Manager

This skill provides workflows for managing Product Taxonomy across the ContextUnity ecosystem.

## Architecture

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                              cu.brain DB                                 │
│  ┌─────────────────┐  ┌─────────────────┐  ┌─────────────────────────────┐  │
│  │ catalog_taxonomy │  │ gardener_pending│  │ knowledge_nodes (pgvector)  │  │
│  │ (Gold Standard)  │  │ (Review Queue)  │  │ (Semantic Search)           │  │
│  └─────────────────┘  └─────────────────┘  └─────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────────────────┘
         ▲                       ▲ WRITE                    ▲ QUERY
         │ READ                  │                          │
┌────────┴────────────┐ ┌────────┴─────────────────────────┴───────────────────┐
│  cu.commerce    │ │                   cu.worker                       │
│  (Django PIM)       │ │  Gardener Agent (Daemon)                              │
│                     │ │  - Polls gardener_pending                             │
│  - harvester_run    │ │  - Enriches via LLM (cu.router)                   │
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
python -m cu.worker --agent gardener
```

Gardener daemon:
1. Polls `gardener_pending` WHERE status='pending'
2. Enriches with product context (name, SKU, description)
3. Sends batch to cu.router (LLM)
4. Updates `gardener_pending.proposal`

### 3. Manual Approval (Brain Admin or Commerce Admin)

1. Admin reviews proposals in `gardener_pending`
2. Approves → INSERT INTO `catalog_taxonomy`
3. Rejects → DELETE FROM `gardener_pending`

### 4. Re-sync

Next `harvester_run` will find new approved terms in Brain and match products.

## Configuration

### cu.commerce (.env)

```bash
REDIS_URL=redis://localhost:6379/0
REDIS_SECRET_KEY=your-encryption-key
BRAIN_DATABASE_URL=postgres://user:pass@localhost:5432/cu.brain
# Optional bypass: CU_BRAIN_GRPC_URL=localhost:50051
```

### cu.worker (.env)

```bash
REDIS_URL=redis://localhost:6379/0
REDIS_SECRET_KEY=your-encryption-key
BRAIN_DATABASE_URL=postgres://user:pass@localhost:5432/cu.brain
COMMERCE_DATABASE_URL=postgres://user:pass@localhost:5432/cu.commerce
# Optional bypass: CU_ROUTER_GRPC_URL=localhost:50050
GARDENER_POLL_INTERVAL_SEC=60
GARDENER_BATCH_SIZE=50
```

## Troubleshooting

- **Products not normalizing**: Check if term exists in `catalog_taxonomy` (Brain)
- **Gardener not processing**: Check `gardener_pending` status, Worker logs
- **LLM proposals wrong**: Review proposals in Admin, reject bad ones
