"""Tests for DelegationChain."""

import time

import pytest
from contextunity.core.exceptions import ConfigurationError, SecurityError
from contextunity.shield.delegation import AttenuationBlock, ChainToken, DelegationChain


@pytest.fixture
def keypair(tmp_path):
    """Generate Ed25519 keypair for testing."""
    from contextunity.core.ed25519 import Ed25519Backend

    priv = str(tmp_path / "chain.key")
    pub = str(tmp_path / "chain.pub")
    Ed25519Backend.generate_keypair(priv, pub)
    return priv, pub


@pytest.fixture
def signer(keypair):
    from contextunity.core.ed25519 import Ed25519Backend

    return Ed25519Backend(private_key_path=keypair[0])


@pytest.fixture
def verifier(keypair):
    from contextunity.core.ed25519 import Ed25519Backend

    return Ed25519Backend(public_key_path=keypair[1])


class TestDelegationChain:
    def test_mint_root(self, signer) -> None:
        """Root block creates a valid single-block chain."""
        chain = DelegationChain(signer=signer)
        token = chain.mint_root(
            permissions=["admin:read", "admin:write"],
            allowed_tenants=["tenant_b"],
            ttl=3600,
        )
        assert len(token.chain) == 1
        assert token.chain[0].index == 0
        assert token.effective_permissions == ("admin:read", "admin:write")
        assert token.effective_tenants == ("tenant_b",)
        assert token.revocation_id is not None

    def test_verify_root(self, signer, verifier) -> None:
        """Root-only chain passes verification."""
        chain = DelegationChain(signer=signer)
        token = chain.mint_root(
            permissions=["brain:read"],
            allowed_tenants=["tenant_b"],
            ttl=3600,
        )
        assert chain.verify(token, verifier=verifier) is True

    def test_attenuate_permissions(self, signer, verifier) -> None:
        """Attenuation restricts permissions."""
        chain = DelegationChain(signer=signer)
        root = chain.mint_root(
            permissions=["brain:read", "brain:write", "commerce:read"],
            allowed_tenants=["tenant_b"],
            ttl=3600,
        )
        attenuated = chain.attenuate(root, permissions=["brain:read"])
        assert len(attenuated.chain) == 2
        assert attenuated.effective_permissions == ("brain:read",)
        assert chain.verify(attenuated, verifier=verifier) is True

    def test_attenuate_tenants(self, signer, verifier) -> None:
        """Attenuation restricts tenants."""
        chain = DelegationChain(signer=signer)
        root = chain.mint_root(
            permissions=["brain:read"],
            allowed_tenants=["tenant_b", "tenant_c"],
            ttl=3600,
        )
        attenuated = chain.attenuate(root, allowed_tenants=["tenant_b"])
        assert attenuated.effective_tenants == ("tenant_b",)
        assert chain.verify(attenuated, verifier=verifier) is True

    def test_attenuate_ttl(self, signer, verifier) -> None:
        """Attenuation restricts TTL."""
        chain = DelegationChain(signer=signer)
        root = chain.mint_root(
            permissions=["brain:read"],
            ttl=3600,
        )
        attenuated = chain.attenuate(root, ttl=60)
        # Attenuated expiry should be much sooner
        assert attenuated.effective_expiry is not None
        assert root.effective_expiry is not None
        assert attenuated.effective_expiry < root.effective_expiry
        assert chain.verify(attenuated, verifier=verifier) is True

    def test_multi_hop_attenuation(self, signer, verifier) -> None:
        """Three-level chain (Router → Brain → Worker)."""
        chain = DelegationChain(signer=signer)

        # Router creates root
        root = chain.mint_root(
            permissions=["router:execute", "brain:read", "brain:write"],
            allowed_tenants=["tenant_b"],
            ttl=3600,
        )

        # Dispatcher attenuates for Brain
        brain_token = chain.attenuate(
            root,
            permissions=["brain:read", "brain:write"],
            ttl=300,
        )

        # Brain attenuates for Worker
        worker_token = chain.attenuate(
            brain_token,
            permissions=["brain:read"],
            ttl=60,
        )

        assert len(worker_token.chain) == 3
        assert worker_token.effective_permissions == ("brain:read",)
        assert chain.verify(worker_token, verifier=verifier) is True

    def test_expansion_clamped(self, signer, verifier) -> None:
        """Attempting to expand permissions raises an explicit PermissionError."""
        chain = DelegationChain(signer=signer)
        root = chain.mint_root(
            permissions=["brain:read"],
            allowed_tenants=["tenant_b"],
            ttl=3600,
        )
        # Try to add a permission that root doesn't have
        with pytest.raises(SecurityError, match="Delegation violation: requested permissions exceed parent scope"):
            chain.attenuate(
                root,
                permissions=["brain:read", "admin:write"],  # admin:write not in root!
            )

    def test_serialization_roundtrip(self, signer, verifier) -> None:
        """Chain serializes and deserializes correctly."""
        chain = DelegationChain(signer=signer)
        root = chain.mint_root(
            token_id="serial-test",
            permissions=["brain:read"],
            allowed_tenants=["tenant_b"],
            ttl=3600,
        )
        attenuated = chain.attenuate(root, ttl=60)

        serialized = attenuated.serialize()
        restored = ChainToken.deserialize(serialized)

        assert restored.token_id == "serial-test"
        assert len(restored.chain) == 2
        assert restored.effective_permissions == ("brain:read",)
        # Verify the restored chain
        assert chain.verify(restored, verifier=verifier) is True

    def test_tampered_chain_rejected(self, signer, verifier) -> None:
        """Tampering with a block's permissions invalidates the chain."""
        chain = DelegationChain(signer=signer)
        root = chain.mint_root(
            permissions=["brain:read"],
            ttl=3600,
        )
        # Tamper: replace block with different permissions
        tampered_block = AttenuationBlock(
            index=0,
            permissions=("admin:write",),  # CHANGED!
            allowed_tenants=root.chain[0].allowed_tenants,
            exp_unix=root.chain[0].exp_unix,
            kid=root.chain[0].kid,
            signature=root.chain[0].signature,
        )
        tampered = ChainToken(
            token_id=root.token_id,
            chain=(tampered_block,),
        )
        assert chain.verify(tampered, verifier=verifier) is False

    def test_expired_chain_rejected(self, signer, verifier) -> None:
        """Expired chain is rejected."""
        chain = DelegationChain(signer=signer)
        root = chain.mint_root(
            permissions=["brain:read"],
            ttl=0.001,  # Expires almost immediately
        )
        time.sleep(0.01)
        assert chain.verify(root, verifier=verifier) is False

    def test_wrong_key_rejected(self, signer, tmp_path) -> None:
        """Chain signed with different key is rejected."""
        from contextunity.core.ed25519 import Ed25519Backend

        # Different verifier keypair
        other_pub = str(tmp_path / "other.pub")
        other_priv = str(tmp_path / "other.key")
        Ed25519Backend.generate_keypair(other_priv, other_pub)
        wrong_verifier = Ed25519Backend(public_key_path=other_pub)

        chain = DelegationChain(signer=signer)
        root = chain.mint_root(
            permissions=["brain:read"],
            ttl=3600,
        )
        assert chain.verify(root, verifier=wrong_verifier) is False

    def test_no_signer_cannot_mint(self) -> None:
        """Chain without signer cannot mint root."""
        chain = DelegationChain()
        with pytest.raises(ConfigurationError, match="no signer"):
            chain.mint_root(permissions=["brain:read"], ttl=3600)

    def test_no_signer_cannot_attenuate(self, signer) -> None:
        """Chain without signer cannot attenuate."""
        chain_with_signer = DelegationChain(signer=signer)
        root = chain_with_signer.mint_root(permissions=["brain:read"], ttl=3600)

        chain_without = DelegationChain()
        with pytest.raises(ConfigurationError, match="no signer"):
            chain_without.attenuate(root, permissions=["brain:read"])

    def test_empty_chain_rejected(self, signer, verifier) -> None:
        """Empty chain is rejected."""
        empty = ChainToken(token_id="empty", chain=())
        chain = DelegationChain()
        assert chain.verify(empty, verifier=verifier) is False
