"""Tests for DelegationChain."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from contextunity.core.ed25519 import Ed25519Backend
from contextunity.core.exceptions import ConfigurationError, SecurityError
from contextunity.shield.delegation import AttenuationBlock, ChainToken, DelegationChain


@pytest.fixture
def keypair(tmp_path: Path) -> tuple[str, str]:
    """Generate Ed25519 keypair for testing."""
    from contextunity.core.ed25519 import Ed25519Backend

    priv = str(tmp_path / "chain.key")
    pub = str(tmp_path / "chain.pub")
    Ed25519Backend.generate_keypair(priv, pub)
    return priv, pub


@pytest.fixture
def signer(keypair: tuple[str, str]) -> Ed25519Backend:
    from contextunity.core.ed25519 import Ed25519Backend

    return Ed25519Backend(private_key_path=keypair[0])


@pytest.fixture
def verifier(keypair: tuple[str, str]) -> Ed25519Backend:
    from contextunity.core.ed25519 import Ed25519Backend

    return Ed25519Backend(public_key_path=keypair[1])


class TestDelegationChain:
    def test_mint_root(self, signer: Ed25519Backend) -> None:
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
        assert token.token_id.startswith("tok-")
        assert token.revocation_id is not None

    def test_verify_root(self, signer: Ed25519Backend, verifier: Ed25519Backend) -> None:
        """Root-only chain passes verification."""
        chain = DelegationChain(signer=signer)
        token = chain.mint_root(
            permissions=["brain:read"],
            allowed_tenants=["tenant_b"],
            ttl=3600,
        )
        assert chain.verify(token, verifier=verifier) is True

    def test_attenuate_permissions(self, signer: Ed25519Backend, verifier: Ed25519Backend) -> None:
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

    def test_attenuate_tenants(self, signer: Ed25519Backend, verifier: Ed25519Backend) -> None:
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

    def test_attenuate_ttl(self, signer: Ed25519Backend, verifier: Ed25519Backend) -> None:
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

    def test_multi_hop_attenuation(self, signer: Ed25519Backend, verifier: Ed25519Backend) -> None:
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

    def test_expansion_clamped(self, signer: Ed25519Backend, verifier: Ed25519Backend) -> None:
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

    def test_serialization_roundtrip(self, signer: Ed25519Backend, verifier: Ed25519Backend) -> None:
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

    def test_tampered_chain_rejected(self, signer: Ed25519Backend, verifier: Ed25519Backend) -> None:
        """Tampering with a block's permissions invalidates the chain even with valid payload_b64."""
        chain = DelegationChain(signer=signer)
        root = chain.mint_root(
            permissions=["brain:read"],
            ttl=3600,
        )
        # Tamper: replace block with different permissions while keeping valid payload_b64 and signature
        tampered_block = AttenuationBlock(
            index=0,
            permissions=("admin:write",),  # CHANGED!
            allowed_tenants=root.chain[0].allowed_tenants,
            exp_unix=root.chain[0].exp_unix,
            kid=root.chain[0].kid,
            signature=root.chain[0].signature,
            payload_b64=root.chain[0].payload_b64,
        )
        tampered = ChainToken(
            token_id=root.token_id,
            chain=(tampered_block,),
        )
        assert chain.verify(tampered, verifier=verifier) is False

    def test_tampered_chain_empty_payload_rejected(self, signer: Ed25519Backend, verifier: Ed25519Backend) -> None:
        """A block with an empty or missing payload_b64 fails signature verification."""
        chain = DelegationChain(signer=signer)
        root = chain.mint_root(
            permissions=["brain:read"],
            ttl=3600,
        )
        assert root.chain[0].exp_unix is not None
        tampered_block = AttenuationBlock(
            index=0,
            permissions=("admin:write",),
            allowed_tenants=root.chain[0].allowed_tenants,
            exp_unix=root.chain[0].exp_unix,
            kid=root.chain[0].kid,
            signature=root.chain[0].signature,
            payload_b64="",
        )
        tampered = ChainToken(
            token_id=root.token_id,
            chain=(tampered_block,),
        )
        assert chain.verify(tampered, verifier=verifier) is False

    def test_tampered_chain_tenants_rejected(self, signer: Ed25519Backend, verifier: Ed25519Backend) -> None:
        """Tampering with allowed_tenants while keeping valid payload_b64 is rejected."""
        chain = DelegationChain(signer=signer)
        root = chain.mint_root(
            permissions=["brain:read"],
            allowed_tenants=["tenant_a"],
            ttl=3600,
        )
        tampered_block = AttenuationBlock(
            index=0,
            permissions=root.chain[0].permissions,
            allowed_tenants=("tenant_a", "tenant_forged"),  # CHANGED!
            exp_unix=root.chain[0].exp_unix,
            kid=root.chain[0].kid,
            signature=root.chain[0].signature,
            payload_b64=root.chain[0].payload_b64,
        )
        tampered = ChainToken(
            token_id=root.token_id,
            chain=(tampered_block,),
        )
        assert chain.verify(tampered, verifier=verifier) is False

    def test_tampered_chain_exp_unix_rejected(self, signer: Ed25519Backend, verifier: Ed25519Backend) -> None:
        """Tampering with exp_unix while keeping valid payload_b64 is rejected."""
        chain = DelegationChain(signer=signer)
        root = chain.mint_root(
            permissions=["brain:read"],
            ttl=3600,
        )
        assert root.chain[0].exp_unix is not None
        tampered_block = AttenuationBlock(
            index=0,
            permissions=root.chain[0].permissions,
            allowed_tenants=root.chain[0].allowed_tenants,
            exp_unix=root.chain[0].exp_unix + 7200,  # CHANGED!
            kid=root.chain[0].kid,
            signature=root.chain[0].signature,
            payload_b64=root.chain[0].payload_b64,
        )
        tampered = ChainToken(
            token_id=root.token_id,
            chain=(tampered_block,),
        )
        assert chain.verify(tampered, verifier=verifier) is False

    def test_expired_chain_rejected(self, signer: Ed25519Backend, verifier: Ed25519Backend) -> None:
        """Expired chain is rejected."""
        chain = DelegationChain(signer=signer)
        root = chain.mint_root(
            permissions=["brain:read"],
            ttl=-1,
        )
        assert chain.verify(root, verifier=verifier) is False

    def test_wrong_key_rejected(self, signer: Ed25519Backend, tmp_path: Path) -> None:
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

    def test_no_signer_cannot_attenuate(self, signer: Ed25519Backend) -> None:
        """Chain without signer cannot attenuate."""
        chain_with_signer = DelegationChain(signer=signer)
        root = chain_with_signer.mint_root(permissions=["brain:read"], ttl=3600)

        chain_without = DelegationChain()
        with pytest.raises(ConfigurationError, match="no signer"):
            chain_without.attenuate(root, permissions=["brain:read"])

    def test_empty_chain_rejected(self, signer: Ed25519Backend, verifier: Ed25519Backend) -> None:
        """Empty chain is rejected."""
        empty = ChainToken(token_id="empty", chain=())
        chain = DelegationChain()
        assert chain.verify(empty, verifier=verifier) is False


class TestTenantAttenuationSemantics:
    """Empty allowed_tenants grants nothing — only admin:all may adopt tenants.

    Pins the cross-service contract: Shield chain attenuation must match core
    TokenBuilder semantics and Brain admin handlers, where an empty
    allowed_tenants list is never treated as cross-tenant access.
    """

    def test_empty_tenant_parent_rejects_tenant_widening(self, signer: Ed25519Backend) -> None:
        """A non-admin parent with no tenants cannot delegate tenant access."""
        chain = DelegationChain(signer=signer)
        root = chain.mint_root(permissions=["brain:read"], ttl=3600)
        with pytest.raises(SecurityError, match="requested tenants exceed parent scope"):
            chain.attenuate(root, allowed_tenants=["tenant_x"])

    def test_admin_all_parent_may_adopt_tenants(self, signer: Ed25519Backend, verifier: Ed25519Backend) -> None:
        """An explicit admin:all parent may scope a child to named tenants."""
        chain = DelegationChain(signer=signer)
        root = chain.mint_root(permissions=["admin:all"], ttl=3600)
        attenuated = chain.attenuate(root, allowed_tenants=["tenant_x"])
        assert attenuated.effective_tenants == ("tenant_x",)
        assert chain.verify(attenuated, verifier=verifier) is True

    def test_tenant_expansion_rejected_not_silently_clamped(self, signer: Ed25519Backend) -> None:
        """Requesting tenants beyond a non-empty parent raises an error."""
        chain = DelegationChain(signer=signer)
        root = chain.mint_root(
            permissions=["brain:read"],
            allowed_tenants=["tenant_b"],
            ttl=3600,
        )
        with pytest.raises(SecurityError, match="requested tenants exceed parent scope"):
            chain.attenuate(root, allowed_tenants=["tenant_b", "other"])

    def test_verify_rejects_forged_tenant_widening_block(
        self, signer: Ed25519Backend, verifier: Ed25519Backend
    ) -> None:
        """A signed child block that introduces tenants over an empty non-admin parent fails verification."""
        chain = DelegationChain(signer=signer)
        root = chain.mint_root(permissions=["brain:read"], ttl=3600)
        content_json = json.dumps(
            {
                "index": 1,
                "permissions": sorted(("brain:read",)),
                "allowed_tenants": sorted(("tenant_x",)),
                "exp_unix": root.chain[0].exp_unix,
            },
            sort_keys=True,
        ).encode()
        signed = signer.sign(content_json)
        forged_block = AttenuationBlock(
            index=1,
            permissions=("brain:read",),
            allowed_tenants=("tenant_x",),
            exp_unix=root.chain[0].exp_unix,
            kid=signed.kid,
            signature=signed.signature,
            payload_b64=signed.payload,
        )
        forged = ChainToken(
            token_id=root.token_id,
            chain=root.chain + (forged_block,),
            revocation_id=root.revocation_id,
        )
        assert chain.verify(forged, verifier=verifier) is False

    def test_verify_accepts_admin_parent_tenant_adoption(
        self, signer: Ed25519Backend, verifier: Ed25519Backend
    ) -> None:
        """Verification allows tenant adoption only when the parent carries admin:all."""
        chain = DelegationChain(signer=signer)
        root = chain.mint_root(permissions=["admin:all"], ttl=3600)
        child = chain.attenuate(root, allowed_tenants=["tenant_x"])
        assert chain.verify(child, verifier=verifier) is True
