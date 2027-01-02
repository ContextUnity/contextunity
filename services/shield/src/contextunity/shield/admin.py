"""contextunity.shield.admin — Administrative DB operations.

Re-encrypts the Shield SQLite database when a key changes: a new SHIELD_MASTER_KEY,
a new version of one purpose key, or the one-time move from the undifferentiated
master key to purpose keys. Each operation rewrites project private keys, project
HMAC secrets, encrypted policy text, and SQLite secret values in one transaction.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Generator, Mapping
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import TypeGuard

from contextunity.core.exceptions import ContextUnityError
from contextunity.core.types import is_object_list
from contextunity.shield.config import ShieldConfig, load_shield_config
from contextunity.shield.key_derivation import KeyPurpose, derive_purpose_fernet
from cryptography.fernet import Fernet, InvalidToken


class MasterKeyRotationError(ContextUnityError):
    """Safe failure raised when a key rotation or migration cannot proceed."""

    code = "SHIELD_MASTER_KEY_ROTATION_FAILED"
    message = "Master key rotation failed."


@dataclass(frozen=True)
class _EncryptedColumn:
    """One database column that holds Fernet ciphertext of a purpose."""

    purpose: KeyPurpose
    table: str
    name: str
    selected: str
    stored_as: type[bytes] | type[str] = str


_ENCRYPTED_COLUMNS = (
    _EncryptedColumn(KeyPurpose.SESSION_MATERIAL, "project_keys", "private_key_encrypted", "TRUE", bytes),
    _EncryptedColumn(
        KeyPurpose.SESSION_MATERIAL, "project_keys", "hmac_secret_encrypted", "hmac_secret_encrypted IS NOT NULL"
    ),
    # Policies are plaintext JSON now; older rows can still hold Fernet text.
    _EncryptedColumn(
        KeyPurpose.SESSION_MATERIAL,
        "project_policies",
        "allowed_permissions",
        "substr(allowed_permissions, 1, 6) = 'gAAAAA'",
    ),
    _EncryptedColumn(KeyPurpose.SECRET_STORE, "secrets", "value_encrypted", "encryption_backend = 'fernet'"),
)


@contextmanager
def _safe_failure() -> Generator[None]:
    """Turn expected failures into an error that carries no key or secret material."""
    try:
        yield
    except (ContextUnityError, InvalidToken, sqlite3.Error, EOFError, OSError, ValueError) as exc:
        raise MasterKeyRotationError from exc


def _load_config() -> ShieldConfig:
    try:
        return load_shield_config()
    except Exception as exc:
        raise MasterKeyRotationError from exc


def _database_ciphers(master_key: str, config: ShieldConfig) -> dict[KeyPurpose, Fernet]:
    """Derive the configured cipher of every purpose stored in the Shield database."""
    return {
        purpose: derive_purpose_fernet(master_key, purpose, key_version=config.key_version(purpose))
        for purpose in {column.purpose for column in _ENCRYPTED_COLUMNS}
    }


def _reencrypt_column(conn: sqlite3.Connection, column: _EncryptedColumn, old: Fernet, new: Fernet) -> int:
    """Move the column's rows from ``old`` to ``new`` and return how many moved.

    Rows that already authenticate under ``new`` stay as they are: a Shield that runs
    with the new key before this operation writes such rows. Any other row fails.
    """
    moved = 0
    rows = conn.execute(f"SELECT rowid, {column.name} FROM {column.table} WHERE {column.selected}").fetchall()
    for row_id, stored in rows:
        if not isinstance(stored, column.stored_as):
            raise ValueError("unexpected storage type of an encrypted column")
        try:
            plaintext = old.decrypt(stored)
        except InvalidToken:
            _ = new.decrypt(stored)
            continue
        token = new.encrypt(plaintext)
        update = conn.execute(
            f"UPDATE {column.table} SET {column.name} = ? WHERE rowid = ?",
            (token if column.stored_as is bytes else token.decode(), row_id),
        )
        if update.rowcount != 1:
            raise ValueError("encrypted column update did not affect exactly one row")
        moved += 1
    return moved


def _reencrypt_db(config: ShieldConfig, old: Mapping[KeyPurpose, Fernet], new: Mapping[KeyPurpose, Fernet]) -> None:
    """Re-encrypt every row of the purposes in ``new`` in one immediate transaction.

    At least one row must authenticate under its old key. Any failure rolls back
    every row, and the write lock keeps concurrent writers out of the rewrite.
    """
    db_path = Path(config.shield_db_path or "/opt/contextunity.shield/data/shield.db")
    if not db_path.is_file():
        raise ValueError("Shield database does not exist")
    moved = dict.fromkeys(new, 0)
    with closing(sqlite3.connect(db_path)) as conn, conn:
        _ = conn.execute("BEGIN IMMEDIATE")
        tables = {name for (name,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        for column in _ENCRYPTED_COLUMNS:
            if column.purpose in new and column.table in tables:
                moved[column.purpose] += _reencrypt_column(conn, column, old[column.purpose], new[column.purpose])
        if not any(moved.values()):
            raise ValueError("no encrypted data available to authenticate the old key")
    counts = ", ".join(f"{count} {purpose}" for purpose, count in sorted(moved.items()))
    print(f"✅ Successfully re-encrypted stored values: {counts}.")


@_safe_failure()
def rotate_master_key_db() -> None:
    """Re-encrypt the Shield DB with a new SHIELD_MASTER_KEY.

    Purpose key versions stay as configured. Trace artifacts live outside this
    database and stay bound to the old master key.

    Raises:
        MasterKeyRotationError: If a key is invalid, both keys are equal, no row
            authenticates the old key, or a row cannot be rewritten.
    """
    import getpass

    from contextunity.core.config import get_env

    config = _load_config()
    current_env_key = get_env("SHIELD_MASTER_KEY", config.shield_master_key) or ""  # nosec
    prompt_text = (
        "Enter current OLD SHIELD_MASTER_KEY (press Enter to use from .env): "
        if current_env_key
        else "Enter current OLD SHIELD_MASTER_KEY: "
    )
    old_key = get_env("OLD_KEY") or getpass.getpass(prompt_text) or current_env_key  # nosec
    new_key = get_env("NEW_KEY") or getpass.getpass("Enter NEW SHIELD_MASTER_KEY: ")  # nosec
    if old_key == new_key:
        raise ValueError("old and new master keys are equal")

    _reencrypt_db(config, _database_ciphers(old_key, config), _database_ciphers(new_key, config))
    print("=====================================================")
    print("🔑 Set SHIELD_MASTER_KEY (Ansible: shield_master_key) to the NEW key before you start Shield again.")


@_safe_failure()
def rotate_purpose_key_db(purpose: KeyPurpose, *, to_version: int) -> None:
    """Re-encrypt one purpose from its configured key version to ``to_version``.

    Raises:
        MasterKeyRotationError: If ``to_version`` is not newer than the configured
            version, the purpose has no rows in this database, or a row fails.
    """
    config = _load_config()
    if to_version <= config.key_version(purpose):
        raise ValueError("new key version must be greater than the configured one")
    _reencrypt_db(
        config,
        _database_ciphers(config.shield_master_key, config),
        {purpose: derive_purpose_fernet(config.shield_master_key, purpose, key_version=to_version)},
    )
    print(f"🔑 Set SHIELD_{purpose.name}_KEY_VERSION={to_version} before you start Shield again.")


@_safe_failure()
def migrate_legacy_master_key_db() -> None:
    """Move rows encrypted directly with SHIELD_MASTER_KEY to the purpose keys.

    This is the only code that reads such rows; stores reject them.

    Raises:
        MasterKeyRotationError: If no row is encrypted with the master key itself
            (also after a completed migration) or a row matches neither key.
    """
    config = _load_config()
    new = _database_ciphers(config.shield_master_key, config)
    _reencrypt_db(config, dict.fromkeys(new, Fernet(config.shield_master_key)), new)


def _is_str_list(value: object) -> TypeGuard[list[str]]:
    return is_object_list(value) and all(isinstance(entry, str) for entry in value)


def _is_number(value: object) -> TypeGuard[float]:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _confirms_entries(stored: object, requested: object) -> bool:
    """Return whether the ``stored`` policy entries are the ones the request asked for."""
    wanted = {entry.strip() for entry in requested} if _is_str_list(requested) else set[str]()
    return _is_str_list(stored) and set(stored) == wanted - {""}


def _confirms_action(sent: Mapping[str, object], reply: Mapping[str, object]) -> bool:
    """Return whether the reply states the result of the ``sent`` action for its own arguments."""
    if "error" in reply:
        return False
    if sent["action"] == "view_policy":
        return (
            reply.get("project_id") == sent["project_id"]
            and _is_number(reply.get("max_ttl_seconds"))
            and _is_str_list(reply.get("allowed_permissions"))
            and _is_str_list(reply.get("allowed_tenants"))
        )
    if reply.get("status") != "ok":
        return False
    match sent["action"]:
        case "set_permissions":
            return _confirms_entries(reply.get("allowed_permissions"), sent.get("permissions"))
        case "set_tenants":
            return _confirms_entries(reply.get("allowed_tenants"), sent.get("allowed_tenants"))
        case "reset_hmac":
            secret = reply.get("new_hmac_secret")
            return isinstance(secret, str) and secret != "" and sent.get("hmac_secret", secret) == secret
        case "revoke_token":
            return reply.get("revoked") == sent.get("revocation_id")
        case "revoke_all":
            epoch = reply.get("epoch")
            return _is_number(epoch) and epoch > 0
        case _:
            return False


class AdminClient:
    """Client for remote administration of Shield policy using gRPC."""

    admin_token: str
    grpc_url: str

    def __init__(self, admin_token: str) -> None:
        """Resolve the Shield endpoint for authenticated admin RPCs.

        Args:
            admin_token: Bearer token sent with policy management requests.
        """
        self.admin_token = admin_token
        from contextunity.shield.config import load_shield_config

        config = load_shield_config()
        self.grpc_url = config.shield_url or "localhost:50054"

    def manage_policy(
        self,
        project_id: str,
        action: str,
        permissions: list[str] | None = None,
        *,
        allowed_tenants: list[str] | None = None,
        revocation_id: str | None = None,
        ttl_seconds: int | None = None,
        hmac_secret: str | None = None,
    ) -> dict[str, object]:
        """Send a policy or revocation action through ``SyncProjectPolicy``.

        ``revocation_id``/``ttl_seconds`` are only used by the ``revoke_token``
        action; ``revoke_all`` needs no extra fields; ``hmac_secret`` is only
        used by ``reset_hmac`` to request a specific secret. Otherwise,
        ``reset_hmac`` generates a random secret.

        Args:
            project_id: Project whose policy or credentials are managed.
            action: Shield policy action name.
            permissions: Optional replacement or incremental permission list.
            allowed_tenants: Optional tenant scope for policy updates.
            revocation_id: Token revocation identifier for ``revoke_token``.
            ttl_seconds: Revocation lifetime for ``revoke_token``.
            hmac_secret: Optional replacement secret for ``reset_hmac``.

        Returns:
            Parsed response payload from Shield.

        Raises:
            ContextUnityError: If the RPC fails, or the reply does not confirm
                the action. The server state is then unknown to the caller.
        """
        import grpc
        from contextunity.core import contextunit_pb2, shield_pb2_grpc
        from contextunity.core.grpc_utils import create_channel_sync
        from contextunity.core.types import is_json_dict
        from google.protobuf.json_format import MessageToDict, ParseDict
        from google.protobuf.struct_pb2 import Struct

        payload: dict[str, object] = {"project_id": project_id, "action": action}
        if permissions is not None:
            payload["permissions"] = list(permissions)
        if allowed_tenants is not None:
            payload["allowed_tenants"] = list(allowed_tenants)
        if revocation_id is not None:
            payload["revocation_id"] = revocation_id
        if hmac_secret is not None:
            payload["hmac_secret"] = hmac_secret
        if ttl_seconds is not None:
            payload["ttl_seconds"] = ttl_seconds

        payload_struct = Struct()
        _ = ParseDict(payload, payload_struct)

        request = contextunit_pb2.ContextUnit(
            trace_id=f"cli-admin-{project_id}",
            payload=payload_struct,
        )

        channel = create_channel_sync(self.grpc_url)
        try:
            stub = shield_pb2_grpc.ShieldServiceStub(channel)
            metadata = (("authorization", f"Bearer {self.admin_token}"),)

            from contextunity.core.exceptions import ContextUnityError

            try:
                response = stub.SyncProjectPolicy(request, metadata=metadata)
            except grpc.RpcError as e:
                details = e.details() if isinstance(e, grpc.Call) else str(e)
                raise ContextUnityError(
                    message=f"gRPC Error: {details}",
                    code="SHIELD_ADMIN_RPC_ERROR",
                ) from e

            resp_raw = MessageToDict(response.payload)
            if not is_json_dict(resp_raw) or not _confirms_action(payload, resp_raw):
                raise ContextUnityError(
                    message=f"Shield did not confirm '{action}' for project '{project_id}'",
                    code="SHIELD_ADMIN_SYNC_FAILED",
                )
            return dict(resp_raw)
        finally:
            channel.close()
