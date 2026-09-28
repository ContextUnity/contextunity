---
title: ContextForge dashboard operations
doc_type: guide
---

# ContextForge dashboard operations

ContextForge provides the operator dashboard and operational CLI. Start the
local platform with `contextunity local up`, then use `contextunity tui`
for the local operations view.

To start Forge directly:

```bash
python -m contextunity.forge
contextunity-forge status
contextunity-forge traces
contextunity-forge memory
```

The dashboard binds `127.0.0.1:8300` by default. Use `--help` on each
operational CLI command for current filters. Forge uses Brain gRPC clients;
Brain alone opens its database.
