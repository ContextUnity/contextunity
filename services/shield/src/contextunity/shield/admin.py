"""contextunity.shield.admin — Administrative DB operations.

Contains rotate_master_key_db for re-encrypting the Shield SQLite database
when rotating SHIELD_MASTER_KEY. Only touches private keys and HMAC secrets
(permissions are stored in plaintext and don't need re-encryption).
"""

from __future__ import annotations

import sqlite3


def rotate_master_key_db() -> None:
    """Re-encrypt the Shield DB with a new SHIELD_MASTER_KEY.

    Only re-encrypts private_key_encrypted and hmac_secret_encrypted.
    allowed_permissions are stored as plaintext JSON and are NOT affected.
    """
    import getpass

    from contextunity.core.config import get_env
    from contextunity.shield.config import load_shield_config
    from contextunity.shield.db import ShieldDB

    config = load_shield_config()
    db_path = config.shield_db_path or "/opt/contextunity.shield/data/shield.db"

    current_env_key = get_env("SHIELD_MASTER_KEY", config.shield_master_key)  # nosec
    prompt_text = (
        "Enter current OLD SHIELD_MASTER_KEY (press Enter to use from .env): "
        if current_env_key
        else "Enter current OLD SHIELD_MASTER_KEY: "
    )

    old_key = get_env("OLD_KEY") or getpass.getpass(prompt_text) or current_env_key  # nosec
    if not old_key:
        print("❌ Error: No OLD key provided and SHIELD_MASTER_KEY not found in environment.")
        return

    new_key = get_env("NEW_KEY") or getpass.getpass("Enter NEW SHIELD_MASTER_KEY: ")  # nosec
    if not new_key:
        print("❌ Error: New key cannot be empty.")
        return

    print(f"🔄 Rotating SHIELD_MASTER_KEY for DB: {db_path}")

    old_db = ShieldDB(db_path, master_key=old_key)
    projects = old_db.list_projects()

    if not projects:
        print("✅ No projects to re-encrypt. You can just start using the new key.")
        return

    plaintext_data: dict[str, tuple[bytes, str | None]] = {}
    for project in projects:
        blobs = old_db.fetch_project_key_blobs(project.project_id)
        if blobs is None:
            continue
        enc_priv, enc_hmac = blobs
        dec_priv = old_db.decrypt_private_blob(enc_priv)
        dec_hmac = old_db.decrypt_hmac_secret_text(enc_hmac)
        plaintext_data[project.project_id] = (dec_priv, dec_hmac)

    from cryptography.fernet import Fernet

    new_fernet = Fernet(new_key.encode())

    conn = sqlite3.connect(db_path)
    count = 0
    for pid, (dec_priv, dec_hmac) in plaintext_data.items():
        new_enc_priv = new_fernet.encrypt(dec_priv)
        new_enc_hmac = new_fernet.encrypt(dec_hmac.encode()).decode() if dec_hmac else None

        _ = conn.execute(
            "UPDATE project_keys SET private_key_encrypted = ?, hmac_secret_encrypted = ? WHERE project_id = ?",
            (new_enc_priv, new_enc_hmac, pid),
        )
        count += 1

    conn.commit()
    conn.close()

    print(f"✅ Successfully re-encrypted {count} project key records.")
    print("   (Policies are plaintext — no re-encryption needed.)")
    print("=====================================================")
    print("🔑 Update your infrastructure/ansible (vault_shield_master_key) with the NEW key!")


class AdminClient:
    """Client for remote administration of Shield policy using gRPC."""

    admin_token: str
    grpc_url: str

    def __init__(self, admin_token: str) -> None:
        """Initialize a new instance of AdminClient.

        Args:
            admin_token (str): The admin token parameter.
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
        """Manage policy via SyncProjectPolicy RPC.

        ``revocation_id``/``ttl_seconds`` are only used by the ``revoke_token``
        action; ``revoke_all`` needs no extra fields; ``hmac_secret`` is only
        used by ``reset_hmac`` to request a specific secret instead of a
        randomly generated one (see the Token Revocation Model plan and
        ``PKIHandler.sync_project_policy``).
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
