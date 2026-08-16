"""Tests for encrypted Shield master-key database rotation."""

from __future__ import annotations

import asyncio
<<<<<<< HEAD
=======
import base64
>>>>>>> e08f7e97 (fix(shield): close security hardening gaps)
import getpass
import sqlite3
from pathlib import Path
from typing import TextIO
<<<<<<< HEAD
=======
from unittest.mock import call, patch
>>>>>>> e08f7e97 (fix(shield): close security hardening gaps)

import pytest
from contextunity.core.exceptions import ShieldDecryptionError
from contextunity.shield.admin import rotate_master_key_db
from contextunity.shield.cli import app
from contextunity.shield.db import ShieldDB
from contextunity.shield.secrets.sqlite_store import SqliteSecretStore
from cryptography.fernet import Fernet, InvalidToken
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


<<<<<<< HEAD
=======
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


>>>>>>> e08f7e97 (fix(shield): close security hardening gaps)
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
