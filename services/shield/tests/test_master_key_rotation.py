"""Tests for Shield master-key rotation, purpose-key rotation, and legacy-key migration."""

from __future__ import annotations

import asyncio
import base64
import getpass
import sqlite3
from collections.abc import Sequence
from contextlib import closing
from pathlib import Path
from typing import TextIO
from unittest.mock import call, patch

import pytest
from contextunity.core.exceptions import ShieldDecryptionError
from contextunity.shield.admin import rotate_master_key_db
from contextunity.shield.cli import app
from contextunity.shield.db import ShieldDB
from contextunity.shield.key_derivation import KeyPurpose, derive_purpose_fernet
from contextunity.shield.secrets.sqlite_store import SqliteSecretStore
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat
from typer.testing import CliRunner

runner = CliRunner()


def _empty_getpass(_prompt: str = "", _stream: TextIO | None = None) -> str:
    """Return an empty interactive key entry without touching the terminal."""
    return ""


def _stored_key_blobs(db_path: Path, project_id: str) -> tuple[bytes, str | None]:
    """Read the persisted encrypted key material without decrypting it."""
    with sqlite3.connect(db_path) as conn:
        row = conn.execute(
            """SELECT private_key_encrypted, hmac_secret_encrypted
            FROM project_keys WHERE project_id = ?""",
            (project_id,),
        ).fetchone()

    assert row is not None
    private_key, hmac_secret = row
    assert isinstance(private_key, bytes)
    assert hmac_secret is None or isinstance(hmac_secret, str)
    return private_key, hmac_secret


def _stored_secret_blobs(db_path: Path) -> list[str]:
    """Read encrypted secret values without decrypting them."""
    with sqlite3.connect(db_path) as conn:
        rows = conn.execute("SELECT value_encrypted FROM secrets ORDER BY id").fetchall()

    blobs: list[str] = []
    for row in rows:
        value = row[0]
        assert isinstance(value, str)
        blobs.append(value)
    return blobs


def _table_names(db_path: Path) -> set[str]:
    """Read user table names without creating or changing schema objects."""
    with sqlite3.connect(db_path) as conn:
        rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()

    names: set[str] = set()
    for row in rows:
        name = row[0]
        assert isinstance(name, str)
        names.add(name)
    return names


def _configure_rotation_keys(
    monkeypatch: pytest.MonkeyPatch,
    db_path: Path,
    old_key: str,
    new_key: str,
) -> None:
    """Provide the rotation command's database and non-interactive key inputs."""
    monkeypatch.setenv("SHIELD_DB_PATH", str(db_path))
    monkeypatch.setenv("SHIELD_MASTER_KEY", old_key)
    monkeypatch.setenv("OLD_KEY", old_key)
    monkeypatch.setenv("NEW_KEY", new_key)


def test_rotate_master_key_preserves_encrypted_project_and_secret_material(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Rotate every encrypted project and secret value without disclosure."""
    db_path = tmp_path / "shield.db"
    old_key = Fernet.generate_key().decode()
    new_key = Fernet.generate_key().decode()
    hmac_secret = "rotation-hmac-secret"
    secret_values = {
        "rotation/first": "rotation-secret-first",
        "rotation/second": "rotation-secret-second",
    }
    project_id = "rotation-project"
    record = ShieldDB(str(db_path), master_key=old_key).create_project(project_id, hmac_secret=hmac_secret)
    secret_store = SqliteSecretStore(str(db_path), master_key=old_key)
    for path, value in secret_values.items():
        asyncio.run(secret_store.put(path, value, tenant_id="rotation-tenant"))

    before_private, before_hmac = _stored_key_blobs(db_path, project_id)
    before_secrets = _stored_secret_blobs(db_path)
    assert b"-----BEGIN PRIVATE KEY-----" not in before_private
    assert hmac_secret not in (before_hmac or "")
    assert all(value not in blob for blob in before_secrets for value in secret_values.values())

    _configure_rotation_keys(monkeypatch, db_path, old_key, new_key)
    rotate_master_key_db()

    output = capsys.readouterr().out
    after_private, after_hmac = _stored_key_blobs(db_path, project_id)
    after_secrets = _stored_secret_blobs(db_path)
    assert old_key not in output
    assert new_key not in output
    assert hmac_secret not in output
    assert all(value not in output for value in secret_values.values())
    assert record.admin_token is not None
    assert record.admin_token not in output
    assert before_private != after_private
    assert before_hmac != after_hmac
    assert before_secrets != after_secrets
    assert b"-----BEGIN PRIVATE KEY-----" not in after_private
    assert hmac_secret not in (after_hmac or "")
    assert all(value not in blob for blob in after_secrets for value in secret_values.values())

    rotated_db = ShieldDB(str(db_path), master_key=new_key)
    rotated_secret_store = SqliteSecretStore(str(db_path), master_key=new_key)
    private_key = rotated_db.get_private_key(project_id)
    assert private_key is not None
    assert rotated_db.get_public_key(project_id) == (record.public_key_b64, record.algorithm, record.kid)
    assert rotated_db.decrypt_hmac_secret_text(after_hmac) == hmac_secret
    for path, value in secret_values.items():
        rotated_secret = asyncio.run(rotated_secret_store.get(path, tenant_id="rotation-tenant"))
        assert rotated_secret is not None
        assert rotated_secret.value == value

    old_db = ShieldDB(str(db_path), master_key=old_key)
    old_secret_store = SqliteSecretStore(str(db_path), master_key=old_key)
    with pytest.raises(ShieldDecryptionError):
        old_db.get_private_key(project_id)
    with pytest.raises(InvalidToken):
        old_db.decrypt_hmac_secret_text(after_hmac)
    for path in secret_values:
        with pytest.raises(ShieldDecryptionError):
            asyncio.run(old_secret_store.get(path, tenant_id="rotation-tenant"))


def test_rotate_master_key_rotates_secrets_without_projects(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Rotate Fernet secrets even when the PKI table has no project records."""
    db_path = tmp_path / "shield.db"
    old_key = Fernet.generate_key().decode()
    new_key = Fernet.generate_key().decode()
    path = "rotation/secrets-only"
    value = "rotation-secrets-only-value"
    old_store = SqliteSecretStore(str(db_path), master_key=old_key)
    asyncio.run(old_store.put(path, value, tenant_id="rotation-tenant"))
    before_secrets = _stored_secret_blobs(db_path)
    assert "project_keys" not in _table_names(db_path)

    _configure_rotation_keys(monkeypatch, db_path, old_key, new_key)
    rotate_master_key_db()

    after_secrets = _stored_secret_blobs(db_path)
    assert after_secrets != before_secrets
    assert value not in after_secrets[0]
    rotated_store = SqliteSecretStore(str(db_path), master_key=new_key)
    rotated = asyncio.run(rotated_store.get(path, tenant_id="rotation-tenant"))
    assert rotated is not None
    assert rotated.value == value
    with pytest.raises(ShieldDecryptionError):
        asyncio.run(old_store.get(path, tenant_id="rotation-tenant"))


def test_rotate_master_key_cli_rolls_back_projects_and_secrets_on_update_failure(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A secret write fault rolls back every encrypted table under the old key."""
    db_path = tmp_path / "shield.db"
    old_key = Fernet.generate_key().decode()
    new_key = Fernet.generate_key().decode()
    db = ShieldDB(str(db_path), master_key=old_key)
    db.create_project("first-project", hmac_secret="first-hmac")
    db.create_project("second-project", hmac_secret="second-hmac")
    secret_store = SqliteSecretStore(str(db_path), master_key=old_key)
    asyncio.run(secret_store.put("rotation/failure", "secret-before-failure", tenant_id="rotation-tenant"))
    before = {project_id: _stored_key_blobs(db_path, project_id) for project_id in ("first-project", "second-project")}
    before_secrets = _stored_secret_blobs(db_path)

    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """CREATE TRIGGER reject_secret_rotation
            BEFORE UPDATE OF value_encrypted ON secrets
            WHEN OLD.path = 'rotation/failure'
            BEGIN SELECT RAISE(ABORT, 'rotation write rejected'); END"""
        )

    _configure_rotation_keys(monkeypatch, db_path, old_key, new_key)
    result = runner.invoke(app, ["rotate-master-key"])

    after = {project_id: _stored_key_blobs(db_path, project_id) for project_id in ("first-project", "second-project")}
    after_secrets = _stored_secret_blobs(db_path)
    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert not isinstance(result.exception, sqlite3.IntegrityError)
    assert result.stderr == "Error: master key rotation failed.\n"
    assert "rotation write rejected" not in result.output
    assert old_key not in result.output
    assert new_key not in result.output
    assert "first-hmac" not in result.output
    assert "second-hmac" not in result.output
    assert "secret-before-failure" not in result.output
    assert after == before
    assert after_secrets == before_secrets
    assert db.get_private_key("first-project") is not None
    stored_secret = asyncio.run(secret_store.get("rotation/failure", tenant_id="rotation-tenant"))
    assert stored_secret is not None
    assert stored_secret.value == "secret-before-failure"


def test_rotate_master_key_cli_rolls_back_ignored_secret_update(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Treat a silently ignored secret update as a full rotation failure."""
    db_path = tmp_path / "shield.db"
    old_key = Fernet.generate_key().decode()
    new_key = Fernet.generate_key().decode()
    project_hmacs = {"first-project": "first-hmac", "second-project": "second-hmac"}
    secret_values = {
        "rotation/first": "first-secret-before-ignore",
        "rotation/ignored": "ignored-secret-before-ignore",
    }
    db = ShieldDB(str(db_path), master_key=old_key)
    for project_id, hmac_secret in project_hmacs.items():
        db.create_project(project_id, hmac_secret=hmac_secret)
    secret_store = SqliteSecretStore(str(db_path), master_key=old_key)
    for path, value in secret_values.items():
        asyncio.run(secret_store.put(path, value, tenant_id="rotation-tenant"))
    before_projects = {project_id: _stored_key_blobs(db_path, project_id) for project_id in project_hmacs}
    before_secrets = _stored_secret_blobs(db_path)

    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """CREATE TRIGGER ignore_secret_rotation
            BEFORE UPDATE OF value_encrypted ON secrets
            WHEN OLD.path = 'rotation/ignored'
            BEGIN SELECT RAISE(IGNORE); END"""
        )

    _configure_rotation_keys(monkeypatch, db_path, old_key, new_key)
    result = runner.invoke(app, ["rotate-master-key"])

    after_projects = {project_id: _stored_key_blobs(db_path, project_id) for project_id in project_hmacs}
    after_secrets = _stored_secret_blobs(db_path)
    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert result.stderr == "Error: master key rotation failed.\n"
    assert "Successfully re-encrypted" not in result.stdout
    assert old_key not in result.output
    assert new_key not in result.output
    assert all(hmac_secret not in result.output for hmac_secret in project_hmacs.values())
    assert all(secret_value not in result.output for secret_value in secret_values.values())
    assert after_projects == before_projects
    assert after_secrets == before_secrets

    for project_id, hmac_secret in project_hmacs.items():
        assert db.get_private_key(project_id) is not None
        _, encrypted_hmac = after_projects[project_id]
        assert encrypted_hmac is not None
        assert db.decrypt_hmac_secret_text(encrypted_hmac) == hmac_secret

    new_db = ShieldDB(str(db_path), master_key=new_key)
    new_secret_store = SqliteSecretStore(str(db_path), master_key=new_key)
    for project_id in project_hmacs:
        with pytest.raises(ShieldDecryptionError):
            new_db.get_private_key(project_id)
        _, encrypted_hmac = after_projects[project_id]
        assert encrypted_hmac is not None
        with pytest.raises(InvalidToken):
            new_db.decrypt_hmac_secret_text(encrypted_hmac)
    for path, value in secret_values.items():
        stored_secret = asyncio.run(secret_store.get(path, tenant_id="rotation-tenant"))
        assert stored_secret is not None
        assert stored_secret.value == value
        with pytest.raises(ShieldDecryptionError):
            asyncio.run(new_secret_store.get(path, tenant_id="rotation-tenant"))


def test_rotate_master_key_cli_rolls_back_ignored_project_update(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Treat a silently ignored project-key update as a full rotation failure."""
    db_path = tmp_path / "shield.db"
    old_key = Fernet.generate_key().decode()
    new_key = Fernet.generate_key().decode()
    project_id = "ignored-project"
    hmac_secret = "ignored-project-hmac"
    secret_path = "rotation/ignored-project"
    secret_value = "ignored-project-secret"
    old_db = ShieldDB(str(db_path), master_key=old_key)
    old_db.create_project(project_id, hmac_secret=hmac_secret)
    old_secret_store = SqliteSecretStore(str(db_path), master_key=old_key)
    asyncio.run(old_secret_store.put(secret_path, secret_value, tenant_id="rotation-tenant"))
    before_private, before_hmac = _stored_key_blobs(db_path, project_id)
    before_secrets = _stored_secret_blobs(db_path)

    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """CREATE TRIGGER ignore_project_key_rotation
            BEFORE UPDATE OF private_key_encrypted ON project_keys
            WHEN OLD.project_id = 'ignored-project'
            BEGIN SELECT RAISE(IGNORE); END"""
        )

    _configure_rotation_keys(monkeypatch, db_path, old_key, new_key)
    result = runner.invoke(app, ["rotate-master-key"])

    after_private, after_hmac = _stored_key_blobs(db_path, project_id)
    after_secrets = _stored_secret_blobs(db_path)
    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert result.stderr == "Error: master key rotation failed.\n"
    assert "Successfully re-encrypted" not in result.stdout
    assert old_key not in result.output
    assert new_key not in result.output
    assert hmac_secret not in result.output
    assert secret_value not in result.output
    assert after_private == before_private
    assert after_hmac == before_hmac
    assert after_secrets == before_secrets

    assert old_db.get_private_key(project_id) is not None
    assert after_hmac is not None
    assert old_db.decrypt_hmac_secret_text(after_hmac) == hmac_secret
    stored_secret = asyncio.run(old_secret_store.get(secret_path, tenant_id="rotation-tenant"))
    assert stored_secret is not None
    assert stored_secret.value == secret_value

    new_db = ShieldDB(str(db_path), master_key=new_key)
    new_secret_store = SqliteSecretStore(str(db_path), master_key=new_key)
    with pytest.raises(ShieldDecryptionError):
        new_db.get_private_key(project_id)
    with pytest.raises(InvalidToken):
        new_db.decrypt_hmac_secret_text(after_hmac)
    with pytest.raises(ShieldDecryptionError):
        asyncio.run(new_secret_store.get(secret_path, tenant_id="rotation-tenant"))


def test_rotate_master_key_cli_rejects_wrong_old_key_without_disclosure(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Fail non-interactively for a wrong old key without printing key material."""
    db_path = tmp_path / "shield.db"
    persisted_key = Fernet.generate_key().decode()
    wrong_old_key = Fernet.generate_key().decode()
    new_key = Fernet.generate_key().decode()
    ShieldDB(str(db_path), master_key=persisted_key).create_project("cli-rotation", hmac_secret="cli-hmac")
    before = _stored_key_blobs(db_path, "cli-rotation")

    _configure_rotation_keys(monkeypatch, db_path, wrong_old_key, new_key)
    result = runner.invoke(app, ["rotate-master-key"])

    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert not isinstance(result.exception, InvalidToken)
    assert result.stderr == "Error: master key rotation failed.\n"
    assert "InvalidToken" not in result.output
    assert "Successfully re-encrypted" not in result.stdout
    assert persisted_key not in result.output
    assert wrong_old_key not in result.output
    assert new_key not in result.output
    assert "cli-hmac" not in result.output
    assert _stored_key_blobs(db_path, "cli-rotation") == before


def test_rotate_master_key_cli_rejects_malformed_configured_key_without_disclosure(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Normalize malformed SHIELD_MASTER_KEY config errors at the CLI boundary."""
    db_path = tmp_path / "shield.db"
    persisted_key = Fernet.generate_key().decode()
    new_key = Fernet.generate_key().decode()
    malformed_configured_key = "malformed-configured-master-key"
    secret_value = "malformed-config-secret"
    db = ShieldDB(str(db_path), master_key=persisted_key)
    db.create_project("malformed-config-project", hmac_secret="malformed-config-hmac")
    secret_store = SqliteSecretStore(str(db_path), master_key=persisted_key)
    asyncio.run(secret_store.put("rotation/malformed-config", secret_value, tenant_id="rotation-tenant"))
    before_project = _stored_key_blobs(db_path, "malformed-config-project")
    before_secrets = _stored_secret_blobs(db_path)

    _configure_rotation_keys(monkeypatch, db_path, persisted_key, new_key)
    monkeypatch.setenv("SHIELD_MASTER_KEY", malformed_configured_key)
    result = runner.invoke(app, ["rotate-master-key"])

    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert result.stderr == "Error: master key rotation failed.\n"
    assert "Successfully re-encrypted" not in result.stdout
    assert malformed_configured_key not in result.output
    assert persisted_key not in result.output
    assert new_key not in result.output
    assert "malformed-config-hmac" not in result.output
    assert secret_value not in result.output
    assert _stored_key_blobs(db_path, "malformed-config-project") == before_project
    assert _stored_secret_blobs(db_path) == before_secrets


def test_rotate_master_key_cli_rejects_malformed_yaml_config_without_disclosure(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Normalize config parser failures without touching encrypted database rows."""
    db_path = tmp_path / "shield.db"
    persisted_key = Fernet.generate_key().decode()
    new_key = Fernet.generate_key().decode()
    malformed_value = "malformed-yaml-master-key"
    config_path = tmp_path / "malformed-shield.yml"
    config_path.write_text(f"shield_db_path: [{malformed_value}\n", encoding="utf-8")
    db = ShieldDB(str(db_path), master_key=persisted_key)
    db.create_project("malformed-yaml-project", hmac_secret="malformed-yaml-hmac")
    secret_store = SqliteSecretStore(str(db_path), master_key=persisted_key)
    asyncio.run(secret_store.put("rotation/malformed-yaml", "malformed-yaml-secret", tenant_id="rotation-tenant"))
    before_project = _stored_key_blobs(db_path, "malformed-yaml-project")
    before_secrets = _stored_secret_blobs(db_path)

    _configure_rotation_keys(monkeypatch, db_path, persisted_key, new_key)
    monkeypatch.setenv("CU_SHIELD_CONFIG_FILE", str(config_path))
    result = runner.invoke(app, ["rotate-master-key"])

    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert result.stderr == "Error: master key rotation failed.\n"
    assert "Successfully re-encrypted" not in result.stdout
    assert "ParserError" not in result.output
    assert "while parsing" not in result.output
    assert malformed_value not in result.output
    assert persisted_key not in result.output
    assert new_key not in result.output
    assert "malformed-yaml-hmac" not in result.output
    assert "malformed-yaml-secret" not in result.output
    assert _stored_key_blobs(db_path, "malformed-yaml-project") == before_project
    assert _stored_secret_blobs(db_path) == before_secrets


def test_rotate_master_key_cli_rejects_wrong_old_key_against_empty_db_without_mutation(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Fail closed when no encrypted row can authenticate a supplied old key."""
    db_path = tmp_path / "shield.db"
    wrong_old_key = Fernet.generate_key().decode()
    new_key = Fernet.generate_key().decode()
    with sqlite3.connect(db_path):
        pass
    before = db_path.read_bytes()

    _configure_rotation_keys(monkeypatch, db_path, wrong_old_key, new_key)
    result = runner.invoke(app, ["rotate-master-key"])

    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert result.stderr == "Error: master key rotation failed.\n"
    assert "Successfully re-encrypted" not in result.stdout
    assert wrong_old_key not in result.output
    assert new_key not in result.output
    assert db_path.read_bytes() == before


def test_rotate_master_key_cli_rejects_identical_keys_without_mutation(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Reject a no-op key rotation before rewriting project or secret rows."""
    db_path = tmp_path / "shield.db"
    old_key = Fernet.generate_key().decode()
    secret_value = "same-key-secret"
    db = ShieldDB(str(db_path), master_key=old_key)
    db.create_project("same-key-project", hmac_secret="same-key-hmac")
    secret_store = SqliteSecretStore(str(db_path), master_key=old_key)
    asyncio.run(secret_store.put("rotation/same-key", secret_value, tenant_id="rotation-tenant"))
    before_project = _stored_key_blobs(db_path, "same-key-project")
    before_secrets = _stored_secret_blobs(db_path)

    _configure_rotation_keys(monkeypatch, db_path, old_key, old_key)
    result = runner.invoke(app, ["rotate-master-key"])

    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert result.stderr == "Error: master key rotation failed.\n"
    assert "Successfully re-encrypted" not in result.stdout
    assert old_key not in result.output
    assert "same-key-hmac" not in result.output
    assert secret_value not in result.output
    assert _stored_key_blobs(db_path, "same-key-project") == before_project
    assert _stored_secret_blobs(db_path) == before_secrets


def test_rotate_master_key_cli_rejects_noncanonical_padded_new_key_without_mutation(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Reject Fernet-permitted padded NEW_KEY input before any rewrite."""
    db_path = tmp_path / "shield.db"
    old_key = Fernet.generate_key().decode()
    new_key = f"{old_key}="
    Fernet(new_key.encode())
    db = ShieldDB(str(db_path), master_key=old_key)
    db.create_project("equivalent-key-project", hmac_secret="equivalent-key-hmac")
    secret_store = SqliteSecretStore(str(db_path), master_key=old_key)
    asyncio.run(secret_store.put("rotation/equivalent-key", "equivalent-key-secret", tenant_id="rotation-tenant"))
    before_project = _stored_key_blobs(db_path, "equivalent-key-project")
    before_secrets = _stored_secret_blobs(db_path)

    _configure_rotation_keys(monkeypatch, db_path, old_key, new_key)
    result = runner.invoke(app, ["rotate-master-key"])

    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert result.stderr == "Error: master key rotation failed.\n"
    assert "Successfully re-encrypted" not in result.stdout
    assert old_key not in result.output
    assert new_key not in result.output
    assert "equivalent-key-hmac" not in result.output
    assert "equivalent-key-secret" not in result.output
    assert _stored_key_blobs(db_path, "equivalent-key-project") == before_project
    assert _stored_secret_blobs(db_path) == before_secrets


def test_rotate_master_key_cli_uses_strict_urlsafe_base64_decoder(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Require the decoder that rejects non-URL-safe base64 characters."""
    db_path = tmp_path / "missing.db"
    old_key = Fernet.generate_key().decode()
    new_key = Fernet.generate_key().decode()
    _configure_rotation_keys(monkeypatch, db_path, old_key, new_key)

    with patch("base64.b64decode", wraps=base64.b64decode) as decode:
        result = runner.invoke(app, ["rotate-master-key"])

    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert result.stderr == "Error: master key rotation failed.\n"
    assert old_key not in result.output
    assert new_key not in result.output
    expected_strict_decodes = [
        call(old_key.encode("ascii"), altchars=b"-_", validate=True),
        call(new_key.encode("ascii"), altchars=b"-_", validate=True),
    ]
    assert all(expected_decode in decode.call_args_list for expected_decode in expected_strict_decodes)


@pytest.mark.parametrize("invalid_character", ("!", " "))
def test_rotate_master_key_cli_rejects_noncanonical_new_key_without_mutation(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    invalid_character: str,
) -> None:
    """Reject junk or whitespace in NEW_KEY before the rotation transaction."""
    db_path = tmp_path / "shield.db"
    old_key = Fernet.generate_key().decode()
    new_key = Fernet.generate_key().decode()
    malformed_new_key = f"{new_key[:10]}{invalid_character}{new_key[10:]}"
    db = ShieldDB(str(db_path), master_key=old_key)
    db.create_project("noncanonical-new-key-project", hmac_secret="noncanonical-new-key-hmac")
    secret_store = SqliteSecretStore(str(db_path), master_key=old_key)
    asyncio.run(
        secret_store.put("rotation/noncanonical-new-key", "noncanonical-new-key-secret", tenant_id="rotation-tenant")
    )
    before_project = _stored_key_blobs(db_path, "noncanonical-new-key-project")
    before_secrets = _stored_secret_blobs(db_path)

    _configure_rotation_keys(monkeypatch, db_path, old_key, malformed_new_key)
    result = runner.invoke(app, ["rotate-master-key"])

    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert result.stderr == "Error: master key rotation failed.\n"
    assert "Successfully re-encrypted" not in result.stdout
    assert old_key not in result.output
    assert new_key not in result.output
    assert malformed_new_key not in result.output
    assert "noncanonical-new-key-hmac" not in result.output
    assert "noncanonical-new-key-secret" not in result.output
    assert _stored_key_blobs(db_path, "noncanonical-new-key-project") == before_project
    assert _stored_secret_blobs(db_path) == before_secrets


@pytest.mark.parametrize(
    ("input_name", "input_value"),
    [
        ("OLD_KEY", ""),
        ("NEW_KEY", ""),
        ("OLD_KEY", "not-a-valid-fernet-key"),
        ("NEW_KEY", "not-a-valid-fernet-key"),
    ],
)
def test_rotate_master_key_cli_rejects_invalid_inputs_without_empty_db_mutation(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    input_name: str,
    input_value: str,
) -> None:
    """Reject missing or malformed keys before modifying even an empty database."""
    db_path = tmp_path / "shield.db"
    configured_old_key = Fernet.generate_key().decode()
    new_key = Fernet.generate_key().decode()
    with sqlite3.connect(db_path):
        pass
    before_tables = _table_names(db_path)

    _configure_rotation_keys(monkeypatch, db_path, configured_old_key, new_key)
    monkeypatch.setenv(input_name, input_value)
    if input_name == "OLD_KEY" and not input_value:
        monkeypatch.setenv("SHIELD_MASTER_KEY", "")
    monkeypatch.setattr(getpass, "getpass", _empty_getpass)
    result = runner.invoke(app, ["rotate-master-key"])

    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert result.stderr == "Error: master key rotation failed.\n"
    assert "Successfully re-encrypted" not in result.stdout
    assert configured_old_key not in result.output
    assert new_key not in result.output
    if input_value:
        assert input_value not in result.output
    assert _table_names(db_path) == before_tables


_MASTER = Fernet.generate_key().decode()
_NEW_MASTER = Fernet.generate_key().decode()
_PEM = Ed25519PrivateKey.generate().private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())
# Every state a stored secret can have; the live one is written last, so a fault in it follows other rewrites.
_SECRETS = {"deleted": "deleted-value", "expired": "expired-value", "live": "live-value"}
_COMMANDS: dict[str, tuple[str, ...]] = {
    "master": ("rotate-master-key",),
    "secret-store": ("rotate-purpose-key", "secret-store", "--to-version", "5"),
    "session-material": ("rotate-purpose-key", "session-material", "--to-version", "5"),
    "migrate": ("migrate-legacy-keys",),
}
_FAILURES = {
    "rotate-master-key": "Error: master key rotation failed.\n",
    "rotate-purpose-key": "Error: purpose key rotation failed.\n",
    "migrate-legacy-keys": "Error: legacy key migration failed.\n",
}


def _ciphers(master_key: str, session_version: int, secret_version: int) -> tuple[Fernet, Fernet]:
    return (
        derive_purpose_fernet(master_key, KeyPurpose.SESSION_MATERIAL, key_version=session_version),
        derive_purpose_fernet(master_key, KeyPurpose.SECRET_STORE, key_version=secret_version),
    )


def _seed(db_path: Path, session: Fernet, secrets: Fernet) -> None:
    """Store two projects, one encrypted policy, and a secret in every state under the given ciphers."""
    _ = ShieldDB(str(db_path), master_key=_MASTER), SqliteSecretStore(str(db_path), master_key=_MASTER)
    with closing(sqlite3.connect(db_path)) as conn, conn:
        conn.executemany(
            """INSERT INTO project_keys (project_id, kid, public_key_b64, private_key_encrypted,
            hmac_secret_encrypted, created_at, rotated_at) VALUES (?, 'kid', 'public', ?, ?, 1.0, 1.0)""",
            [
                ("alpha", session.encrypt(_PEM), session.encrypt(b"alpha-hmac").decode()),
                ("beta", session.encrypt(_PEM), None),
            ],
        )
        conn.executemany(
            """INSERT INTO project_policies (project_id, allowed_permissions, created_at, updated_at)
            VALUES (?, ?, 1.0, 1.0)""",
            [("alpha", session.encrypt(b'["brain:read"]').decode()), ("beta", '["tools:write"]')],
        )
        conn.executemany(
            """INSERT INTO secrets (path, value_encrypted, encryption_backend, created_at, updated_at,
            expires_at, deleted_at) VALUES (?, ?, ?, 1.0, 1.0, ?, ?)""",
            [
                ("deleted", secrets.encrypt(b"deleted-value").decode(), "fernet", None, 2.0),
                ("expired", secrets.encrypt(b"expired-value").decode(), "fernet", 2.0, None),
                ("plain", "dev-plaintext", "none", None, None),
                ("live", secrets.encrypt(b"live-value").decode(), "fernet", None, None),
            ],
        )


def _dump(db_path: Path, tables: Sequence[str] = ("project_keys", "project_policies", "secrets")) -> list[object]:
    """Read every column of the tables that hold ciphertext."""
    with closing(sqlite3.connect(db_path)) as conn:
        return [conn.execute(f"SELECT * FROM {table} ORDER BY rowid").fetchall() for table in tables]


def _assert_session_material(db_path: Path, master_key: str, key_version: int, *, readable: bool) -> None:
    db = ShieldDB(str(db_path), master_key=master_key, key_version=key_version)
    _, hmac_secret = _stored_key_blobs(db_path, "alpha")
    if not readable:
        for project_id in ("alpha", "beta"):
            with pytest.raises(ShieldDecryptionError):
                db.get_private_key(project_id)
        with pytest.raises(ShieldDecryptionError):
            db.get_policy("alpha")
        with pytest.raises(InvalidToken):
            db.decrypt_hmac_secret_text(hmac_secret)
        return
    for project_id, permissions in (("alpha", ("brain:read",)), ("beta", ("tools:write",))):
        private_key = db.get_private_key(project_id)
        assert private_key is not None
        assert private_key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()) == _PEM
        policy = db.get_policy(project_id)
        assert policy is not None and policy.allowed_permissions == permissions
    assert db.decrypt_hmac_secret_text(hmac_secret) == "alpha-hmac"
    assert _stored_key_blobs(db_path, "beta")[1] is None


def _assert_secrets(db_path: Path, master_key: str, key_version: int, *, readable: bool) -> None:
    store = SqliteSecretStore(str(db_path), master_key=master_key, key_version=key_version)
    plain = asyncio.run(store.get("plain"))
    assert plain is not None and plain.value == "dev-plaintext"
    if not readable:
        with pytest.raises(ShieldDecryptionError):
            asyncio.run(store.get("live"))
        return
    live = asyncio.run(store.get("live"))
    assert live is not None and live.value == "live-value"
    _, cipher = _ciphers(master_key, 1, key_version)
    with closing(sqlite3.connect(db_path)) as conn:
        rows = conn.execute("SELECT path, value_encrypted FROM secrets WHERE encryption_backend = 'fernet'").fetchall()
    assert {path: cipher.decrypt(value).decode() for path, value in rows} == _SECRETS


@pytest.fixture
def rotation_db(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Configure a database whose purposes use different key versions, so a mixed-up version fails."""
    _configure_rotation_keys(monkeypatch, tmp_path / "shield.db", _MASTER, _NEW_MASTER)
    monkeypatch.setenv("SHIELD_SESSION_MATERIAL_KEY_VERSION", "3")
    monkeypatch.setenv("SHIELD_SECRET_STORE_KEY_VERSION", "4")
    return tmp_path / "shield.db"


def _assert_refused_without_change(db_path: Path, command: Sequence[str]) -> None:
    before = _dump(db_path)
    result = runner.invoke(app, command)
    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert result.stderr == _FAILURES[command[0]]
    assert result.stdout == ""
    assert _dump(db_path) == before


@pytest.mark.parametrize(
    ("command", "before", "after"),
    [
        ("master", (_MASTER, 3, 4), (_NEW_MASTER, 3, 4)),
        ("secret-store", (_MASTER, 3, 4), (_MASTER, 3, 5)),
        ("session-material", (_MASTER, 3, 4), (_MASTER, 5, 4)),
    ],
)
def test_rotation_moves_only_the_selected_purposes(
    rotation_db: Path, command: str, before: tuple[str, int, int], after: tuple[str, int, int]
) -> None:
    _seed(rotation_db, *_ciphers(*before))
    untouched = {"master": (), "secret-store": ("project_keys", "project_policies"), "session-material": ("secrets",)}
    unchanged = _dump(rotation_db, untouched[command])

    result = runner.invoke(app, _COMMANDS[command])

    assert result.exit_code == 0, result.output
    master_key, session_version, secret_version = after
    _assert_session_material(rotation_db, master_key, session_version, readable=True)
    _assert_secrets(rotation_db, master_key, secret_version, readable=True)
    _assert_session_material(rotation_db, *before[:2], readable=before[:2] == after[:2])
    _assert_secrets(rotation_db, before[0], before[2], readable=(before[0], before[2]) == (after[0], after[2]))
    assert _dump(rotation_db, untouched[command]) == unchanged
    counts = {
        "master": "3 secret-store, 4 session-material",
        "secret-store": "3 secret-store",
        "session-material": "4 session-material",
    }
    assert f"Successfully re-encrypted stored values: {counts[command]}.\n" in result.stdout
    if command != "master":
        assert f"Set SHIELD_{KeyPurpose(command).name}_KEY_VERSION=5 before" in result.stdout


def test_legacy_rows_are_unreadable_until_one_migration(rotation_db: Path) -> None:
    """Only the migration reads master-key ciphertext, and it runs once."""
    legacy = Fernet(_MASTER)
    _seed(rotation_db, legacy, legacy)
    _assert_session_material(rotation_db, _MASTER, 3, readable=False)
    _assert_secrets(rotation_db, _MASTER, 4, readable=False)
    # An upgraded Shield can write before the operator migrates; that row must neither block nor change.
    store = SqliteSecretStore(str(rotation_db), master_key=_MASTER, key_version=4)
    asyncio.run(store.put("new", "new-value"))
    new_row = _stored_secret_blobs(rotation_db)[-1]

    result = runner.invoke(app, _COMMANDS["migrate"])

    assert result.exit_code == 0, result.output
    assert "Successfully re-encrypted stored values: 3 secret-store, 4 session-material.\n" in result.stdout
    assert _stored_secret_blobs(rotation_db)[-1] == new_row
    with closing(sqlite3.connect(rotation_db)) as conn, conn:
        conn.execute("DELETE FROM secrets WHERE path = 'new'")
    _assert_session_material(rotation_db, _MASTER, 3, readable=True)
    _assert_secrets(rotation_db, _MASTER, 4, readable=True)
    _assert_refused_without_change(rotation_db, _COMMANDS["migrate"])

    with closing(sqlite3.connect(rotation_db)) as conn, conn:
        conn.execute("UPDATE secrets SET value_encrypted = ? WHERE path = 'live'", (legacy.encrypt(b"old").decode(),))
    _assert_secrets(rotation_db, _MASTER, 4, readable=False)


_FAULTS = {
    "foreign-key-secret": f"""UPDATE secrets SET value_encrypted = '{Fernet(_NEW_MASTER).encrypt(b"x").decode()}'
        WHERE path = 'live'""",
    "foreign-key-policy": "UPDATE project_policies SET allowed_permissions = 'gAAAAAtampered' WHERE project_id = 'alpha'",
    "blob-secret": "UPDATE secrets SET value_encrypted = CAST(value_encrypted AS BLOB) WHERE path = 'live'",
    "text-private-key": """UPDATE project_keys SET private_key_encrypted = CAST(private_key_encrypted AS TEXT)
        WHERE project_id = 'beta'""",
    "ignored-secret-update": """CREATE TRIGGER fault BEFORE UPDATE ON secrets WHEN OLD.path = 'live'
        BEGIN SELECT RAISE(IGNORE); END""",
    "ignored-policy-update": "CREATE TRIGGER fault BEFORE UPDATE ON project_policies BEGIN SELECT RAISE(IGNORE); END",
    "rejected-secret-update": """CREATE TRIGGER fault BEFORE UPDATE ON secrets WHEN OLD.path = 'live'
        BEGIN SELECT RAISE(ABORT, 'rejected'); END""",
    "rejected-policy-update": """CREATE TRIGGER fault BEFORE UPDATE ON project_policies
        BEGIN SELECT RAISE(ABORT, 'rejected'); END""",
    "empty": "DELETE FROM secrets",
}


@pytest.mark.parametrize(
    ("command", "fault"),
    [
        *(("migrate", fault) for fault in _FAULTS if fault != "empty"),
        *(("master", fault) for fault in _FAULTS if fault != "empty"),
        *(("secret-store", fault) for fault in _FAULTS if fault == "empty" or "secret" in fault),
        *(("session-material", fault) for fault in _FAULTS if "policy" in fault or "private" in fault),
    ],
)
def test_failed_rewrite_rolls_back_every_row(rotation_db: Path, command: str, fault: str) -> None:
    legacy = Fernet(_MASTER)
    _seed(rotation_db, *((legacy, legacy) if command == "migrate" else _ciphers(_MASTER, 3, 4)))
    with closing(sqlite3.connect(rotation_db)) as conn, conn:
        conn.execute(_FAULTS[fault])

    _assert_refused_without_change(rotation_db, _COMMANDS[command])


@pytest.mark.parametrize("command", _COMMANDS)
def test_rewrite_refuses_rows_of_another_master_key(
    monkeypatch: pytest.MonkeyPatch, rotation_db: Path, command: str
) -> None:
    other_key = Fernet.generate_key().decode()
    other = Fernet(other_key)
    _seed(rotation_db, *((other, other) if command == "migrate" else _ciphers(other_key, 3, 4)))

    _assert_refused_without_change(rotation_db, _COMMANDS[command])

    monkeypatch.setenv("SHIELD_MASTER_KEY", "")
    monkeypatch.delenv("OLD_KEY")
    monkeypatch.setattr(getpass, "getpass", _empty_getpass)
    _assert_refused_without_change(rotation_db, _COMMANDS[command])


@pytest.mark.parametrize("command", _COMMANDS)
def test_rewrite_does_not_create_a_missing_database(rotation_db: Path, command: str) -> None:
    result = runner.invoke(app, _COMMANDS[command])

    assert result.exit_code == 1
    assert result.stderr == _FAILURES[_COMMANDS[command][0]]
    assert not rotation_db.exists()


@pytest.mark.parametrize(
    ("purpose", "to_version"),
    [("secret-store", "4"), ("secret-store", "3"), ("session-material", "3"), ("trace-artifact", "2")],
)
def test_purpose_rotation_refuses_an_older_version_or_a_purpose_stored_elsewhere(
    rotation_db: Path, purpose: str, to_version: str
) -> None:
    _seed(rotation_db, *_ciphers(_MASTER, 3, 4))

    with patch.object(sqlite3, "connect", wraps=sqlite3.connect) as connect:
        result = runner.invoke(app, ["rotate-purpose-key", purpose, "--to-version", to_version])

    assert result.exit_code == 1
    assert result.stderr == _FAILURES["rotate-purpose-key"]
    assert connect.called == (purpose == "trace-artifact")
    _assert_session_material(rotation_db, _MASTER, 3, readable=True)
    _assert_secrets(rotation_db, _MASTER, 4, readable=True)


def test_rewrite_holds_the_write_lock_before_it_decrypts(rotation_db: Path) -> None:
    """A writer that commits after the rows are read would leave a row under the old key."""
    _seed(rotation_db, *_ciphers(_MASTER, 3, 4))
    decrypt = Fernet.decrypt
    write_errors: list[str] = []

    def decrypt_during_external_write(cipher: Fernet, token: bytes | str) -> bytes:
        with closing(sqlite3.connect(rotation_db, timeout=0)) as conn:
            try:
                conn.execute("DELETE FROM secrets")
            except sqlite3.OperationalError as exc:
                write_errors.append(str(exc))
        return decrypt(cipher, token)

    with patch.object(Fernet, "decrypt", decrypt_during_external_write):
        result = runner.invoke(app, _COMMANDS["secret-store"])

    assert result.exit_code == 0, result.output
    assert write_errors == ["database is locked"] * len(_SECRETS)


def test_local_commands_open_the_database_with_the_configured_session_key(
    monkeypatch: pytest.MonkeyPatch, rotation_db: Path
) -> None:
    """The service .env supplies the key version but never replaces an exported value."""
    monkeypatch.chdir(rotation_db.parent)
    monkeypatch.delenv("SHIELD_SESSION_MATERIAL_KEY_VERSION")
    dotenv = f"SHIELD_SESSION_MATERIAL_KEY_VERSION = '3'\nSHIELD_MASTER_KEY={_NEW_MASTER}\n"
    (rotation_db.parent / ".env").write_text(dotenv, encoding="utf-8")

    result = runner.invoke(app, ["create-forge"])

    assert result.exit_code == 0, result.output
    assert ShieldDB(str(rotation_db), master_key=_MASTER, key_version=3).get_private_key("contextforge") is not None


@pytest.mark.parametrize(
    ("configured_key", "typed_key"),
    [(_MASTER, ""), (_NEW_MASTER, _MASTER)],
    ids=["enter-uses-configured-key", "typed-key-wins"],
)
def test_master_rotation_prompts_for_keys_missing_from_the_environment(
    monkeypatch: pytest.MonkeyPatch, rotation_db: Path, configured_key: str, typed_key: str
) -> None:
    _seed(rotation_db, *_ciphers(_MASTER, 3, 4))
    monkeypatch.delenv("OLD_KEY")
    monkeypatch.delenv("NEW_KEY")
    monkeypatch.setenv("SHIELD_MASTER_KEY", configured_key)

    def answer(prompt: str) -> str:
        return _NEW_MASTER if "NEW" in prompt else typed_key

    monkeypatch.setattr(getpass, "getpass", answer)

    result = runner.invoke(app, _COMMANDS["master"])

    assert result.exit_code == 0, result.output
    _assert_secrets(rotation_db, _NEW_MASTER, 4, readable=True)


@pytest.mark.parametrize("failure", [EOFError, OSError])
def test_master_rotation_without_a_terminal_changes_nothing(
    monkeypatch: pytest.MonkeyPatch, rotation_db: Path, failure: type[Exception]
) -> None:
    _seed(rotation_db, *_ciphers(_MASTER, 3, 4))
    monkeypatch.delenv("NEW_KEY")

    def unavailable(_prompt: str) -> str:
        raise failure

    monkeypatch.setattr(getpass, "getpass", unavailable)

    _assert_refused_without_change(rotation_db, _COMMANDS["master"])
