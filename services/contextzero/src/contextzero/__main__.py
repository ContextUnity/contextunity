"""Run ContextZero as a standalone gRPC server.

Usage:
    python -m contextzero --port 50053
    CONTEXTZERO_LOG_LEVEL=DEBUG python -m contextzero
"""

from __future__ import annotations

import argparse
import asyncio


def main():
    parser = argparse.ArgumentParser(description="ContextZero Privacy Proxy Server")
    parser.add_argument("--port", type=int, default=50053, help="gRPC port (default: 50053)")
    parser.add_argument("--workers", type=int, default=10, help="Max workers (default: 10)")
    parser.add_argument("--log-level", default="INFO", help="Log level (default: INFO)")
    args = parser.parse_args()

    from dotenv import load_dotenv

    load_dotenv(override=False)

    from contextcore import load_shared_config_from_env, setup_logging

    config = load_shared_config_from_env()
    setup_logging(config=config, service_name="contextzero")

    from contextzero.service import serve

    asyncio.run(serve(port=args.port, max_workers=args.workers))


if __name__ == "__main__":
    main()
