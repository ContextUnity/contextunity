---
id: BKL-EXT-001
title: "ContextSpatial: PostGIS Geospatial Intelligence Extension"
doc_type: backlog
status: planned
services:
  - spatial
  - brain
  - worker
  - core
kind: idea
priority: low
problem: "Domain apps (Healthcare, Commerce store locators, News crisis mapping, Logistics) eventually need geospatial storage, radius/routing queries, and map tile batch jobs beyond core ltree scope_path."
trigger: "First concrete consumer project requiring PostGIS geospatial queries or routing."
---

# `ContextSpatial`: PostGIS Geospatial Intelligence Extension

## Idea Summary

Keep `extensions/spatial/` strictly outside core 1.0 gates (core keeps only generic `scope_path` / `ltree`). Build PostGIS-backed `GeoPoint`/`GeoEntity`/`GeoQuery`/`RouteQuery` contracts with Worker batch geocoding/routing jobs when a real consumer project requires geospatial reasoning.
