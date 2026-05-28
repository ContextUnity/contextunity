"""Tests for Ed25519 signing backend."""

from __future__ import annotations

import pytest
from contextunity.core import ContextToken
from contextunity.core.exceptions import ConfigurationError, SecurityError


class TestEd25519Signing:
    """Tests for Ed25519 signing backend (contextunity.shield)."""

    @pytest.fixture
    def keypair(self, tmp_path):
        """Generate a temporary Ed25519 keypair."""
        from contextunity.core.ed25519 import Ed25519Backend

        private_key_path = str(tmp_path / "signing.key")
        public_key_path = str(tmp_path / "signing.pub")
        Ed25519Backend.generate_keypair(private_key_path, public_key_path)
        return private_key_path, public_key_path

    def test_ed25519_roundtrip(self, keypair) -> None:
        """Ed25519 signed token roundtrip preserves all fields."""
        from contextunity.core.ed25519 import Ed25519Backend
        from contextunity.core.token_utils import serialize_token, verify_token_string

        private_key_path, public_key_path = keypair
        signer = Ed25519Backend(private_key_path=private_key_path)
        verifier = Ed25519Backend(public_key_path=public_key_path)

        token = ContextToken(
            token_id="secure123",
            permissions=("router:execute", "brain:read"),
            allowed_tenants=("tenant_b",),
            exp_unix=9999999999.0,
        )
        signed = serialize_token(token, backend=signer)
        assert "." in signed

        parsed = verify_token_string(signed, verifier_backend=verifier)
        assert parsed is not None
        assert parsed.token_id == "secure123"
        assert parsed.permissions == ("router:execute", "brain:read")
        assert parsed.allowed_tenants == ("tenant_b",)
        assert parsed.exp_unix == 9999999999.0

    def test_ed25519_wire_format(self, keypair) -> None:
        """Ed25519 tokens use kid.payload.signature format (3 parts)."""
        from contextunity.core.ed25519 import Ed25519Backend
        from contextunity.core.token_utils import serialize_token

        private_key_path, _ = keypair
        signer = Ed25519Backend(private_key_path=private_key_path, kid="ed25519-002")

        token = ContextToken(token_id="test", permissions=("read:data",))
        signed = serialize_token(token, backend=signer)
        parts = signed.rsplit(".", 2)
        assert len(parts) == 3
        assert parts[0] == "ed25519-002"  # kid
        assert parts[2] != ""  # non-empty signature

    def test_ed25519_tampered_rejected(self, keypair) -> None:
        """Tampered Ed25519 signed token is rejected."""
        from contextunity.core.ed25519 import Ed25519Backend
        from contextunity.core.token_utils import serialize_token, verify_token_string

        private_key_path, public_key_path = keypair
        signer = Ed25519Backend(private_key_path=private_key_path)
        verifier = Ed25519Backend(public_key_path=public_key_path)

        token = ContextToken(
            token_id="legit",
            permissions=("router:execute",),
            allowed_tenants=("tenant_b",),
        )
        signed = serialize_token(token, backend=signer)

        # Tamper: change payload but keep signature
        kid, payload, sig = signed.rsplit(".", 2)
        tampered = f"{kid}.AAAA{payload[4:]}.{sig}"

        parsed = verify_token_string(tampered, verifier_backend=verifier)
        assert parsed is None  # Rejected!

    def test_ed25519_wrong_key_rejected(self, keypair, tmp_path) -> None:
        """Token signed with different key is rejected."""
        from contextunity.core.ed25519 import Ed25519Backend
        from contextunity.core.token_utils import serialize_token, verify_token_string

        private_key_path, _ = keypair

        # Generate a DIFFERENT keypair
        other_priv = str(tmp_path / "other.key")
        other_pub = str(tmp_path / "other.pub")
        Ed25519Backend.generate_keypair(other_priv, other_pub)

        signer = Ed25519Backend(private_key_path=private_key_path)
        wrong_verifier = Ed25519Backend(public_key_path=other_pub)

        token = ContextToken(
            token_id="test",
            permissions=("router:execute",),
        )
        signed = serialize_token(token, backend=signer)

        parsed = verify_token_string(signed, verifier_backend=wrong_verifier)
        assert parsed is None  # Wrong key!

    def test_ed25519_verifier_cannot_sign(self, keypair) -> None:
        """Verifier-only backend raises on sign attempt."""
        from contextunity.core.ed25519 import Ed25519Backend

        _, public_key_path = keypair
        verifier = Ed25519Backend(public_key_path=public_key_path)

        assert not verifier.can_sign
        with pytest.raises(SecurityError, match="cannot sign"):
            verifier.sign(b"payload")

    def test_ed25519_signer_can_verify(self, keypair) -> None:
        """Signer backend can also verify (has both keys)."""
        from contextunity.core.ed25519 import Ed25519Backend
        from contextunity.core.token_utils import serialize_token, verify_token_string

        private_key_path, _ = keypair
        signer = Ed25519Backend(private_key_path=private_key_path)

        assert signer.can_sign
        token = ContextToken(token_id="both", permissions=("read:data",))
        signed = serialize_token(token, backend=signer)

        # Signer can also verify
        parsed = verify_token_string(signed, verifier_backend=signer)
        assert parsed is not None
        assert parsed.token_id == "both"

    def test_ed25519_no_keys_raises(self) -> None:
        """Ed25519Backend requires at least one key."""
        from contextunity.core.ed25519 import Ed25519Backend

        with pytest.raises(ConfigurationError, match="requires"):
            Ed25519Backend()

    def test_keypair_generation(self, tmp_path) -> None:
        """Keypair generation creates valid PEM files."""
        from pathlib import Path

        from contextunity.core.ed25519 import Ed25519Backend

        priv_path = str(tmp_path / "new.key")
        pub_path = str(tmp_path / "new.pub")

        Ed25519Backend.generate_keypair(priv_path, pub_path)

        # Files exist
        assert Path(priv_path).exists()
        assert Path(pub_path).exists()

        # Private key has restricted permissions
        assert oct(Path(priv_path).stat().st_mode)[-3:] == "600"

        # Both files are valid PEM
        priv_content = Path(priv_path).read_text()
        pub_content = Path(pub_path).read_text()
        assert "BEGIN PRIVATE KEY" in priv_content
        assert "BEGIN PUBLIC KEY" in pub_content
