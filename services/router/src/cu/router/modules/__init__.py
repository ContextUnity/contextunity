"""Pluggable capabilities for cu.router.

- connectors/: sources
- transformers/: pure-ish logic pipes
- providers/: sinks (storage/virtual/direct)
- protocols/: external communication contracts (AG-UI, A2UI, A2A, ...)
"""

from __future__ import annotations

import importlib
from typing import Any

__all__ = [
    "connectors",
    "providers",
    "transformers",
    "models",
    "retrieval",
    "observability",
]


def __getattr__(name: str) -> Any:
    """Lazy submodule exports.

    Keep `import cu.router.modules` lightweight and avoid import-time side
    effects / optional dependency crashes.
    """
    if name in {"connectors", "providers", "transformers", "models", "retrieval", "observability"}:
        return importlib.import_module(f"cu.router.modules.{name}")
    raise AttributeError(name)
