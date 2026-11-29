---
id: BKL-BRAIN-002
title: "Serve-Last-Good Graph Availability with Source Refresh-Safety Proof"
doc_type: backlog
status: planned
services:
  - brain
kind: idea
priority: low
problem: "Current CU-489 private graph reads fail closed to unavailable during source refresh even when the pending update is a benign content edit with identical security, owner, scope, and visibility."
trigger: "When live graph ingestion traffic suffers user-visible read unavailability during routine source refreshes."
depends_on:
  - B-201
---

# Serve-Last-Good Graph Availability with Source Refresh-Safety Proof

## Idea Summary

Allow Brain to serve the last known good graph revision during an in-flight source refresh strictly when a durable, revision-bound `refresh_safety` classification proves zero changes to tenant, owner, visibility, scope, security state, provenance, or source identity. Absence, conflict, expiry, or failure of that fact remains fail-closed deny.
