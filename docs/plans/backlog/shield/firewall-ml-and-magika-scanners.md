---
id: BKL-SHIELD-003
title: "Shield Firewall second-stage ML injection classifier and Magika file scanner"
doc_type: backlog
status: planned
services:
  - shield
  - router
kind: research
priority: low
problem: "Current regex/normalization firewall catches deterministic patterns but cannot detect semantic prompt-injection/jailbreaks or disguised uploaded file types."
trigger: "Promote when untrusted external user inputs or user-uploaded files require semantic firewall defense beyond regex/validators."
depends_on:
  - S-001
owners:
  - services/shield/src/contextunity/shield/firewall/
---

# Shield Firewall second-stage ML injection classifier and Magika file scanner

## 1. Second-stage ML injection/jailbreak classifier

- Add an optional semantic classifier stage behind fast regex normalization in `services/shield/src/contextunity/shield/firewall/`.
- Reuse Router's `BaseClassifier` (`ModelType.CLASSIFIER`, `R-102`) or a local ONNX decision model with strict latency budget and fail-closed/configurable thresholds.

## 2. On-premise file type verification (Google Magika)

- Optional file-content type scanner (`magika`) for uploaded files to reject disguised extensions/polyglots before ingestion or processing.
