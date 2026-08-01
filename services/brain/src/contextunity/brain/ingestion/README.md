# Private Ingestion Pipeline

The private ingestion component owns parsing and taxonomy projection. Brain
owns canonical Cells and CellEdges; ingestion never opens a Brain storage handle
or writes CellEdges.

```mermaid
flowchart TD
  Raw[Raw source files] --> Clean[Clean text]
  Clean --> Taxonomy[taxonomy.json]
  Taxonomy --> Shadow[Taxonomy-enriched shadow records]
  Shadow --> Report[Bounded artifact report]
```

There is no local graph, pickle/gpickle artifact, graph transformer, or
graph-to-facts fallback.  A missing taxonomy is a configuration error for the
shadow stage.  An unavailable extraction backend is an error; it must not emit
an empty CellEdge batch.

## Stages

- `preprocess`: source files → `clean_text/<type>.jsonl`
- `taxonomy`: clean text → `taxonomy.json`
- `shadow`: clean text + taxonomy → `shadow/<type>.jsonl`
- `report`: taxonomy/shadow artifact statistics

Phase 5 deliberately has no source-to-CellEdge producer. Adding one requires a
separate approved private invocation contract with a named production caller and
canonical Brain-owned publication boundary. This file-processing pipeline has no
CellEdge write authority.

## Assets

- `source/<type>/`: raw input
- `clean_text/<type>.jsonl`: normalized input
- `taxonomy.json`: taxonomy source for shadow projection
- `shadow/<type>.jsonl`: retrieval records
- `output/_processing/`: bounded local processing artifacts and reports

Configuration comes from `settings.toml`; `CU_BRAIN_CONFIG_PATH` overrides its
location and `CU_BRAIN_ASSETS_PATH` overrides the assets root.
