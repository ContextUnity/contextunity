---
id: BKL-EXT-005
title: "ContextNews Signal Intelligence POC and Telegram Channel Crawler"
doc_type: backlog
status: planned
services:
  - router
  - brain
  - worker
kind: idea
priority: low
problem: "Event-driven external signal monitoring (news clustering, event extraction, signal scoring, alert DAGs, and Telethon/MTProto Telegram channel crawling) is a strong real-world proof of the living-memory control loop."
trigger: "After R-202 channel connectors and W-001 Huey periodic cron schedules land."
depends_on:
  - R-202
  - W-001
---

# `ContextNews` Signal Intelligence POC and Telegram Channel Crawler

## Idea Summary

Manifest-first signal intelligence POC demonstrating external event streams (`RSS`/`web`/public & private Telegram channels via Telethon/MTProto crawler from `rag-reconsolidation`) turning into governed Brain memory, clustered events, alert DAGs, and outcome learning.
