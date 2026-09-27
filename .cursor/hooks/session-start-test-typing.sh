#!/bin/bash
# Inject test-typing policy at session start. Enforcement is writer gates, not this hook.
cat <<'EOF'
{"additional_context":"Test typing: BasedPyright 0/0 is not a pass if tests still reach production privates via subclass self._foo writes, exec/eval of _Names, or getattr/setattr/importlib of _ symbols. REWRITE through the public constructor, parser, or RPC. Cluster 0/0 is not owner-tree 0/0. Writer gates scan --python-path for these workarounds."}
EOF
