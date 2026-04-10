# ContextSpatial

**Geospatial Intelligence for ContextUnity** — location-aware search, spatial indexing, and map-based data enrichment.

> Part of the [ContextUnity](https://contextunity.dev) service mesh.

## Status

🏗️ **Planning** — this package is a scaffold. Implementation is pending.

## Planned Capabilities

- **Spatial indexing** — PostGIS-backed geospatial queries
- **Location-aware search** — proximity search and geofencing for ContextBrain knowledge
- **Map enrichment** — geocoding, reverse geocoding, and POI resolution
- **GeoJSON support** — native ContextUnit extension for spatial data

## Installation

```bash
uv add contextunity-spatial
```

## Ecosystem

| Service | Role |
|---|---|
| [ContextCore](https://contextcore.dev) | Shared kernel — types, protocols, contracts |
| [ContextBrain](https://contextbrain.dev) | Semantic memory — knowledge & vector storage |
| [ContextRouter](https://contextrouter.dev) | Agent orchestration — LangGraph + plugins |
| [ContextWorker](https://contextworker.dev) | Durable workflows — Temporal infrastructure |
| **ContextSpatial** | Geospatial intelligence ← *you are here* |

## License

Apache License 2.0
