"""Run cu.zero as a standalone gRPC server.

Usage:
    python -m cu.zero --port 50053
    CU_ZERO_LOG_LEVEL=DEBUG python -m cu.zero
"""

from __future__ import annotations

import argparse
import asyncio


def main():
    parser = argparse.ArgumentParser(description="cu.zero Privacy Proxy Server")
    parser.add_argument("--port", type=int, default=50053, help="gRPC port (default: 50053)")
    parser.add_argument("--workers", type=int, default=10, help="Max workers (default: 10)")
    parser.add_argument("--log-level", default="INFO", help="Log level (default: INFO)")
    args = parser.parse_args()

    from dotenv import load_dotenv

    load_dotenv(override=False)

    from cu.core import load_shared_config_from_env, setup_logging

    config = load_shared_config_from_env()
    setup_logging(config=config, service_name="cu.zero")

    from cu.zero.service import serve

    asyncio.run(serve(port=args.port, max_workers=args.workers))


if __name__ == "__main__":
    main()
