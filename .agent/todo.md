## Task: Graph Modularization & External Connectors
Date: 2026-04-12
Status: 📋 Backlog

### Overview
Extract heavy domain-specific graphs from the centralized `ContextRouter` core into their respective standalone packages to improve modularity, and expand external communication channels.

### Steps
- [ ] **Commerce Extraction**: Move the massive Commerce graph logic (gardener, matcher, enricher, lexicon, queue) completely out of the Router and directly into the `extensions/commerce` package.
- [ ] **News Engine Extraction**: Move the `news_engine` graphs out into an external, standalone package.
- [ ] **Build Connectors**: Create new native Telegram and WhatsApp bot connectors to integrate with the multi-agent gateway.
