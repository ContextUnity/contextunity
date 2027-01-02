"""Tests for Shield PKI database (ShieldDB) and Ed25519Backend verify mode."""

from __future__ import annotations

import asyncio
import base64
import gc
import json
import sqlite3
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from contextvars import ContextVar
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock
from weakref import ref

import pytest
from contextunity.core.ed25519 import Ed25519Backend
from contextunity.core.exceptions import SecurityError
from contextunity.core.permissions import Permissions
from contextunity.core.signing import HmacBackend
from contextunity.core.testing.auth import mint_project_token
from contextunity.core.token_utils.serialization import token_to_payload_dict
from contextunity.core.tokens import TokenKind
from contextunity.shield.db import ShieldDB, sqlite_access
from contextunity.shield.db.models import ProjectPolicy
from contextunity.shield.db.pki import ProjectSigningKey
from contextunity.shield.db.policy import PolicyCeilingField
from contextunity.shield.db.sqlite_access import run_blocking, run_exclusive
from contextunity.shield.exceptions import ContextshieldError, ShieldNotFoundError, ShieldPolicyError
from contextunity.shield.helpers import protobuf_response, request_payload
from contextunity.shield.service.handlers import pki_policy
from contextunity.shield.service.handlers.pki import PKIHandler
from contextunity.shield.service.handlers.pki_bootstrap import verify_project_bootstrap_token
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from grpc.aio import Metadata
from tenant_transport_context import AbortContext

TokenSigner = Callable[[Ed25519PrivateKey, str, bytes], str]

_ISSUE = Permissions.SHIELD_SESSION_TOKEN_ISSUE
_BOOTSTRAP_SECRET = "bootstrap-secret"

_DbWrite = Callable[[ShieldDB], object]
_LOCKED_WRITES: dict[str, _DbWrite] = {
    "narrow-permissions": lambda db: db.narrow_policy("target", PolicyCeilingField.PERMISSIONS, [" brain:read ", " "]),
    "narrow-tenants": lambda db: db.narrow_policy("target", PolicyCeilingField.TENANTS, [" tenant-a ", " "]),
    "update-tenants": lambda db: db.update_policy("target", only_tenants=[" tenant-a ", " "]),
    "update-ttl": lambda db: db.update_policy("target", max_ttl_seconds=60),
    "rotate": lambda db: db.rotate_key("target"),
}
_VANISHING_WRITES: dict[str, _DbWrite] = {
    "narrow": lambda db: db.narrow_policy("vanishing", PolicyCeilingField.TENANTS, []),
    "update": lambda db: db.update_policy("vanishing", max_ttl_seconds=60),
}


class _AuthContext(AbortContext):
    """RPC context that carries the given authorization metadata."""

    def __init__(self, *metadata: tuple[str, str | bytes]) -> None:
        super().__init__()
        self._metadata = Metadata(*metadata)

    def invocation_metadata(self) -> Metadata | None:
        return self._metadata


def _bearer(token: str) -> _AuthContext:
    return _AuthContext(("authorization", f"Bearer {token}"))


def _hmac_bootstrap(project_id: str) -> _AuthContext:
    return _AuthContext(*HmacBackend(project_id, _BOOTSTRAP_SECRET).get_auth_metadata())


class _WriteGate:
    """Hold every call of one database write on its worker thread until the test releases it."""

    def __init__(self, run: Callable[..., object], first_error: Exception | None = None) -> None:
        self._loop = asyncio.get_running_loop()
        self._run = run
        self._first_error = first_error
        self.started: asyncio.Queue[None] = asyncio.Queue()
        self.release = threading.Event()
        self.released: list[bool] = []
        self.calls: list[tuple[object, ...]] = []

    def __call__(self, *args: object, **kwargs: object) -> object:
        self.calls.append(args)
        _ = self._loop.call_soon_threadsafe(self.started.put_nowait, None)
        self.released.append(self.release.wait(10))
        if self._first_error is not None and len(self.calls) == 1:
            raise self._first_error
        return self._run(*args, **kwargs)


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
        ["Capitalized", "project:segment", "project space", "-prefix", "a" * 64, "valid-proj\n"],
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
        assert db.get_private_key("nonexistent") is None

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

    def test_update_policy_overwrites_permissions_under_another_master_key(self, tmp_path: Path) -> None:
        """Permissions that the configured key cannot decrypt are replaceable but not extendable."""
        db = ShieldDB(str(tmp_path / "shield.db"), master_key=Fernet.generate_key().decode())
        db.create_project("foreign-key")
        with closing(db.open_connection()) as connection, connection:
            _ = connection.execute(
                "UPDATE project_policies SET allowed_permissions = ?",
                (Fernet(Fernet.generate_key()).encrypt(b"[]").decode(),),
            )

        with pytest.raises(ShieldPolicyError, match="Cannot update policy incrementally"):
            db.update_policy("foreign-key", add_allow=["brain:read"])
        assert db.update_policy("foreign-key", only_permissions=["brain:read"]).allowed_permissions == ("brain:read",)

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

        with pytest.raises(ShieldNotFoundError, match="No readable policy found"):
            db.narrow_policy("absent-project", PolicyCeilingField.TENANTS, ["absent-project"])

        with pytest.raises(ShieldNotFoundError, match="No readable policy found"):
            db.narrow_policy("absent-project", PolicyCeilingField.PERMISSIONS, [])

        assert db.narrow_policy("absent-project", PolicyCeilingField.TENANTS, ["b", "a"]) == ("a", "b")
        assert db.narrow_policy("absent-project", PolicyCeilingField.PERMISSIONS, ["brain:read"]) == ("brain:read",)

    def test_update_policy_resolves_permission_deltas(self, db: ShieldDB) -> None:
        """Additions keep order without duplicates, removals apply last, and no change writes nothing."""
        db.create_project("delta-project", permissions=["brain:read", "router:read"])
        before = db.get_policy("delta-project")
        assert before is not None

        assert db.update_policy("delta-project") == before
        updated = db.update_policy(
            "delta-project", add_allow=["brain:read", " brain:write ", " ", "tool:x"], remove_allow=["tool:x"]
        )
        assert updated.allowed_permissions == ("brain:read", "router:read", "brain:write")
        replaced = db.update_policy("delta-project", only_permissions=[" brain:read "], add_allow=["router:read"])
        assert replaced.allowed_permissions == ("brain:read",)
        assert db.update_policy("delta-project", only_tenants=["tenant-a"]).allowed_tenants == ("tenant-a",)
        cleared = db.update_policy("delta-project", only_permissions=[], only_tenants=[])
        assert (cleared.allowed_permissions, cleared.allowed_tenants) == ((), ())

    @pytest.mark.parametrize("reserved", ["admin:read", "shield:policy:write", "shield:project_key:rotate"])
    def test_narrow_policy_rejects_reserved_permission_in_ceiling(self, db: ShieldDB, reserved: str) -> None:
        """A reserved permission stays ungrantable even when the stored set already holds it."""
        db.create_project("reserved-project", permissions=[reserved])
        with pytest.raises(SecurityError, match="reserved administrative"):
            db.narrow_policy("reserved-project", PolicyCeilingField.PERMISSIONS, [reserved])

    @pytest.mark.parametrize("write", _LOCKED_WRITES.values(), ids=_LOCKED_WRITES.keys())
    def test_read_then_write_holds_the_write_lock_for_one_project(
        self, db: ShieldDB, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, write: _DbWrite
    ) -> None:
        """Another connection cannot write from the first read on, and no other project changes."""
        for project_id in ("bystander", "target"):
            db.create_project(project_id, permissions=["brain:read", "router:read"])
            db.update_policy(project_id, only_tenants=["tenant-a", "tenant-b"])
        bystander = (db.get_policy("bystander"), db.get_public_key("bystander"))
        before = db.get_policy("target")
        assert before is not None
        locked: list[bool] = []
        opened: list[sqlite3.Connection] = []
        open_connection = db.open_connection

        with closing(sqlite3.connect(tmp_path / "test_shield.db", timeout=0)) as other:

            def _probe(statement: str) -> None:
                if statement.startswith(("SELECT", "UPDATE")):
                    try:
                        _ = other.execute("BEGIN IMMEDIATE")
                    except sqlite3.OperationalError:
                        locked.append(True)
                    else:
                        locked.append(False)
                        other.rollback()

            def _open() -> sqlite3.Connection:
                connection = open_connection()
                connection.set_trace_callback(_probe)
                opened.append(connection)
                return connection

            monkeypatch.setattr(db, "open_connection", _open)
            result = write(db)
            monkeypatch.undo()

        assert len(locked) >= 2 and all(locked)
        for connection in opened:
            with pytest.raises(sqlite3.ProgrammingError, match="closed"):
                _ = connection.execute("SELECT 1")
        assert (db.get_policy("bystander"), db.get_public_key("bystander")) == bystander
        if isinstance(result, ProjectPolicy):
            assert result == db.get_policy("target")
            assert result.updated_at > before.updated_at
            changed = (result.allowed_permissions, result.allowed_tenants, result.max_ttl_seconds)
            assert changed in {
                (("brain:read",), before.allowed_tenants, 3600),
                (before.allowed_permissions, ("tenant-a",), 3600),
                (before.allowed_permissions, before.allowed_tenants, 60),
            }
        else:
            assert db.get_policy("target") == before
            rotated = db.get_public_key("target")
            assert rotated is not None and rotated[2] == "target:session-v2"

    @pytest.mark.parametrize("write", _VANISHING_WRITES.values(), ids=_VANISHING_WRITES.keys())
    def test_policy_write_rolls_back_when_it_cannot_be_read_back(self, db: ShieldDB, write: _DbWrite) -> None:
        """A policy row lost during the write fails the operation and is restored."""
        db.create_project("vanishing")
        before = db.get_policy("vanishing")
        with closing(db.open_connection()) as connection, connection:
            _ = connection.execute(
                "CREATE TRIGGER lose_policy AFTER UPDATE ON project_policies "
                "BEGIN DELETE FROM project_policies WHERE project_id = NEW.project_id; END"
            )

        with pytest.raises(ShieldPolicyError, match="not found after update"):
            _ = write(db)
        assert before is not None and db.get_policy("vanishing") == before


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


_INVALID_TOKEN = "Invalid project bootstrap or session token"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("project_id", "kid", "denial"),
    [
        ("hmac-reports", "hmac-reports:session-v1", None),
        ("my-hmac", "my-hmac:session-v1", None),
        ("hmac", "hmac:session-v1", None),
        ("hmac-reports", "hmac-reports:session-v0", "Session token key id is not active"),
        ("hmac-reports", "hmac-reports:hmacsession", "Session token key id is not active"),
        ("hmac-reports", "hmac-reports:hmac", "Project has no HMAC secret registered"),
        ("hmac-reports", "hmac-reports:hmac-001", "Project has no HMAC secret registered"),
        ("target", "target", _INVALID_TOKEN),
        ("target", "target:", _INVALID_TOKEN),
        ("target", "target:session-v1:extra", _INVALID_TOKEN),
        ("target", "other:session-v1", _INVALID_TOKEN),
    ],
)
async def test_ed25519_bearer_routes_by_key_slot(
    db: ShieldDB, sign_token: TokenSigner, project_id: str, kid: str, denial: str | None
) -> None:
    """A project name never selects the verifier, and a malformed key id selects none."""
    db.create_project(project_id)
    private_key = db.get_private_key(project_id)
    assert private_key is not None
    root = mint_project_token(permissions=[_ISSUE], project_id=project_id, allowed_tenants=[project_id])
    claims = replace(root, token_kind=TokenKind.SESSION)
    bearer = sign_token(private_key, kid, json.dumps(token_to_payload_dict(claims)).encode())

    token, error = await verify_project_bootstrap_token(db, protobuf_response, _bearer(bearer), project_id, _ISSUE)

    if denial is None:
        assert error is None
        assert token is not None and token.token_id == claims.token_id
    else:
        assert token is None
        assert request_payload(error) == {"error": "unauthenticated", "message": denial}


@pytest.mark.asyncio
async def test_project_deleted_during_a_session_is_denied(
    db: ShieldDB, sign_token: TokenSigner, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A project deleted after authentication, or before it, yields a denial and no token."""
    db.create_project("deleted", hmac_secret=_BOOTSTRAP_SECRET, permissions=[_ISSUE])
    private_key = db.get_private_key("deleted")
    assert private_key is not None
    handler = PKIHandler(db, protobuf_response)
    request = protobuf_response({"project_id": "deleted"})
    get_signing_key = db.get_signing_key

    def _delete_first(project_id: str) -> ProjectSigningKey | None:
        assert db.delete_project(project_id)
        return get_signing_key(project_id)

    monkeypatch.setattr(db, "get_signing_key", _delete_first)
    during = await handler.issue_session_token(request, _hmac_bootstrap("deleted"))
    after_hmac = await handler.issue_session_token(request, _hmac_bootstrap("deleted"))
    session = _bearer(sign_token(private_key, "deleted:session-v1", b"{}"))
    after_session = await handler.issue_session_token(request, session)

    assert [request_payload(response) for response in (during, after_hmac, after_session)] == [
        {"error": "not_found", "message": "Project 'deleted' not found"},
        {"error": "unauthenticated", "message": "Project has no HMAC secret registered"},
        {"error": "unauthenticated", "message": "Project has no public key registered"},
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("bearer", "opens_database", "derives_key"),
    [
        ("", False, False),
        ("project-admin:known:secret", False, False),
        ("shield-admin:known", False, False),
        ("shield-admin:known:", False, False),
        ("shield-admin:known:secret:extra", False, False),
        ("shield-admin:Known:secret", False, False),
        ("shield-admin:known\n:secret", False, False),
        ("shield-admin:known:two words", False, False),
        ("shield-admin:known: secret", False, False),
        ("shield-admin:unknown:secret", True, False),
        ("shield-admin:no-admin:secret", True, False),
        ("shield-admin:known:secret", True, True),
    ],
)
async def test_sync_policy_rejects_credentials_with_one_reply(
    db: ShieldDB, monkeypatch: pytest.MonkeyPatch, bearer: str, opens_database: bool, derives_key: bool
) -> None:
    """Malformed bearers cost no I/O or PBKDF2, and no reply reveals which check failed."""
    db.create_project("known")
    db.create_project("no-admin")
    assert db.delete_admin_token("no-admin")
    opened = Mock(wraps=db.open_connection)
    derived = Mock(wraps=pki_policy.verify_admin_token_hash)
    monkeypatch.setattr(db, "open_connection", opened)
    monkeypatch.setattr(pki_policy, "verify_admin_token_hash", derived)

    response = await PKIHandler(db, protobuf_response).sync_project_policy(
        protobuf_response({"project_id": "known", "action": "view_policy"}), _bearer(bearer)
    )

    assert request_payload(response) == {"error": "unauthenticated", "message": "Invalid project admin credentials"}
    assert (opened.called, derived.called) == (opens_database, derives_key)


@pytest.mark.asyncio
async def test_pki_rpcs_keep_sqlite_off_the_event_loop(db: ShieldDB, monkeypatch: pytest.MonkeyPatch) -> None:
    """Every PKI RPC opens SQLite only on worker threads and reads its own project's row."""
    db.create_project("another", hmac_secret="another-secret")
    admin_token = db.create_project("offload", hmac_secret=_BOOTSTRAP_SECRET, permissions=[_ISSUE]).admin_token
    assert admin_token is not None
    handler = PKIHandler(db, protobuf_response)
    bootstrap = _hmac_bootstrap("offload")
    opened_on: list[threading.Thread] = []
    open_connection = db.open_connection

    def _open() -> sqlite3.Connection:
        opened_on.append(threading.current_thread())
        return open_connection()

    monkeypatch.setattr(db, "open_connection", _open)
    request = protobuf_response({"project_id": "offload"})
    responses = [
        await handler.issue_session_token(request, bootstrap),
        await handler.get_project_public_key(request, bootstrap),
        await handler.rotate_project_key(request, bootstrap),
    ]
    for action in ("view_policy", "set_permissions", "set_tenants", "reset_hmac"):
        sync_request = protobuf_response({"project_id": "offload", "action": action})
        responses.append(await handler.sync_project_policy(sync_request, _bearer(admin_token)))

    assert all("error" not in request_payload(response) for response in responses)
    assert opened_on and threading.current_thread() not in opened_on


@pytest.mark.asyncio
async def test_slow_key_derivation_does_not_stall_other_rpcs(db: ShieldDB, monkeypatch: pytest.MonkeyPatch) -> None:
    """A PBKDF2 check in progress leaves the event loop free to finish another RPC."""
    admin_token = db.create_project("slow").admin_token
    assert admin_token is not None
    handler = PKIHandler(db, protobuf_response)
    derivation_started = asyncio.Event()
    loop = asyncio.get_running_loop()
    release = threading.Event()

    def _gated(_token: str, _stored: str) -> bool:
        loop.call_soon_threadsafe(derivation_started.set)
        return release.wait(5)

    monkeypatch.setattr(pki_policy, "verify_admin_token_hash", _gated)
    sync_request = protobuf_response({"project_id": "slow", "action": "view_policy"})
    slow = asyncio.create_task(handler.sync_project_policy(sync_request, _bearer(admin_token)))
    async with asyncio.timeout(30):
        _ = await derivation_started.wait()
        fast = await handler.get_project_public_key(protobuf_response({"project_id": "slow"}), _AuthContext())
    still_deriving = not slow.done()
    release.set()
    assert still_deriving
    assert request_payload(fast)["kid"] == "slow:session-v1"
    assert request_payload(await slow)["project_id"] == "slow"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("action", "operation"), [("set_tenants", "narrow_policy"), ("reset_hmac", "reset_hmac"), ("rotate", "rotate_key")]
)
async def test_queued_writes_leave_a_worker_for_reads(
    db: ShieldDB, monkeypatch: pytest.MonkeyPatch, action: str, operation: str
) -> None:
    """With two worker threads, a write that waits for another write does not block any read RPC."""
    reader_token = db.create_project("unrelated", hmac_secret=_BOOTSTRAP_SECRET, permissions=[_ISSUE]).admin_token
    admin_token = db.create_project("busy", hmac_secret=_BOOTSTRAP_SECRET).admin_token
    assert admin_token is not None and reader_token is not None
    handler = PKIHandler(db, protobuf_response)
    loop = asyncio.get_running_loop()
    loop.set_default_executor(ThreadPoolExecutor(max_workers=2))
    gate = _WriteGate(getattr(db, operation))
    monkeypatch.setattr(db, operation, gate)
    request = protobuf_response({"project_id": "busy", "action": action})
    read_request = protobuf_response({"project_id": "unrelated", "action": "view_policy"})

    async def _write() -> object:
        if action == "rotate":
            return request_payload(await handler.rotate_project_key(request, _hmac_bootstrap("busy"))).get("error")
        return request_payload(await handler.sync_project_policy(request, _bearer(admin_token))).get("error")

    async with asyncio.timeout(30):
        first = asyncio.create_task(_write())
        _ = await gate.started.get()
        second = asyncio.create_task(_write())
        await asyncio.sleep(0)
        # The first read queues behind the second write's authentication on the free
        # worker, so that write is waiting before the second read starts.
        reads = [
            await handler.get_project_public_key(read_request, _AuthContext()),
            await handler.get_project_public_key(read_request, _AuthContext()),
            await handler.sync_project_policy(read_request, _bearer(reader_token)),
            await handler.issue_session_token(read_request, _hmac_bootstrap("unrelated")),
        ]
        gate.release.set()
        assert await asyncio.gather(first, second) == [None, None]
    assert gate.released == [True, True]
    assert all("error" not in request_payload(read) for read in reads)


def _narrowing_writes(db: ShieldDB) -> tuple[PKIHandler, Callable[[str], asyncio.Task[object]]]:
    """Return a handler and a starter for SyncProjectPolicy writes that each keep one tenant."""
    admin_token = db.create_project("queued", hmac_secret=_BOOTSTRAP_SECRET, permissions=[_ISSUE]).admin_token
    assert admin_token is not None
    handler = PKIHandler(db, protobuf_response)

    async def _write(tenant: str) -> object:
        request = protobuf_response({"project_id": "queued", "action": "set_tenants", "allowed_tenants": [tenant]})
        return request_payload(await handler.sync_project_policy(request, _bearer(admin_token)))

    return handler, lambda tenant: asyncio.create_task(_write(tenant))


@pytest.mark.asyncio
@pytest.mark.parametrize("queued_before_cancel", [True, False])
@pytest.mark.parametrize("error", [None, sqlite3.OperationalError("disk I/O error")])
async def test_cancelled_write_keeps_its_slot_until_the_worker_returns(
    db: ShieldDB, monkeypatch: pytest.MonkeyPatch, queued_before_cancel: bool, error: Exception | None
) -> None:
    """A cancelled RPC frees neither the write slot nor the second worker while its write still runs."""
    handler, start_write = _narrowing_writes(db)
    loop = asyncio.get_running_loop()
    loop.set_default_executor(ThreadPoolExecutor(max_workers=2))
    unhandled: list[object] = []
    loop.set_exception_handler(lambda _loop, context: unhandled.append(context))
    gate = _WriteGate(db.narrow_policy, first_error=error)
    monkeypatch.setattr(db, "narrow_policy", gate)
    read_request = protobuf_response({"project_id": "queued"})

    async with asyncio.timeout(30):
        first = start_write("queued")
        _ = await gate.started.get()
        queued = [start_write("queued")] if queued_before_cancel else []
        await asyncio.sleep(0)
        # Queues behind the second write's authentication on the free worker.
        _ = await handler.get_project_public_key(read_request, _AuthContext())
        _ = first.cancel()
        with pytest.raises(asyncio.CancelledError):
            _ = await first
        second = queued[0] if queued else start_write("queued")
        await asyncio.sleep(0)
        for _attempt in range(2):
            _ = await handler.get_project_public_key(read_request, _AuthContext())
        issued = await handler.issue_session_token(read_request, _hmac_bootstrap("queued"))
        assert "error" not in request_payload(issued)
        assert gate.started.empty()
        gate.release.set()
        assert await second == {"status": "ok", "allowed_tenants": ["queued"]}

    assert gate.released == [True, True]
    _ = gc.collect()
    await asyncio.sleep(0)
    assert unhandled == []


@pytest.mark.asyncio
@pytest.mark.parametrize("cancelled", ["while-waiting", "just-before-its-turn", "as-its-turn-arrives"])
async def test_cancelled_waiter_passes_its_turn_to_the_next_writer(
    db: ShieldDB, monkeypatch: pytest.MonkeyPatch, cancelled: str
) -> None:
    """Remaining writers run in arrival order, whenever a waiter is cancelled."""
    handler, start_write = _narrowing_writes(db)
    asyncio.get_running_loop().set_default_executor(ThreadPoolExecutor(max_workers=2))
    gate = _WriteGate(db.narrow_policy)
    monkeypatch.setattr(db, "narrow_policy", gate)
    writers: list[asyncio.Task[object]] = []
    finish_write = sqlite_access._finish_write  # pyright: ignore[reportPrivateUsage]

    def _finish_around_cancel(
        loop_ref: ref[asyncio.AbstractEventLoop], result: asyncio.Future[object], work: asyncio.Future[object]
    ) -> None:
        if cancelled == "just-before-its-turn":
            _ = writers[1].cancel()
        finish_write(loop_ref, result, work)
        _ = writers[1].cancel()

    monkeypatch.setattr(sqlite_access, "_finish_write", _finish_around_cancel)
    async with asyncio.timeout(30):
        writers.append(start_write("first"))
        _ = await gate.started.get()
        for tenant in ("second", "third", "fourth"):
            writers.append(start_write(tenant))
            await asyncio.sleep(0)
            # Queues behind the writer's authentication on the free worker.
            _ = await handler.get_project_public_key(protobuf_response({"project_id": "queued"}), _AuthContext())
        if cancelled == "while-waiting":
            _ = writers[1].cancel()
        gate.release.set()
        results = await asyncio.gather(*writers, return_exceptions=True)

    assert isinstance(results[1], asyncio.CancelledError)
    assert [call[2] for call in gate.calls] == [["first"], ["third"], ["fourth"]]


@pytest.mark.parametrize("cancel_in_flight", [True, False])
def test_closed_event_loop_is_collected_after_contending_writes(
    db: ShieldDB, monkeypatch: pytest.MonkeyPatch, cancel_in_flight: bool
) -> None:
    """The write queue keeps no reference to a loop that has closed."""

    async def _contend() -> ref[asyncio.AbstractEventLoop]:
        handler, start_write = _narrowing_writes(db)
        loop = asyncio.get_running_loop()
        loop.set_default_executor(ThreadPoolExecutor(max_workers=2))
        async with asyncio.timeout(30):
            gate = _WriteGate(db.narrow_policy)
            patch.setattr(db, "narrow_policy", gate)
            first = start_write("queued")
            _ = await gate.started.get()
            second = start_write("queued")
            await asyncio.sleep(0)
            _ = await handler.get_project_public_key(protobuf_response({"project_id": "queued"}), _AuthContext())
            if cancel_in_flight:
                _ = first.cancel()
            gate.release.set()
            if not cancel_in_flight:
                _ = await asyncio.gather(first, second)
        return ref(loop)

    with monkeypatch.context() as patch:
        loop_ref = asyncio.run(_contend())
    _ = gc.collect()
    assert loop_ref() is None


def test_event_loop_closed_during_a_write_is_collected() -> None:
    """A loop closed with one write running and one waiting is not kept alive by the queue."""
    release = threading.Event()
    executor = ThreadPoolExecutor(max_workers=1)

    def _close_while_writing() -> ref[asyncio.AbstractEventLoop]:
        loop = asyncio.new_event_loop()
        loop.set_exception_handler(lambda _loop, _context: None)
        loop.set_default_executor(executor)

        async def _start_writes() -> None:
            tasks = [asyncio.create_task(run_exclusive(release.wait, 10)) for _ in range(2)]
            await asyncio.sleep(0)
            assert not any(task.done() for task in tasks)

        loop.run_until_complete(_start_writes())
        loop.close()
        return ref(loop)

    loop_ref = _close_while_writing()
    release.set()
    executor.shutdown(wait=True)
    _ = gc.collect()
    assert loop_ref() is None


_caller_name: ContextVar[str] = ContextVar("caller_name")


async def _assert_write_slot_is_free() -> None:
    asyncio.get_running_loop().set_default_executor(ThreadPoolExecutor(max_workers=1))
    _ = _caller_name.set("next writer")
    async with asyncio.timeout(30):
        assert await run_exclusive(_caller_name.get) == "next writer"


@pytest.mark.asyncio
async def test_write_refused_by_the_executor_frees_its_slot() -> None:
    """An executor that accepts no work fails the write without blocking later ones."""
    executor = ThreadPoolExecutor(max_workers=1)
    asyncio.get_running_loop().set_default_executor(executor)
    executor.shutdown()

    with pytest.raises(RuntimeError, match="shutdown"):
        _ = await run_exclusive(str, "refused")

    await _assert_write_slot_is_free()


@pytest.mark.asyncio
async def test_write_dropped_by_the_executor_cancels_its_caller() -> None:
    """Work discarded before it starts reaches the caller as a cancellation and frees the slot."""
    executor = ThreadPoolExecutor(max_workers=1)
    asyncio.get_running_loop().set_default_executor(executor)
    release = threading.Event()
    _ = executor.submit(release.wait, 10)
    dropped = asyncio.create_task(run_exclusive(str, "dropped"))
    await asyncio.sleep(0)

    executor.shutdown(wait=False, cancel_futures=True)
    _ = await asyncio.wait({dropped}, timeout=30)
    release.set()
    assert dropped.done() and dropped.cancelled()

    await _assert_write_slot_is_free()


@pytest.mark.asyncio
async def test_abandoned_waiter_leaves_the_running_write_its_slot() -> None:
    """A waiter closed without its turn starts nothing and leaves no queue entry behind."""
    loop = asyncio.get_running_loop()
    loop.set_default_executor(ThreadPoolExecutor(max_workers=2))
    release = threading.Event()
    order: list[str] = []
    running = asyncio.create_task(run_exclusive(release.wait, 10))
    await asyncio.sleep(0)
    abandoned = run_exclusive(order.append, "abandoned")
    _ = abandoned.send(None)
    following = asyncio.create_task(run_exclusive(order.append, "following"))
    await asyncio.sleep(0)
    abandoned.close()
    assert len(sqlite_access._write_queues[loop]._waiters) == 1  # pyright: ignore[reportPrivateUsage]
    # A writer that got its turn now would reach the free worker before the second read.
    _ = await run_blocking(str)
    await run_blocking(order.append, "read")
    release.set()

    async with asyncio.timeout(30):
        assert await running
        await following
    assert order == ["read", "following"]
    await _assert_write_slot_is_free()


@pytest.mark.asyncio
async def test_sync_policy_never_restores_a_tenant_the_operator_removes(
    db: ShieldDB, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An operator write on another connection survives a SyncProjectPolicy that overlaps it."""
    path = tmp_path / "test_shield.db"
    admin_token = db.create_project("contended").admin_token
    assert admin_token is not None
    db.update_policy("contended", only_tenants=["tenant-a", "tenant-b"])
    operator = ShieldDB(str(path), dev_mode=True)
    open_connection = db.open_connection

    def _open_impatient() -> sqlite3.Connection:
        connection = sqlite3.connect(path, timeout=0)
        connection.row_factory = sqlite3.Row
        return connection

    monkeypatch.setattr(operator, "open_connection", _open_impatient)
    operator_wrote: list[bool] = []
    reads_ceiling: list[bool] = []

    def _interleave(statement: str) -> None:
        if reads_ceiling and not operator_wrote:
            try:
                _ = operator.update_policy("contended", only_tenants=["tenant-a"])
            except sqlite3.OperationalError:
                operator_wrote.append(False)
            else:
                operator_wrote.append(True)
        elif "FROM project_policies" in statement:
            reads_ceiling.append(True)

    def _open() -> sqlite3.Connection:
        connection = open_connection()
        connection.set_trace_callback(_interleave)
        return connection

    monkeypatch.setattr(db, "open_connection", _open)
    request = protobuf_response(
        {"project_id": "contended", "action": "set_tenants", "allowed_tenants": ["tenant-a", "tenant-b"]}
    )
    handler = PKIHandler(db, protobuf_response)
    overlapping = request_payload(await handler.sync_project_policy(request, _bearer(admin_token)))

    assert overlapping["status"] == "ok"
    assert operator_wrote == [False]
    _ = operator.update_policy("contended", only_tenants=["tenant-a"])
    late = request_payload(await handler.sync_project_policy(request, _bearer(admin_token)))
    assert late["error"] == "forbidden"
    policy = operator.get_policy("contended")
    assert policy is not None and policy.allowed_tenants == ("tenant-a",)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("project_id", "action", "field", "requested", "reply"),
    [
        ("own", "set_permissions", "permissions", [" brain:read "], {"allowed_permissions": ["brain:read"]}),
        ("own", "set_tenants", "allowed_tenants", [" tenant-a ", " "], {"allowed_tenants": ["tenant-a"]}),
        ("other", "set_permissions", "permissions", [], None),
        ("other", "set_tenants", "allowed_tenants", [], None),
    ],
)
async def test_sync_policy_writes_only_the_project_that_owns_the_token(
    db: ShieldDB, project_id: str, action: str, field: str, requested: list[str], reply: dict[str, object] | None
) -> None:
    """The reply carries the stored set, and a token for one project cannot change another."""
    admin_token = db.create_project("own", permissions=["brain:read", "router:read"]).admin_token
    assert admin_token is not None
    db.create_project("other", permissions=["brain:read"])
    for name in ("own", "other"):
        db.update_policy(name, only_tenants=["tenant-a", "tenant-b"])
    other = db.get_policy("other")
    request = protobuf_response({"project_id": project_id, "action": action, field: requested})

    response = request_payload(
        await PKIHandler(db, protobuf_response).sync_project_policy(request, _bearer(admin_token))
    )

    if reply is None:
        assert response == {"error": "forbidden", "message": "Token scoped to different project"}
    else:
        assert response == {"status": "ok", **reply}
    assert db.get_policy("other") == other


@pytest.mark.asyncio
@pytest.mark.parametrize("reserved", ["admin:read", "shield:policy:write", "shield:project_key:rotate"])
async def test_sync_policy_denies_reserved_permission_already_stored(db: ShieldDB, reserved: str) -> None:
    """A reserved permission in the stored ceiling yields the forbidden reply, not an exception."""
    admin_token = db.create_project("reserved", permissions=[reserved]).admin_token
    assert admin_token is not None
    request = protobuf_response({"project_id": "reserved", "action": "set_permissions", "permissions": [reserved]})
    response = await PKIHandler(db, protobuf_response).sync_project_policy(request, _bearer(admin_token))
    assert request_payload(response) == {
        "error": "forbidden",
        "message": "Project admin token cannot grant reserved administrative permissions",
    }


@pytest.mark.asyncio
async def test_issued_token_matches_its_key_id_when_the_operator_rotates(
    db: ShieldDB, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A rotation before every key read still yields a signature that verifies under the returned key id."""
    db.create_project("another")
    db.create_project("rotating", hmac_secret=_BOOTSTRAP_SECRET, permissions=[_ISSUE])
    operator = ShieldDB(str(tmp_path / "test_shield.db"), dev_mode=True)
    public_keys: dict[str, str] = {}
    open_connection = db.open_connection

    def _rotate_first(statement: str) -> None:
        if "FROM project_keys" in statement:
            record = operator.rotate_key("rotating")
            public_keys[record.kid] = record.public_key_b64

    def _open() -> sqlite3.Connection:
        connection = open_connection()
        connection.set_trace_callback(_rotate_first)
        return connection

    monkeypatch.setattr(db, "open_connection", _open)
    issued = request_payload(
        await PKIHandler(db, protobuf_response).issue_session_token(
            protobuf_response({"project_id": "rotating"}), _hmac_bootstrap("rotating")
        )
    )

    kid, token = str(issued["kid"]), str(issued["session_token"])
    assert len(public_keys) >= 2
    assert token.startswith(f"{kid}.")
    assert Ed25519Backend(public_key_b64=public_keys[kid], kid=kid).verify(token) is not None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("rpc", "operation"),
    [
        ("public_key", "get_public_key"),
        ("view_policy", "get_policy"),
        ("set_tenants", "narrow_policy"),
        ("set_permissions", "narrow_policy"),
        ("reset_hmac", "reset_hmac"),
        ("issue", "get_signing_key"),
        ("issue", "get_policy"),
        ("rotate", "rotate_key"),
    ],
)
async def test_sqlite_failure_propagates_and_closes_connections(
    db: ShieldDB, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, rpc: str, operation: str
) -> None:
    """A locked database fails the RPC and leaves no connection open."""
    path = tmp_path / "test_shield.db"
    admin_token = db.create_project("failing", hmac_secret=_BOOTSTRAP_SECRET, permissions=[_ISSUE]).admin_token
    assert admin_token is not None
    opened: list[sqlite3.Connection] = []

    def _open() -> sqlite3.Connection:
        connection = sqlite3.connect(path, timeout=0, check_same_thread=False)
        connection.row_factory = sqlite3.Row
        opened.append(connection)
        return connection

    monkeypatch.setattr(db, "open_connection", _open)
    handler = PKIHandler(db, protobuf_response)
    request = protobuf_response({"project_id": "failing", "action": rpc})
    with closing(sqlite3.connect(path, check_same_thread=False)) as blocker:
        run: Callable[..., object] = getattr(db, operation)

        def _run_locked(*args: object, **kwargs: object) -> object:
            _ = blocker.execute("BEGIN EXCLUSIVE")
            try:
                return run(*args, **kwargs)
            finally:
                blocker.rollback()

        monkeypatch.setattr(db, operation, _run_locked)
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            match rpc:
                case "public_key":
                    _ = await handler.get_project_public_key(request, _AuthContext())
                case "issue":
                    _ = await handler.issue_session_token(request, _hmac_bootstrap("failing"))
                case "rotate":
                    _ = await handler.rotate_project_key(request, _hmac_bootstrap("failing"))
                case _:
                    _ = await handler.sync_project_policy(request, _bearer(admin_token))

    assert opened
    for connection in opened:
        with pytest.raises(sqlite3.ProgrammingError, match="closed"):
            _ = connection.execute("SELECT 1")
