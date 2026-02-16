"""contextctl — CLI entry point.

Allows running contextctl as a module:
    python -m contextshield.cli keygen --out keys/

Or running as a gRPC service:
    python -m contextshield --service --port 50054
"""

import sys
import asyncio


def main():
    if "--service" in sys.argv:
        from contextshield.service.server import serve
        
        port = 50054
        for i, arg in enumerate(sys.argv):
            if arg == "--port" and i + 1 < len(sys.argv):
                try:
                    port = int(sys.argv[i + 1])
                except ValueError:
                    print(f"Invalid port: {sys.argv[i+1]}")
                    sys.exit(1)
        
        try:
            asyncio.run(serve(port=port))
        except KeyboardInterrupt:
            pass
    else:
        from contextshield.cli import main as cli_main
        cli_main()


if __name__ == "__main__":
    main()
