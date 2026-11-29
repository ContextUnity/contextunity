---
id: BKL-CORE-002
title: "Multi-instance service auto-registration, HA BiDi streams, and persistent DLQ-0 spool"
doc_type: backlog
status: planned
services:
  - core
  - router
  - cli
kind: deferred
priority: medium
problem: "Horizontal scaling across multiple Router/Brain/Worker instances requires Redis-backed instance discovery/auto-registration, HA BiDi executor routing, and a shared persistent DLQ-0 spool when per-instance SQLite WAL spools are no longer sufficient."
trigger: "Promote when running >1 replica of Router or Brain behind a load balancer in production."
depends_on:
  - P-101
owners:
  - packages/core/src/contextunity/core/discovery/
  - services/router/src/contextunity/router/cortex/fault_spool.py
---

# Multi-instance service auto-registration, HA BiDi streams, and persistent DLQ-0 spool

## 1. Deployment orchestration and service auto-registration

- Redis-backed dynamic service instance registry with TTL heartbeats and graceful drain so multi-instance Router/Brain/Shield/Worker deployments discover healthy peers without static endpoint lists.
- Multi-instance SSOT routing for federated project BiDi executor streams so tool calls reach the Router replica holding the live executor stream.

## 2. Persistent multi-instance DLQ-0 spool

- Optional shared persistent DLQ-0 spool backend (replaces per-instance local SQLite/WAL fault spool only when running horizontally scaled Router replicas where local disk is ephemeral).
- Must preserve existing typed `fault_spool` redaction, tenant/project bounds, and replay semantics without becoming a second trace/UDB store.
