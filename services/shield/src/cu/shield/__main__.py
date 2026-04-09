"""contextctl — CLI entry point.

Allows running contextctl as a module:
    python -m cu.shield.cli keygen --out keys/

Or running as a gRPC service:
    python -m cu.shield --service --port 50054
"""

import asyncio
import sys


def main():
    if "--service" in sys.argv:
        from cu.shield.service.server import serve

        port = 50054
        for i, arg in enumerate(sys.argv):
            if arg == "--port" and i + 1 < len(sys.argv):
                try:
                    port = int(sys.argv[i + 1])
                except ValueError:
                    print(f"Invalid port: {sys.argv[i + 1]}")
                    sys.exit(1)

        try:
            asyncio.run(serve(port=port))
        except KeyboardInterrupt:
            pass
    else:
        from cu.shield.cli import main as cli_main

        cli_main()


if __name__ == "__main__":
    main()
