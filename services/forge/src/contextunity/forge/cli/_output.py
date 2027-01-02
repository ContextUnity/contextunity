"""Machine-readable stdout output shared by Forge CLI commands."""

from __future__ import annotations

import sys

from contextunity.core.parsing import json_dumps


def emit_json(payload: object) -> None:
    """Write ``payload`` to stdout as indented JSON followed by a newline.

    The text bypasses Rich, so markup-like substrings and long strings reach the
    consumer unchanged. Values without a JSON form are written as ``str(value)``.
    """
    sys.stdout.write(json_dumps(payload, indent=2, default=str) + "\n")
    sys.stdout.flush()
