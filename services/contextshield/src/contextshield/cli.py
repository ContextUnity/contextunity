"""contextctl — CLI for ContextShield security management.

Key generation, token minting, revocation and key rotation operations.

Usage:
    python -m contextshield.cli keygen --out keys/
    python -m contextshield.cli mint --permissions "read:*" --ttl 3600
    python -m contextshield.cli verify --token "kid.payload.sig"
    python -m contextshield.cli rotate --new-kid "key-002"
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
from pathlib import Path

logger = logging.getLogger(__name__)


# ── Key Generation ───────────────────────────────────────────────


def cmd_keygen(args: argparse.Namespace) -> None:
    """Generate Ed25519 keypair for token signing."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives import serialization

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    private_key = Ed25519PrivateKey.generate()

    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )

    public_pem = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )

    kid = args.kid or f"key-{int(time.time())}"

    private_path = out_dir / f"{kid}.private.pem"
    public_path = out_dir / f"{kid}.public.pem"

    private_path.write_bytes(private_pem)
    public_path.write_bytes(public_pem)

    # Restrict private key permissions
    private_path.chmod(0o600)

    print("✅ Ed25519 keypair generated:")
    print(f"   Private key: {private_path}")
    print(f"   Public key:  {public_path}")
    print(f"   Key ID (kid): {kid}")
    print()
    print("   Set in environment:")
    print(f"   SHIELD_PRIVATE_KEY_PATH={private_path}")
    print(f"   SHIELD_PUBLIC_KEY_PATH={public_path}")
    print(f"   SHIELD_SIGNING_KEY_ID={kid}")


# ── Token Minting ────────────────────────────────────────────────


def cmd_mint(args: argparse.Namespace) -> None:
    """Mint a new signed token."""
    from contextcore.tokens import TokenBuilder

    permissions = tuple(args.permissions.split(",")) if args.permissions else ("*",)
    tenants = tuple(args.tenants.split(",")) if args.tenants else ("*",)

    builder = TokenBuilder()
    token = builder.mint(
        issuer=args.issuer or "contextctl",
        permissions=permissions,
        allowed_tenants=tenants,
        ttl_seconds=args.ttl,
    )

    output = {
        "token_id": token.token_id,
        "issuer": token.issuer,
        "permissions": list(token.permissions),
        "allowed_tenants": list(token.allowed_tenants),
        "revocation_id": token.revocation_id,
        "created_at": token.created_at.isoformat() if token.created_at else None,
        "expires_at": token.expires_at.isoformat() if token.expires_at else None,
    }

    if args.sign:
        from contextshield.signing import create_backend
        from contextcore.config import SharedSecurityConfig

        config = SharedSecurityConfig(enabled=True)
        backend = create_backend(config)

        from contextcore.token_utils import serialize_token

        token_str = serialize_token(token, backend=backend)
        output["signed_token"] = token_str

    print(json.dumps(output, indent=2, default=str))


# ── Token Verification ───────────────────────────────────────────


def cmd_verify(args: argparse.Namespace) -> None:
    """Verify a signed token string."""
    from contextshield.signing import create_backend
    from contextcore.config import SharedSecurityConfig

    config = SharedSecurityConfig(enabled=True)
    backend = create_backend(config)

    result = backend.verify(args.token)
    if result is None:
        print("❌ Signature verification FAILED")
        sys.exit(1)

    payload = json.loads(result.decode())
    print("✅ Signature valid")
    print(json.dumps(payload, indent=2))


# ── Key Rotation ─────────────────────────────────────────────────


def cmd_rotate(args: argparse.Namespace) -> None:
    """Generate new keypair for rotation, preserving old public key."""
    old_kid = args.old_kid or os.environ.get("SHIELD_SIGNING_KEY_ID", "unknown")
    new_kid = args.new_kid or f"key-{int(time.time())}"

    # Generate new keypair
    fake_args = argparse.Namespace(out=args.out, kid=new_kid)
    cmd_keygen(fake_args)

    print()
    print("🔄 Key rotation plan:")
    print(f"   1. Deploy new public key ({new_kid}) to all verifiers")
    print(f"   2. Update SHIELD_SIGNING_KEY_ID={new_kid}")
    print("   3. Update SHIELD_PRIVATE_KEY_PATH to new key")
    print(f"   4. Keep old public key ({old_kid}) for grace period")
    print(f"   5. After all tokens signed with {old_kid} expire, remove old public key")


# ── Shield Status ────────────────────────────────────────────────


def cmd_status(args: argparse.Namespace) -> None:
    """Show ContextShield configuration status."""
    from contextcore.config import SharedSecurityConfig

    try:
        config = SharedSecurityConfig()
    except Exception as e:
        print(f"⚠️  Config error: {e}")
        sys.exit(1)

    print("ContextShield Status")
    print("=" * 40)
    print(f"  Security enabled:  {config.enabled}")
    print(f"  Signing backend:   {config.signing_backend}")
    print(f"  Key ID (kid):      {config.signing_key_id}")
    print(f"  Private key:       {config.private_key_path or '(not set)'}")
    print(f"  Public key:        {config.public_key_path or '(not set)'}")
    print(f"  KMS resource:      {config.kms_key_resource or '(not set)'}")

    # Check key files
    if config.private_key_path:
        p = Path(config.private_key_path)
        if p.exists():
            print(f"  Private key file:  ✅ exists ({oct(p.stat().st_mode)[-3:]})")
        else:
            print("  Private key file:  ❌ NOT FOUND")

    if config.public_key_path:
        p = Path(config.public_key_path)
        if p.exists():
            print("  Public key file:   ✅ exists")
        else:
            print("  Public key file:   ❌ NOT FOUND")


# ── Entry Point ──────────────────────────────────────────────────


def main(argv: list[str] | None = None) -> None:
    """contextctl main entry point."""
    parser = argparse.ArgumentParser(
        prog="contextctl",
        description="ContextShield security management CLI",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # keygen
    p_keygen = sub.add_parser("keygen", help="Generate Ed25519 keypair")
    p_keygen.add_argument("--out", default="keys", help="Output directory")
    p_keygen.add_argument("--kid", default="", help="Key ID (default: key-<timestamp>)")

    # mint
    p_mint = sub.add_parser("mint", help="Mint a new token")
    p_mint.add_argument(
        "--permissions", default="*", help="Comma-separated permissions"
    )
    p_mint.add_argument("--tenants", default="*", help="Comma-separated tenants")
    p_mint.add_argument("--ttl", type=int, default=3600, help="TTL in seconds")
    p_mint.add_argument("--issuer", default="contextctl", help="Token issuer")
    p_mint.add_argument(
        "--sign", action="store_true", help="Sign with configured backend"
    )

    # verify
    p_verify = sub.add_parser("verify", help="Verify a signed token")
    p_verify.add_argument("token", help="Token string (kid.payload.sig)")

    # rotate
    p_rotate = sub.add_parser("rotate", help="Generate new keypair for rotation")
    p_rotate.add_argument("--out", default="keys", help="Output directory")
    p_rotate.add_argument("--old-kid", default="", help="Current key ID")
    p_rotate.add_argument("--new-kid", default="", help="New key ID")

    # status
    sub.add_parser("status", help="Show Shield configuration status")

    args = parser.parse_args(argv)

    commands = {
        "keygen": cmd_keygen,
        "mint": cmd_mint,
        "verify": cmd_verify,
        "rotate": cmd_rotate,
        "status": cmd_status,
    }

    commands[args.command](args)


if __name__ == "__main__":
    main()
