"""Run contextunity.zero as a standalone gRPC server.

Usage:
    python -m contextunity.zero serve --port 50053
"""

from __future__ import annotations

import sys

from .cli import app


def main():
    app(sys.argv[1:])


if __name__ == "__main__":
    main()
