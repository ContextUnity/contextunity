"""Tests for Ed25519 signing backend."""

from __future__ import annotations

import stat
from dataclasses import dataclass
from pathlib import Path

import pytest
from contextunity.core import ContextToken, ProjectBound, atomic_io
from contextunity.core.ed25519 import Ed25519Backend
from contextunity.core.exceptions import ConfigurationError, SecurityError
from contextunity.core.token_utils import serialize_token, verify_token_string


@dataclass(frozen=True)
class KeyPair:
    """Filesystem-backed keypair generated through the public backend API."""

    private_key_path: str
    public_key_path: str


class TestEd25519Signing:
    """Tests for the Core Ed25519 signing backend."""

    @pytest.fixture
    def keypair(self, tmp_path: Path) -> KeyPair:
        """Generate a temporary Ed25519 keypair."""
        private_key_path = str(tmp_path / "signing.key")
        public_key_path = str(tmp_path / "signing.pub")
        Ed25519Backend.generate_keypair(private_key_path, public_key_path)
        return KeyPair(private_key_path, public_key_path)

    def test_ed25519_roundtrip(self, keypair: KeyPair) -> None:
        """Ed25519 signed token roundtrip preserves all fields."""
        signer = Ed25519Backend(private_key_path=keypair.private_key_path)
        verifier = Ed25519Backend(public_key_path=keypair.public_key_path)

        token = ContextToken(
            token_id="secure123",
            project_binding=ProjectBound("shield-project"),
            permissions=("router:execute", "brain:read"),
            allowed_tenants=("tenant_b",),
            exp_unix=9999999999.0,
            iat=1234567890.0,
            revocation_id="revocation-123",
            user_id="user-123",
            agent_id="agent-123",
            user_namespace="system",
            provenance=("shield", "issuer"),
        )
        signed = serialize_token(token, backend=signer)
        assert "." in signed

        parsed = verify_token_string(signed, verifier_backend=verifier)
        assert parsed == token

    def test_ed25519_wire_format(self, keypair: KeyPair) -> None:
        """Ed25519 tokens use kid.payload.signature format (3 parts)."""
        signer = Ed25519Backend(private_key_path=keypair.private_key_path, kid="ed25519-002")

        token = ContextToken(token_id="test", permissions=("read:data",))
        signed = serialize_token(token, backend=signer)
        parts = signed.rsplit(".", 2)
        assert len(parts) == 3
        assert parts[0] == "ed25519-002"  # kid
        assert parts[2] != ""  # non-empty signature

    def test_ed25519_tampered_rejected(self, keypair: KeyPair) -> None:
        """Tampered Ed25519 signed token is rejected."""
        signer = Ed25519Backend(private_key_path=keypair.private_key_path)
        verifier = Ed25519Backend(public_key_path=keypair.public_key_path)

        token = ContextToken(
            token_id="legit",
            permissions=("router:execute",),
            allowed_tenants=("tenant_b",),
        )
        signed = serialize_token(token, backend=signer)

        kid, payload, sig = signed.rsplit(".", 2)
        tampered = f"{kid}.AAAA{payload[4:]}.{sig}"

        parsed = verify_token_string(tampered, verifier_backend=verifier)
        assert parsed is None

    def test_ed25519_wrong_key_rejected(self, keypair: KeyPair, tmp_path: Path) -> None:
        """Token signed with different key is rejected."""
        other_priv = str(tmp_path / "other.key")
        other_pub = str(tmp_path / "other.pub")
        Ed25519Backend.generate_keypair(other_priv, other_pub)

        signer = Ed25519Backend(private_key_path=keypair.private_key_path)
        wrong_verifier = Ed25519Backend(public_key_path=other_pub)

        token = ContextToken(
            token_id="test",
            permissions=("router:execute",),
        )
        signed = serialize_token(token, backend=signer)

        parsed = verify_token_string(signed, verifier_backend=wrong_verifier)
        assert parsed is None

    def test_ed25519_verifier_cannot_sign(self, keypair: KeyPair) -> None:
        """Verifier-only backend raises on sign attempt."""
        verifier = Ed25519Backend(public_key_path=keypair.public_key_path)

        assert not verifier.can_sign
        with pytest.raises(SecurityError):
            verifier.sign(b"payload")

    def test_ed25519_signer_can_verify(self, keypair: KeyPair) -> None:
        """Signer backend can also verify (has both keys)."""
        signer = Ed25519Backend(private_key_path=keypair.private_key_path)

        assert signer.can_sign
        token = ContextToken(token_id="both", permissions=("read:data",))
        signed = serialize_token(token, backend=signer)

        parsed = verify_token_string(signed, verifier_backend=signer)
        assert parsed is not None
        assert parsed.token_id == "both"

    def test_ed25519_no_keys_raises(self) -> None:
        """Ed25519Backend requires at least one key."""
        with pytest.raises(ConfigurationError):
            Ed25519Backend()

    def test_keypair_generation(self, tmp_path: Path) -> None:
        """Keypair generation creates valid PEM files."""
        priv_path = str(tmp_path / "new.key")
        pub_path = str(tmp_path / "new.pub")

        Ed25519Backend.generate_keypair(priv_path, pub_path)

        private_key = Path(priv_path)
        public_key = Path(pub_path)
        assert private_key.exists()
        assert public_key.exists()
        assert stat.S_IMODE(private_key.stat().st_mode) == 0o600
        assert sorted(p.name for p in tmp_path.iterdir()) == ["new.key", "new.pub"]

    def test_keypair_generation_preserves_old_key_on_replace_failure_and_refuses_symlink(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
    ) -> None:
        priv_path = tmp_path / "signing.key"
        pub_path = tmp_path / "signing.pub"
        Ed25519Backend.generate_keypair(str(priv_path), str(pub_path))
        original_private = priv_path.read_bytes()

        def failing_replace(_src: Path, _dst: Path) -> None:
            raise OSError("simulated replace failure")

        monkeypatch.setattr(atomic_io.os, "replace", failing_replace)
        with pytest.raises(OSError, match="simulated replace failure"):
            Ed25519Backend.generate_keypair(str(priv_path), str(pub_path))

        assert priv_path.read_bytes() == original_private
        assert sorted(p.name for p in tmp_path.iterdir()) == ["signing.key", "signing.pub"]

        symlink_priv = tmp_path / "symlink.key"
        symlink_priv.symlink_to(priv_path)
        with pytest.raises(ConfigurationError, match="symlink"):
            Ed25519Backend.generate_keypair(str(symlink_priv), str(pub_path))
        assert priv_path.stat().st_mode & 0o777 == 0o600
        assert Ed25519Backend(private_key_path=str(priv_path)).can_sign
        assert not Ed25519Backend(public_key_path=str(pub_path)).can_sign
