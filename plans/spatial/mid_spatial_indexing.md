# Plan: Spatial Indexing & 3D Mapping

## Problem Statement
Current Knowledge Graph is 2D/Relational. To support VR/AR immersion, nodes need 3D coordinates (x, y, z) calculated based on their relationships.

## Goals
- Implement a Force-Directed Graph algorithm in `contextspatial`.
- Store relative positions in `contextunity.brain`.
- Sync updates via WebSockets to `contextunity.view`.

## Tasks
- [ ] Select library for spatial calculations (NetworkX or custom Python script).
- [ ] Implement x,y,z coordinate generation.
- [ ] Add `spatial` modality handling to `ContextUnit`.
