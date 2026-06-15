"""Tests for Shield PKI database (ShieldDB) and Ed25519Backend verify mode."""

from __future__ import annotations

import base64
import json

import pytest
from contextunity.core.ed25519 import Ed25519Backend
from contextunity.core.exceptions import SecurityError
from contextunity.shield.db import ShieldDB
from contextunity.shield.exceptions import ContextshieldError

# ── ShieldDB Tests ──────────────────────────────────────────────


class TestShieldDB:
    """Tests for ShieldDB key management."""

    @pytest.fixture
    def db(self, tmp_path):
        """Create a temporary ShieldDB."""
        db_path = str(tmp_path / "test_shield.db")
        return ShieldDB(db_path, dev_mode=True)

    @pytest.fixture
    def encrypted_db(self, tmp_path):
        """Create a ShieldDB with encryption enabled."""
        from cryptography.fernet import Fernet

        db_path = str(tmp_path / "test_shield_encrypted.db")
        master_key = Fernet.generate_key().decode()
        return ShieldDB(db_path, master_key=master_key)

    def test_create_project(self, db):
        """Test creating a new project."""
        record = db.create_project("test-project")

        assert record.project_id == "test-project"
        assert record.kid == "test-project:session-v1"
        assert record.algorithm == "ed25519"
        assert record.public_key_b64
        assert record.rotation_count == 0

    def test_create_project_with_hmac(self, db):
        """Test creating a project with bound HMAC secret."""
        record = db.create_project("hmac-project", hmac_secret="test-secret-123")

        assert record.project_id == "hmac-project"
        assert record.hmac_secret == "test-secret-123"

    def test_create_duplicate_project_raises(self, db):
        """Test that creating a duplicate project raises ValueError."""
        db.create_project("dup-project")

        with pytest.raises(ContextshieldError, match="already exists"):
            db.create_project("dup-project")

    def test_get_public_key(self, db):
        """Test retrieving a project's public key."""
        db.create_project("key-project")

        result = db.get_public_key("key-project")
        assert result is not None

        pub_b64, algorithm, kid = result
        assert algorithm == "ed25519"
        assert kid == "key-project:session-v1"
        assert len(pub_b64) > 10

    def test_get_public_key_not_found(self, db):
        """Test that missing project returns None."""
        assert db.get_public_key("nonexistent") is None

    def test_get_private_key(self, db):
        """Test retrieving decrypted private key."""
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

        db.create_project("priv-project")
        key = db.get_private_key("priv-project")

        assert key is not None
        assert isinstance(key, Ed25519PrivateKey)

    def test_get_private_key_encrypted(self, encrypted_db):
        """Test private key roundtrip with encryption."""
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

        encrypted_db.create_project("enc-project")
        key = encrypted_db.get_private_key("enc-project")

        assert key is not None
        assert isinstance(key, Ed25519PrivateKey)

    def test_rotate_key(self, db):
        """Test key rotation."""
        db.create_project("rotate-project")

        rotated = db.rotate_key("rotate-project")
        assert rotated.kid == "rotate-project:session-v2"
        assert rotated.rotation_count == 1

        # Second rotation
        rotated2 = db.rotate_key("rotate-project")
        assert rotated2.kid == "rotate-project:session-v3"
        assert rotated2.rotation_count == 2

        # Public key should be different
        assert rotated.public_key_b64 != rotated2.public_key_b64

    def test_rotate_nonexistent_raises(self, db):
        """Test rotating a nonexistent project raises ValueError."""
        with pytest.raises(ContextshieldError, match="not found"):
            db.rotate_key("ghost")

    def test_list_projects(self, db):
        """Test listing all projects."""
        db.create_project("proj-a")
        db.create_project("proj-b")

        projects = db.list_projects()
        assert len(projects) == 2
        ids = [p.project_id for p in projects]
        assert "proj-a" in ids
        assert "proj-b" in ids

    def test_default_policy_created(self, db):
        """Test that creating a project also creates a default policy."""
        db.create_project("policy-project")

        policy = db.get_policy("policy-project")
        assert policy is not None
        assert policy.project_id == "policy-project"
        assert policy.max_ttl_seconds == 86400
        assert policy.allowed_permissions == ()  # default: empty (no permissions granted)

    def test_update_policy_ttl(self, db):
        """Test updating policy TTL."""
        db.create_project("ttl-project")

        updated = db.update_policy("ttl-project", max_ttl_seconds=3600)
        assert updated.max_ttl_seconds == 3600

    def test_update_policy_remove_allow(self, db):
        """Test removing an allowed permission."""
        db.create_project("remove-project")
        db.update_policy("remove-project", add_allow=["brain:write", "router:read"])

        updated = db.update_policy("remove-project", remove_allow=["brain:write"])
        assert "brain:write" not in updated.allowed_permissions
        assert "router:read" in updated.allowed_permissions

    def test_update_policy_only(self, db):
        """Test whitelisting permissions."""
        db.create_project("only-project")

        updated = db.update_policy("only-project", only_permissions=["brain:read"])
        assert updated.allowed_permissions == ("brain:read",)

    def test_update_policy_blocks_admin_permissions(self, db):
        """Test that update_policy blocks assigning reserved administrative permissions."""
        db.create_project("sec-project")

        with pytest.raises(SecurityError, match="reserved administrative"):
            db.update_policy("sec-project", only_permissions=["admin:read"])

        with pytest.raises(SecurityError, match="reserved administrative"):
            db.update_policy("sec-project", add_allow=["shield:policy:write"])

        with pytest.raises(SecurityError, match="reserved administrative"):
            db.update_policy("sec-project", only_permissions=["shield:project_key:rotate"])

    def test_revoke_project_tokens(self, db):
        """Test token revocation."""
        db.create_project("revoke-project")

        count = db.revoke_project_tokens("revoke-project", reason="compromised")
        assert count == 1

    def test_is_revoked(self, db):
        """Test revocation check."""
        db.revoke_project_tokens("test-proj")

        # The revocation_id is generated internally — this tests the interface
        assert not db.is_revoked("nonexistent-revocation-id")


# ── Ed25519Backend Verify Mode Tests ────────────────────────────


class TestEd25519BackendVerifyMode:
    """Tests for Ed25519Backend in verify-only mode (public_key_b64)."""

    @pytest.fixture
    def keypair(self):
        """Generate a test keypair."""
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cryptography.hazmat.primitives.serialization import (
            Encoding,
            PublicFormat,
        )

        private_key = Ed25519PrivateKey.generate()
        public_key = private_key.public_key()

        pub_der = public_key.public_bytes(
            encoding=Encoding.DER,
            format=PublicFormat.SubjectPublicKeyInfo,
        )
        pub_b64 = base64.b64encode(pub_der).decode()

        return private_key, pub_b64

    def test_verify_valid_token(self, keypair):
        """Test verifying a correctly signed token."""
        private_key, pub_b64 = keypair
        kid = "test:session-v1"

        backend = Ed25519Backend(public_key_b64=pub_b64, kid=kid)
        assert backend.can_sign is False
        assert backend.algorithm == "ed25519"
        assert backend.active_kid == kid

        # Create a valid signed token
        payload = json.dumps({"token_id": "t1", "permissions": ["brain:read"]}).encode()
        payload_b64 = base64.b64encode(payload).decode()
        signature = private_key.sign(payload_b64.encode())
        sig_b64 = base64.b64encode(signature).decode()

        token_str = f"{kid}.{payload_b64}.{sig_b64}"

        result = backend.verify(token_str)
        assert result is not None
        assert json.loads(result)["token_id"] == "t1"

    def test_reject_tampered_token(self, keypair):
        """Test that tampered tokens are rejected."""
        private_key, pub_b64 = keypair
        kid = "test:session-v1"

        backend = Ed25519Backend(public_key_b64=pub_b64, kid=kid)

        # Create a valid token then tamper with payload
        payload = json.dumps({"token_id": "t1"}).encode()
        payload_b64 = base64.b64encode(payload).decode()
        signature = private_key.sign(payload_b64.encode())
        sig_b64 = base64.b64encode(signature).decode()

        # Tamper with payload
        tampered_payload = base64.b64encode(b'{"token_id":"hacked"}').decode()
        tampered_token = f"{kid}.{tampered_payload}.{sig_b64}"

        assert backend.verify(tampered_token) is None

    def test_reject_empty_token(self, keypair):
        """Test that empty tokens are rejected."""
        _, pub_b64 = keypair
        backend = Ed25519Backend(public_key_b64=pub_b64, kid="test:v1")

        assert backend.verify("") is None
        assert backend.verify("  ") is None

    def test_reject_wrong_format(self, keypair):
        """Test that tokens with wrong format are rejected."""
        _, pub_b64 = keypair
        backend = Ed25519Backend(public_key_b64=pub_b64, kid="test:v1")

        # 2-part format (legacy, allowed by Ed25519Backend but no pub key match)
        assert backend.verify("a.b.c.d") is None

    def test_sign_raises(self, keypair):
        """Test that sign() raises on verify-only backend."""
        _, pub_b64 = keypair
        backend = Ed25519Backend(public_key_b64=pub_b64, kid="test:v1")

        with pytest.raises(SecurityError, match="cannot sign"):
            backend.sign(b"test")


# ── End-to-End: ShieldDB + Ed25519Backend ──────────────────────


class TestPKIEndToEnd:
    """Test the full flow: create project → sign → verify."""

    def test_create_project_and_verify_token(self, tmp_path):
        """Test full lifecycle: create, sign, verify."""
        db = ShieldDB(str(tmp_path / "e2e.db"), dev_mode=True)
        record = db.create_project("e2e-project")

        # Get private key and sign a token
        private_key = db.get_private_key("e2e-project")
        assert private_key is not None

        payload = json.dumps(
            {
                "token_id": "session:e2e-project:123",
                "permissions": ["brain:read", "tools:register"],
                "allowed_tenants": ["e2e-project"],
            }
        ).encode()

        payload_b64 = base64.b64encode(payload).decode()
        signature = private_key.sign(payload_b64.encode())
        sig_b64 = base64.b64encode(signature).decode()

        token_str = f"{record.kid}.{payload_b64}.{sig_b64}"

        # Now verify using only public key
        backend = Ed25519Backend(public_key_b64=record.public_key_b64, kid=record.kid)
        result = backend.verify(token_str)

        assert result is not None
        data = json.loads(result)
        assert data["token_id"] == "session:e2e-project:123"
        assert "brain:read" in data["permissions"]

    def test_rotated_key_invalidates_old_tokens(self, tmp_path):
        """Test that key rotation invalidates tokens signed with old key."""
        db = ShieldDB(str(tmp_path / "rotate.db"), dev_mode=True)
        record = db.create_project("rot-project")

        # Sign with old key
        old_private = db.get_private_key("rot-project")
        assert old_private is not None
        payload = base64.b64encode(b'{"token_id":"old"}').decode()
        sig = base64.b64encode(old_private.sign(payload.encode())).decode()
        old_token = f"{record.kid}.{payload}.{sig}"

        # Rotate
        new_record = db.rotate_key("rot-project")

        # Old token should fail with new public key
        new_backend = Ed25519Backend(public_key_b64=new_record.public_key_b64, kid=new_record.kid)
        assert new_backend.verify(old_token) is None

        # New key should work
        new_private = db.get_private_key("rot-project")
        assert new_private is not None
        new_payload = base64.b64encode(b'{"token_id":"new"}').decode()
        new_sig = base64.b64encode(new_private.sign(new_payload.encode())).decode()
        new_token = f"{new_record.kid}.{new_payload}.{new_sig}"

        assert new_backend.verify(new_token) is not None
