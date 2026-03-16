"""CLI script for minting ContextUnity tokens without ContextShield (Open Source).

Provides a convenient way to generate HMAC-signed tokens for development
and open-source deployments.

Usage:
    python -m contextcore.cli.mint --tenant traverse --permissions "tools:register,tools:execute"
"""

from __future__ import annotations

import argparse
import json
import logging
import sys

logger = logging.getLogger(__name__)


def main(argv: list[str] | None = None) -> None:
    """Main entry point for token minting."""
    parser = argparse.ArgumentParser(
        prog="python -m contextcore.cli.mint",
        description="Mint a new signed ContextUnity token (Open Source / HMAC)",
    )

    parser.add_argument("--tenant", required=True, help="Tenant ID this token can access (e.g. 'traverse')")
    parser.add_argument(
        "--permissions", required=True, help="Comma-separated permissions (e.g. 'tools:register,tools:execute')"
    )
    parser.add_argument("--ttl", type=int, default=31536000, help="TTL in seconds (default: 1 year)")
    parser.add_argument("--user", default="system", help="User identity (default: system)")

    args = parser.parse_args(argv)

    permissions = tuple(p.strip() for p in args.permissions.split(",") if p.strip())
    # Open Source mode allows 1 tenant per token for simplicity in CLI
    tenants = (args.tenant,) if args.tenant != "*" else ()

    from contextcore.tokens import TokenBuilder

    builder = TokenBuilder(enabled=True)

    token = builder.mint_root(
        user_ctx={},
        permissions=permissions,
        ttl_s=args.ttl,
        allowed_tenants=tenants,
        user_id=args.user,
    )

    output = {
        "token_id": token.token_id,
        "user_id": token.user_id,
        "permissions": list(token.permissions),
        "allowed_tenants": list(token.allowed_tenants),
    }

    from contextcore.config import load_shared_config_from_env
    from contextcore.signing import get_signing_backend
    from contextcore.token_utils import serialize_token

    try:
        config = load_shared_config_from_env()
        # Force security on for minting
        config.security.enabled = True
        backend = get_signing_backend(config.security)
    except Exception as e:
        print(f"❌ Failed to initialize signing backend: {e}", file=sys.stderr)
        print("Note: For HMAC mode, ensure SIGNING_BACKEND=hmac and SIGNING_SHARED_SECRET is set.", file=sys.stderr)
        sys.exit(1)

    try:
        signed_token = serialize_token(token, backend=backend)
        output["signed_token"] = signed_token
        output["algorithm"] = backend.algorithm
    except Exception as e:
        print(f"❌ Failed to sign token: {e}", file=sys.stderr)
        sys.exit(1)

    print("✅ ContextUnity Token Generated Structure")
    print("========================================")
    print(json.dumps(output, indent=2))
    print()
    print("🔑 Add this to your project .env:")
    print(f"CONTEXTUNITY_ROUTER_TOKEN={signed_token}")


if __name__ == "__main__":
    main()
