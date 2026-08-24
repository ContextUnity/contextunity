"""Deprecated Brain schema initializer delegated to Alembic.

Use ``python -m scripts.init_brain`` with ``POSTGRES_DSN`` instead. This
compatibility entrypoint intentionally accepts the same canonical inputs only.
"""

from __future__ import annotations

import runpy
import sys
from pathlib import Path


def main() -> None:
    """Delegate schema initialization to the canonical Alembic entrypoint."""
    init_brain = Path(__file__).with_name("init_brain.py")
    sys.argv[0] = str(init_brain)
    runpy.run_path(str(init_brain), run_name="__main__")


if __name__ == "__main__":
    main()
