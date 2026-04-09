# cu.spatial

**Geospatial Intelligence for ContextUnity** — location-aware search, spatial indexing, and map-based data enrichment.

> Part of the [ContextUnity](https://contextunity.dev) service mesh.

## Status

🏗️ **Planning** — this package is a scaffold. Implementation is pending.

## Planned Capabilities

- **Spatial indexing** — PostGIS-backed geospatial queries
- **Location-aware search** — proximity search and geofencing for cu.brain knowledge
- **Map enrichment** — geocoding, reverse geocoding, and POI resolution
- **GeoJSON support** — native ContextUnit extension for spatial data

## Installation

```bash
uv add cu.spatial
```

## Ecosystem

| Service | Role |
|---|---|
| [cu.core](https://cu.core.dev) | Shared kernel — types, protocols, contracts |
| [cu.brain](https://cu.brain.dev) | Semantic memory — knowledge & vector storage |
| [cu.router](https://cu.router.dev) | Agent orchestration — LangGraph + plugins |
| [cu.worker](https://cu.worker.dev) | Durable workflows — Temporal infrastructure |
| **cu.spatial** | Geospatial intelligence ← *you are here* |

## License

Apache License 2.0
