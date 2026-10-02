"""contextunity.shield.admin — Administrative DB operations.

Contains rotate_master_key_db for re-encrypting the Shield SQLite database
when rotating SHIELD_MASTER_KEY. It re-encrypts project private keys, project
HMAC secrets, and Fernet-backed SQLite secret values in one transaction.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from contextunity.core.exceptions import ContextUnityError


class MasterKeyRotationError(ContextUnityError):
    """Safe failure raised when master-key rotation cannot proceed."""

    code = "SHIELD_MASTER_KEY_ROTATION_FAILED"
    message = "Master key rotation failed."


def rotate_master_key_db() -> None:
    """Re-encrypt the Shield DB with a new SHIELD_MASTER_KEY.

    All encrypted values are read and rewritten in one immediate transaction so
    concurrent writers cannot leave project or secret rows under mixed keys. At
    least one encrypted row must authenticate the old key before rotation.
    """
    import base64
    import binascii
    import getpass

    from contextunity.core.config import get_env
    from contextunity.shield.config import load_shield_config
    from cryptography.fernet import Fernet, InvalidToken

    try:
        config = load_shield_config()
    except Exception as exc:
        raise MasterKeyRotationError from exc
    db_path = config.shield_db_path or "/opt/contextunity.shield/data/shield.db"

    current_env_key = get_env("SHIELD_MASTER_KEY", config.shield_master_key)  # nosec
    prompt_text = (
        "Enter current OLD SHIELD_MASTER_KEY (press Enter to use from .env): "
        if current_env_key
        else "Enter current OLD SHIELD_MASTER_KEY: "
    )

    try:
        old_key = get_env("OLD_KEY") or getpass.getpass(prompt_text) or current_env_key  # nosec
        new_key = get_env("NEW_KEY") or getpass.getpass("Enter NEW SHIELD_MASTER_KEY: ")  # nosec
    except (EOFError, OSError) as exc:
        raise MasterKeyRotationError from exc

    if not old_key:
        raise MasterKeyRotationError
    if not new_key:
        raise MasterKeyRotationError
    try:
        encoded_old_key = old_key.encode("ascii")
        encoded_new_key = new_key.encode("ascii")
        decoded_old_key = base64.b64decode(encoded_old_key, altchars=b"-_", validate=True)
        decoded_new_key = base64.b64decode(encoded_new_key, altchars=b"-_", validate=True)
        canonical_old_key = base64.urlsafe_b64encode(decoded_old_key)
        canonical_new_key = base64.urlsafe_b64encode(decoded_new_key)
        if (
            len(decoded_old_key) != 32
            or len(decoded_new_key) != 32
            or canonical_old_key != encoded_old_key
            or canonical_new_key != encoded_new_key
        ):
            raise ValueError("noncanonical master key")
        old_fernet = Fernet(canonical_old_key)
        new_fernet = Fernet(canonical_new_key)
    except (binascii.Error, TypeError, UnicodeEncodeError, ValueError) as exc:
        raise MasterKeyRotationError from exc

    if canonical_old_key == canonical_new_key:
        raise MasterKeyRotationError

    if not Path(db_path).is_file():
        raise MasterKeyRotationError

    conn: sqlite3.Connection | None = None
    project_count = 0
    secret_count = 0
    try:
        conn = sqlite3.connect(db_path)
        _ = conn.execute("BEGIN IMMEDIATE")

        table_names: set[str] = set()
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name IN ('project_keys', 'secrets')"
        ):
            table_name = row[0]
            if not isinstance(table_name, str):
                raise ValueError("invalid Shield table name")
            table_names.add(table_name)

        project_rows = []
        if "project_keys" in table_names:
            project_rows = conn.execute(
                "SELECT project_id, private_key_encrypted, hmac_secret_encrypted FROM project_keys"
            ).fetchall()

        secret_rows = []
        if "secrets" in table_names:
            secret_rows = conn.execute(
                "SELECT id, value_encrypted FROM secrets WHERE encryption_backend = 'fernet'"
            ).fetchall()

        if not project_rows and not secret_rows:
            raise ValueError("no encrypted data available to authenticate old key")

        for project_id, encrypted_private, encrypted_hmac in project_rows:
            if not isinstance(project_id, str) or not isinstance(encrypted_private, bytes):
                raise ValueError("invalid encrypted project material")
            if encrypted_hmac is not None and not isinstance(encrypted_hmac, str):
                raise ValueError("invalid encrypted project HMAC")

            private_key = old_fernet.decrypt(encrypted_private)
            new_private = new_fernet.encrypt(private_key)
            new_hmac: str | None = None
            if encrypted_hmac is not None:
                hmac_secret = old_fernet.decrypt(encrypted_hmac.encode()).decode()
                new_hmac = new_fernet.encrypt(hmac_secret.encode()).decode()

            update_result = conn.execute(
                "UPDATE project_keys SET private_key_encrypted = ?, hmac_secret_encrypted = ? WHERE project_id = ?",
                (new_private, new_hmac, project_id),
            )
            if update_result.rowcount != 1:
                raise ValueError("project key update did not affect exactly one row")
            project_count += 1

        for secret_id, encrypted_value in secret_rows:
            if not isinstance(secret_id, int) or not isinstance(encrypted_value, str):
                raise ValueError("invalid encrypted secret value")

            secret_value = old_fernet.decrypt(encrypted_value.encode()).decode()
            new_value = new_fernet.encrypt(secret_value.encode()).decode()
            update_result = conn.execute("UPDATE secrets SET value_encrypted = ? WHERE id = ?", (new_value, secret_id))
            if update_result.rowcount != 1:
                raise ValueError("secret update did not affect exactly one row")
            secret_count += 1

        conn.commit()
    except (sqlite3.Error, InvalidToken, UnicodeDecodeError, ValueError, TypeError) as exc:
        if conn is not None:
            try:
                conn.rollback()
            except sqlite3.Error:
                pass
        raise MasterKeyRotationError from exc
    finally:
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass

    print(f"✅ Successfully re-encrypted {project_count} project key records and {secret_count} secret records.")
    print("=====================================================")
    print("🔑 Update your infrastructure/ansible (vault_shield_master_key) with the NEW key!")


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
            ContextUnityError: If the RPC fails or Shield returns an invalid
                or error response payload.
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
            if not is_json_dict(resp_raw):
                raise ContextUnityError(
                    message="Invalid response payload from Shield",
                    code="SHIELD_ADMIN_SYNC_FAILED",
                )
            resp_dict: dict[str, object] = dict(resp_raw)
            if "error" in resp_dict:
                raise ContextUnityError(
                    message=f"{resp_dict.get('error')}: {resp_dict.get('message', '')}",
                    code="SHIELD_ADMIN_SYNC_FAILED",
                )
            return resp_dict
        finally:
            channel.close()
