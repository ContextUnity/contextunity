"""Tests for Shield PKI database (ShieldDB) and Ed25519Backend verify mode."""

from __future__ import annotations

import base64
import json
import sqlite3
from collections.abc import Callable
from pathlib import Path

import pytest
from contextunity.core.ed25519 import Ed25519Backend
from contextunity.core.exceptions import SecurityError
from contextunity.shield.db import ShieldDB
from contextunity.shield.exceptions import ContextshieldError, ShieldNotFoundError, ShieldPolicyError
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

TokenSigner = Callable[[Ed25519PrivateKey, str, bytes], str]


@pytest.fixture
def db(tmp_path: Path) -> ShieldDB:
    """Create a temporary development-mode ShieldDB."""
    return ShieldDB(str(tmp_path / "test_shield.db"), dev_mode=True)


@pytest.fixture
def keypair() -> tuple[Ed25519PrivateKey, str]:
    """Generate an Ed25519 keypair and DER-encoded public key."""
    private_key = Ed25519PrivateKey.generate()
    pub_der = private_key.public_key().public_bytes(
        encoding=Encoding.DER,
        format=PublicFormat.SubjectPublicKeyInfo,
    )
    return private_key, base64.b64encode(pub_der).decode()


@pytest.fixture
def sign_token() -> TokenSigner:
    """Serialize an Ed25519-signed token accepted by the public verifier."""

    def _sign(private_key: Ed25519PrivateKey, kid: str, payload: bytes) -> str:
        payload_b64 = base64.b64encode(payload).decode()
        signature_b64 = base64.b64encode(private_key.sign(payload_b64.encode())).decode()
        return f"{kid}.{payload_b64}.{signature_b64}"

    return _sign


# ── ShieldDB Tests ──────────────────────────────────────────────


class TestShieldDB:
    """Tests for ShieldDB key management."""

    def test_create_project(self, db: ShieldDB) -> None:
        """Test creating a new project."""
        record = db.create_project("test-project")

        assert record.project_id == "test-project"
        assert record.kid == "test-project:session-v1"
        assert record.algorithm == "ed25519"
        assert record.public_key_b64
        assert record.rotation_count == 0

    def test_persists_hmac_and_private_key_encrypted_at_rest(self, tmp_path: Path) -> None:
        """Persist HMAC and encrypted private key across a ShieldDB reopen."""
        db_path = tmp_path / "shield.db"
        master_key = Fernet.generate_key().decode()
        hmac_secret = "test-secret-123"
        db = ShieldDB(str(db_path), master_key=master_key)

        record = db.create_project("hmac-project", hmac_secret=hmac_secret)

        assert record.hmac_secret == hmac_secret

        with sqlite3.connect(db_path) as connection:
            stored = connection.execute(
                """SELECT private_key_encrypted, hmac_secret_encrypted
                FROM project_keys WHERE project_id = ?""",
                (record.project_id,),
            ).fetchone()

        assert stored is not None
        stored_private_key, stored_hmac_secret = stored
        assert isinstance(stored_private_key, bytes)
        assert isinstance(stored_hmac_secret, str)
        assert b"-----BEGIN PRIVATE KEY-----" not in stored_private_key
        assert hmac_secret not in stored_hmac_secret

        reopened_db = ShieldDB(str(db_path), master_key=master_key)
        restored_private_key = reopened_db.get_private_key(record.project_id)

        assert restored_private_key is not None
        assert reopened_db.decrypt_hmac_secret_text(stored_hmac_secret) == hmac_secret
        assert (
            base64.b64encode(
                restored_private_key.public_key().public_bytes(
                    encoding=Encoding.DER,
                    format=PublicFormat.SubjectPublicKeyInfo,
                )
            ).decode()
            == record.public_key_b64
        )

    @pytest.mark.parametrize(
        "project_id",
        ["Capitalized", "project:segment", "project space", "-prefix", "a" * 64],
    )
    def test_create_project_rejects_malformed_project_id(self, db: ShieldDB, project_id: str) -> None:
        """Reject malformed project identifiers through the public database API."""
        with pytest.raises(ContextshieldError, match="Invalid project_id"):
            db.create_project(project_id)

    def test_create_duplicate_project_raises(self, db: ShieldDB) -> None:
        """Test that creating a duplicate project raises ValueError."""
        db.create_project("dup-project")

        with pytest.raises(ContextshieldError, match="already exists"):
            db.create_project("dup-project")

    def test_get_public_key(self, db: ShieldDB) -> None:
        """Test retrieving a project's public key."""
        db.create_project("key-project")

        result = db.get_public_key("key-project")
        assert result is not None

        pub_b64, algorithm, kid = result
        assert algorithm == "ed25519"
        assert kid == "key-project:session-v1"
        assert len(pub_b64) > 10

    def test_get_public_key_not_found(self, db: ShieldDB) -> None:
        """Test that missing project returns None."""
        assert db.get_public_key("nonexistent") is None

    def test_get_private_key(self, db: ShieldDB) -> None:
        """Test retrieving decrypted private key."""
        db.create_project("priv-project")
        key = db.get_private_key("priv-project")

        assert key is not None
        assert isinstance(key, Ed25519PrivateKey)

    def test_rotate_key(self, db: ShieldDB) -> None:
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

    def test_rotate_nonexistent_raises(self, db: ShieldDB) -> None:
        """Test rotating a nonexistent project raises ValueError."""
        with pytest.raises(ContextshieldError, match="not found"):
            db.rotate_key("ghost")

    def test_list_projects(self, db: ShieldDB) -> None:
        """Test listing all projects."""
        db.create_project("proj-a")
        db.create_project("proj-b")

        projects = db.list_projects()
        assert len(projects) == 2
        ids = [p.project_id for p in projects]
        assert "proj-a" in ids
        assert "proj-b" in ids

    def test_default_policy_created(self, db: ShieldDB) -> None:
        """Test that creating a project also creates a default policy."""
        db.create_project("policy-project")

        policy = db.get_policy("policy-project")
        assert policy is not None
        assert policy.project_id == "policy-project"
        assert policy.max_ttl_seconds == 3600  # short-TTL-first default (1h)
        assert policy.allowed_permissions == ()  # default: empty (no permissions granted)

    def test_update_policy_ttl(self, db: ShieldDB) -> None:
        """Test updating policy TTL."""
        db.create_project("ttl-project")

        updated = db.update_policy("ttl-project", max_ttl_seconds=3600)
        assert updated.max_ttl_seconds == 3600

    def test_update_policy_remove_allow(self, db: ShieldDB) -> None:
        """Test removing an allowed permission."""
        db.create_project("remove-project")
        db.update_policy("remove-project", add_allow=["brain:write", "router:read"])

        updated = db.update_policy("remove-project", remove_allow=["brain:write"])
        assert "brain:write" not in updated.allowed_permissions
        assert "router:read" in updated.allowed_permissions

    def test_update_policy_only(self, db: ShieldDB) -> None:
        """Test whitelisting permissions."""
        db.create_project("only-project")

        updated = db.update_policy("only-project", only_permissions=["brain:read"])
        assert updated.allowed_permissions == ("brain:read",)

    def test_update_policy_blocks_admin_permissions(self, db: ShieldDB) -> None:
        """Test that update_policy blocks assigning reserved administrative permissions."""
        db.create_project("sec-project")

        with pytest.raises(SecurityError, match="reserved administrative"):
            db.update_policy("sec-project", only_permissions=["admin:read"])

        with pytest.raises(SecurityError, match="reserved administrative"):
            db.update_policy("sec-project", add_allow=["shield:policy:write"])

        with pytest.raises(SecurityError, match="reserved administrative"):
            db.update_policy("sec-project", only_permissions=["shield:project_key:rotate"])

    def test_update_policy_overwrites_corrupted_permissions(self, db: ShieldDB) -> None:
        """Test that only_permissions can overwrite a corrupted permissions array."""
        db.create_project("corrupt-perms")

        # Corrupt the permissions column in SQLite directly
        conn = db.open_connection()
        conn.execute(
            "UPDATE project_policies SET allowed_permissions = 'corrupted_json' WHERE project_id = 'corrupt-perms'"
        )
        conn.commit()
        conn.close()

        # get_policy raises ShieldPolicyError due to corrupted permissions
        with pytest.raises(ShieldPolicyError, match="Corrupted permissions array"):
            db.get_policy("corrupt-perms")

        # Incremental update cannot proceed with corrupted policy
        with pytest.raises(ShieldPolicyError, match="Cannot update policy incrementally"):
            db.update_policy("corrupt-perms", add_allow=["brain:read"])

        # Full overwrite with only_permissions replaces corrupted data
        updated = db.update_policy("corrupt-perms", only_permissions=["brain:read"])
        assert updated.allowed_permissions == ("brain:read",)

        # Subsequent get_policy succeeds
        read_back = db.get_policy("corrupt-perms")
        assert read_back is not None
        assert read_back.allowed_permissions == ("brain:read",)

    def test_update_policy_overwrites_corrupted_tenants(self, db: ShieldDB) -> None:
        """Test that only_tenants can overwrite a corrupted allowed_tenants column."""
        db.create_project("corrupt-tenants")

        conn = db.open_connection()
        conn.execute(
            "UPDATE project_policies SET allowed_tenants = 'invalid[json' WHERE project_id = 'corrupt-tenants'"
        )
        conn.commit()
        conn.close()

        with pytest.raises(ShieldPolicyError, match="Corrupted allowed_tenants array"):
            db.get_policy("corrupt-tenants")

        # Full overwrite with only_tenants succeeds
        updated = db.update_policy("corrupt-tenants", only_tenants=["tenant_a", "tenant_b"])
        assert updated.allowed_tenants == ("tenant_a", "tenant_b")

        read_back = db.get_policy("corrupt-tenants")
        assert read_back is not None
        assert read_back.allowed_tenants == ("tenant_a", "tenant_b")

    @pytest.mark.parametrize(
        ("corrupt_column", "replacement_axis"),
        (
            ("allowed_permissions", "tenants"),
            ("allowed_tenants", "permissions"),
        ),
    )
    def test_update_policy_rolls_back_when_other_axis_is_corrupt(
        self, db: ShieldDB, corrupt_column: str, replacement_axis: str
    ) -> None:
        """A replacement cannot commit while the other policy axis remains unreadable."""
        project_id = f"cross-corrupt-{corrupt_column}"
        db.create_project(project_id)
        conn = db.open_connection()
        conn.execute(
            f"UPDATE project_policies SET {corrupt_column} = ? WHERE project_id = ?",
            ("invalid[json", project_id),
        )
        conn.commit()
        before = conn.execute(
            "SELECT max_ttl_seconds, allowed_permissions, allowed_tenants, updated_at "
            "FROM project_policies WHERE project_id = ?",
            (project_id,),
        ).fetchone()
        conn.close()
        assert before is not None

        with pytest.raises(ShieldPolicyError):
            if replacement_axis == "tenants":
                db.update_policy(project_id, only_tenants=["tenant_a"])
            else:
                db.update_policy(project_id, only_permissions=["brain:read"])

        conn = db.open_connection()
        after = conn.execute(
            "SELECT max_ttl_seconds, allowed_permissions, allowed_tenants, updated_at "
            "FROM project_policies WHERE project_id = ?",
            (project_id,),
        ).fetchone()
        conn.close()
        assert after is not None
        assert tuple(after) == tuple(before)

    def test_update_policy_nonexistent_project_raises_not_found(self, db: ShieldDB) -> None:
        """Test that update_policy raises ShieldNotFoundError when the policy row is absent."""
        with pytest.raises(ShieldNotFoundError, match="No readable policy found"):
            db.update_policy("absent-project", only_permissions=["brain:read"])

        with pytest.raises(ShieldNotFoundError, match="No readable policy found"):
            db.update_policy("absent-project", max_ttl_seconds=1800)


# ── Ed25519Backend Verify Mode Tests ────────────────────────────


class TestEd25519BackendVerifyMode:
    """Tests for Ed25519Backend in verify-only mode (public_key_b64)."""

    def test_verify_valid_token(
        self,
        keypair: tuple[Ed25519PrivateKey, str],
        sign_token: TokenSigner,
    ) -> None:
        """Test verifying a correctly signed token."""
        private_key, pub_b64 = keypair
        kid = "test:session-v1"

        backend = Ed25519Backend(public_key_b64=pub_b64, kid=kid)
        assert backend.can_sign is False
        assert backend.algorithm == "ed25519"
        assert backend.active_kid == kid

        payload = json.dumps({"token_id": "t1", "permissions": ["brain:read"]}).encode()
        token_str = sign_token(private_key, kid, payload)

        result = backend.verify(token_str)
        assert result is not None
        assert json.loads(result)["token_id"] == "t1"

    def test_reject_empty_token(self, keypair: tuple[Ed25519PrivateKey, str]) -> None:
        """Test that empty tokens are rejected."""
        _, pub_b64 = keypair
        backend = Ed25519Backend(public_key_b64=pub_b64, kid="test:v1")

        assert backend.verify("") is None
        assert backend.verify("  ") is None

    def test_reject_wrong_format(self, keypair: tuple[Ed25519PrivateKey, str]) -> None:
        """Test that tokens with wrong format are rejected."""
        _, pub_b64 = keypair
        backend = Ed25519Backend(public_key_b64=pub_b64, kid="test:v1")

        # 2-part format (legacy, allowed by Ed25519Backend but no pub key match)
        assert backend.verify("a.b.c.d") is None


# ── End-to-End: ShieldDB + Ed25519Backend ──────────────────────


class TestPKIEndToEnd:
    """Test the full flow: create project → sign → verify."""

    def test_create_project_and_verify_token(self, db: ShieldDB, sign_token: TokenSigner) -> None:
        """Test full lifecycle: create, sign, verify."""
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

        token_str = sign_token(private_key, record.kid, payload)

        # Now verify using only public key
        backend = Ed25519Backend(public_key_b64=record.public_key_b64, kid=record.kid)
        result = backend.verify(token_str)

        assert result is not None
        data = json.loads(result)
        assert data["token_id"] == "session:e2e-project:123"
        assert "brain:read" in data["permissions"]

    def test_rotated_key_invalidates_old_tokens(self, db: ShieldDB, sign_token: TokenSigner) -> None:
        """Test that key rotation invalidates tokens signed with old key."""
        record = db.create_project("rot-project")

        # Sign with old key
        old_private = db.get_private_key("rot-project")
        assert old_private is not None
        old_token = sign_token(old_private, record.kid, b'{"token_id":"old"}')

        # Rotate
        new_record = db.rotate_key("rot-project")

        # Old token should fail with new public key
        new_backend = Ed25519Backend(public_key_b64=new_record.public_key_b64, kid=new_record.kid)
        assert new_backend.verify(old_token) is None

        # New key should work
        new_private = db.get_private_key("rot-project")
        assert new_private is not None
        new_token = sign_token(new_private, new_record.kid, b'{"token_id":"new"}')

        assert new_backend.verify(new_token) is not None
