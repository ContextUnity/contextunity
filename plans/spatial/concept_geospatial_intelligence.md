# ContextSpatial: Geospatial Intelligence Service

> **Status**: 📋 Planning (Conceptual)
> **Created**: 2026-02-18
> **Priority**: MEDIUM
> **Scope**: New service — ContextSpatial
> **Blast Radius**: Low (new service, no existing code changes)
> **Depends on**: `token-enforcement-plan.md`, Brain (storage), Worker (processing)

---

## 0. Executive Summary

ContextSpatial adds **geospatial intelligence** to the ContextUnity mesh — enabling agents
to reason about physical locations, routes, maps, facility data, and spatial relationships.

Use cases:
- **CONTEXTMED/Healthcare**: Hospital locations, catchment areas, regional coverage analysis
- **Commerce**: Store locators, delivery radius, warehouse optimization
- **News**: Geolocation of events, crisis mapping
- **Enterprise**: Fleet tracking, site management, location-based search

---

## 1. Architecture

```
ContextSpatial fits into the mesh as a specialized data service:

                    ContextRouter (Mind)
                         │
                    ┌────┼────┐
                    ▼    ▼    ▼
              Brain  Shield  Spatial ← NEW
              (RAG)  (Auth)  (Geo)
                         │
                    ContextWorker (Hands)
                    - Geocoding batch jobs
                    - Map tile generation
                    - Routing calculations
```

### Data Model

```python
# contextspatial/models.py
from pydantic import BaseModel, Field

class GeoPoint(BaseModel):
    """A geographic point."""
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    altitude: float | None = None
    accuracy_meters: float | None = None

class GeoEntity(BaseModel):
    """A geolocated entity stored in Spatial."""
    entity_id: str
    tenant_id: str
    entity_type: str  # hospital, store, warehouse, event
    name: str
    location: GeoPoint
    address: str | None = None
    metadata: dict = Field(default_factory=dict)
    tags: list[str] = Field(default_factory=list)

class GeoQuery(BaseModel):
    """A spatial query."""
    center: GeoPoint
    radius_km: float = 10.0
    entity_type: str | None = None
    tags: list[str] = Field(default_factory=list)
    limit: int = 50

class RouteQuery(BaseModel):
    """A routing query."""
    origin: GeoPoint
    destination: GeoPoint
    waypoints: list[GeoPoint] = Field(default_factory=list)
    mode: str = "driving"  # driving, walking, transit
```

### Storage: PostGIS

```sql
-- contextspatial/migrations/001_initial.sql
CREATE EXTENSION IF NOT EXISTS postgis;

CREATE TABLE spatial.geo_entities (
    id              BIGSERIAL PRIMARY KEY,
    entity_id       TEXT NOT NULL,
    tenant_id       TEXT NOT NULL DEFAULT 'default',
    entity_type     TEXT NOT NULL,
    name            TEXT NOT NULL,
    location        GEOGRAPHY(Point, 4326) NOT NULL,
    address         TEXT,
    metadata        JSONB NOT NULL DEFAULT '{}',
    tags            TEXT[] NOT NULL DEFAULT '{}',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (entity_id, tenant_id)
);

CREATE INDEX idx_geo_entities_location ON spatial.geo_entities USING GIST (location);
CREATE INDEX idx_geo_entities_type ON spatial.geo_entities (entity_type, tenant_id);
CREATE INDEX idx_geo_entities_tags ON spatial.geo_entities USING GIN (tags);
```

### gRPC Service

```protobuf
// protos/spatial.proto
service SpatialService {
    // Upsert a geo entity
    rpc UpsertEntity(contextcore.ContextUnit) returns (contextcore.ContextUnit);

    // Find entities near a point
    rpc FindNearby(contextcore.ContextUnit) returns (contextcore.ContextUnit);

    // Find entities within a polygon/bounding box
    rpc FindWithin(contextcore.ContextUnit) returns (contextcore.ContextUnit);

    // Calculate distance between two points
    rpc CalculateDistance(contextcore.ContextUnit) returns (contextcore.ContextUnit);

    // Calculate route (via external API)
    rpc CalculateRoute(contextcore.ContextUnit) returns (contextcore.ContextUnit);

    // Geocode address → coordinates
    rpc Geocode(contextcore.ContextUnit) returns (contextcore.ContextUnit);

    // Reverse geocode coordinates → address
    rpc ReverseGeocode(contextcore.ContextUnit) returns (contextcore.ContextUnit);
}
```

---

## 2. Integration with Other Services

### Brain ↔ Spatial

Knowledge nodes in Brain can reference spatial entities:

```python
# When storing a knowledge node about a hospital
unit = ContextUnit(
    source="contextmed",
    data_type="facility",
    payload={
        "name": "Hospital No.1",
        "spatial_entity_id": "hospital-001",  # Reference to Spatial
    },
    metadata={
        "geo": {"lat": 50.4501, "lon": 30.5234},  # Embedded for quick access
    },
)
```

### Router Tools

```python
# contextrouter/modules/tools/spatial_tools.py
@tool
async def find_nearby(
    latitude: float,
    longitude: float,
    radius_km: float = 10.0,
    entity_type: str | None = None,
) -> str:
    """Find geo entities near a location."""
    ...

@tool
async def geocode(address: str) -> str:
    """Convert address to coordinates."""
    ...

@tool
async def calculate_distance(
    from_lat: float, from_lon: float,
    to_lat: float, to_lon: float,
) -> str:
    """Calculate distance between two points."""
    ...
```

---

## 3. Implementation Roadmap

### Phase 1: Core Models + PostGIS (2 days)

- [ ] Define Pydantic models (GeoPoint, GeoEntity, GeoQuery)
- [ ] PostGIS schema migration
- [ ] Basic CRUD operations
- [ ] Tests

### Phase 2: gRPC Service (2 days)

- [ ] Define `spatial.proto`
- [ ] Implement `SpatialServicer`
- [ ] UpsertEntity, FindNearby, FindWithin
- [ ] Tests

### Phase 3: Geocoding Integration (1 day)

- [ ] Integrate geocoding provider (Nominatim/Google/Mapbox)
- [ ] Geocode and ReverseGeocode RPCs
- [ ] Batch geocoding via Worker

### Phase 4: Router Tools (1 day)

- [ ] Create `spatial_tools.py` in Router
- [ ] Register tools in discovery
- [ ] End-to-end test via Dispatcher

### Phase 5: CONTEXTMED Integration (2 days)

- [ ] Import hospital locations from CONTEXTMED data
- [ ] Catchment area analysis
- [ ] Coverage reports

---

## Not In Scope (v1)

- ❌ Map tile rendering (use Mapbox/Leaflet on frontend)
- ❌ Real-time tracking (GPS streams)
- ❌ Indoor positioning
- ❌ Complex polygon operations (leave for v2)
