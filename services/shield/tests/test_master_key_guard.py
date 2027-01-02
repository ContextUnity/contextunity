"""Fail-closed guards for SHIELD_MASTER_KEY.

Pins three contracts:
1. ShieldService refuses to start without a master key, or with the in-memory
   env secret backend, outside dev mode.
2. ShieldDB refuses plaintext private-key storage outside dev mode.
3. ShieldConfig and every key consumer accept only one spelling of a master key
   and only positive purpose key versions.
4. Purpose keys are HKDF-SHA256 outputs with fixed labels.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
from collections.abc import Callable
from pathlib import Path

import pytest
from contextunity.core.exceptions import ConfigurationError, ShieldDecryptionError
from contextunity.shield.config import SecretBackendType, ShieldConfig, load_config
from contextunity.shield.db import ShieldDB
from contextunity.shield.exceptions import ShieldValidationError
from contextunity.shield.key_derivation import KeyPurpose, derive_purpose_digest_key, derive_purpose_fernet
from contextunity.shield.secrets.factory import create_secret_backend
from contextunity.shield.secrets.sqlite_store import SqliteSecretStore
from contextunity.shield.trace_artifact_protector import TraceArtifactProtector
from cryptography.fernet import Fernet
from pydantic import ValidationError


@pytest.fixture
def db_path(tmp_path_factory: pytest.TempPathFactory) -> str:
    return str(tmp_path_factory.mktemp("shield") / "shield.db")


@pytest.fixture
def master_key() -> str:
    return Fernet.generate_key().decode()


def test_service_requires_master_key_outside_dev_mode(db_path: str) -> None:
    from contextunity.shield.service.shield_service import ShieldService

    config = ShieldConfig(
        dev_mode=False,
        shield_master_key="",
        shield_db_path=db_path,
    )
    with pytest.raises(ConfigurationError, match="SHIELD_MASTER_KEY is required"):
        ShieldService(config)


def test_service_refuses_env_secret_backend_outside_dev_mode(db_path: str, master_key: str) -> None:
    from contextunity.shield.service.shield_service import ShieldService

    config = ShieldConfig(
        dev_mode=False,
        shield_master_key=master_key,
        shield_db_path=db_path,
        shield_secret_backend=SecretBackendType.ENV,
    )
    with pytest.raises(ConfigurationError, match="SHIELD_SECRET_BACKEND=env"):
        ShieldService(config)


def test_service_allows_missing_master_key_in_dev_mode(db_path: str) -> None:
    from contextunity.shield.service.shield_service import ShieldService

    config = ShieldConfig(
        dev_mode=True,
        shield_master_key="",
        shield_db_path=db_path,
    )
    service = ShieldService(config)
    assert service is not None


_KEY_CONSUMERS: dict[str, Callable[[str, str, int], object]] = {
    "shield-db": lambda path, key, version: ShieldDB(path, master_key=key, dev_mode=not key, key_version=version),
    "secret-store": lambda path, key, version: SqliteSecretStore(
        path, master_key=key, dev_mode=not key, key_version=version
    ),
    "secret-factory": lambda path, key, version: create_secret_backend(
        "sqlite", db_path=path, master_key=key, dev_mode=not key, secret_store_key_version=version
    ),
    "trace-artifact": lambda _path, key, version: TraceArtifactProtector(key, version),
}
# 0xfb bytes make the standard and urlsafe alphabets differ.
_MASTER_KEY = base64.urlsafe_b64encode(b"\xfb" * 32).decode()
_MALFORMED_KEYS = {
    "garbage": "not-a-fernet-key",
    "non-ascii": f"{_MASTER_KEY[:-2]}é=",
    "short": base64.urlsafe_b64encode(b"k" * 31).decode(),
    "long": base64.urlsafe_b64encode(b"k" * 33).decode(),
    "extra-padding": f"{_MASTER_KEY}=",
    "trailing-newline": f"{_MASTER_KEY}\n",
    "standard-alphabet": _MASTER_KEY.replace("-", "+").replace("_", "/"),
    "unused-bits-set": f"{_MASTER_KEY[:-2]}{chr(ord(_MASTER_KEY[-2]) + 1)}=",
}


@pytest.mark.parametrize("malformed", _MALFORMED_KEYS.values(), ids=_MALFORMED_KEYS.keys())
def test_shield_db_rejects_malformed_fernet_key(db_path: str, malformed: str) -> None:
    """ShieldDB, the secret store, the protector, and the config refuse the same key spellings."""
    for build in _KEY_CONSUMERS.values():
        with pytest.raises(ShieldValidationError, match="not a valid Fernet key") as error:
            build(db_path, malformed, 1)
        assert malformed not in str(error.value)
    assert not Path(db_path).exists()
    with pytest.raises(ValidationError, match="not a valid Fernet key"):
        ShieldConfig(shield_master_key=malformed)


@pytest.mark.parametrize("version", [0, -1])
@pytest.mark.parametrize(
    ("consumer", "master_key"),
    [(consumer, _MASTER_KEY) for consumer in _KEY_CONSUMERS]
    # Keyless dev storage derives nothing, so the store itself must check. The protector refuses an empty key.
    + [(consumer, "") for consumer in _KEY_CONSUMERS if consumer != "trace-artifact"],
)
def test_key_consumers_reject_a_nonpositive_key_version(
    tmp_path: Path, consumer: str, master_key: str, version: int
) -> None:
    db_path = tmp_path / "data" / "shield.db"
    build = _KEY_CONSUMERS[consumer]

    with pytest.raises(ShieldValidationError, match="key version must be a positive integer"):
        build(str(db_path), master_key, version)
    assert not db_path.parent.exists()

    build(str(db_path), master_key, 2)
    assert db_path.exists() == (consumer != "trace-artifact")


@pytest.mark.parametrize("purpose", KeyPurpose)
def test_config_resolves_the_key_version_of_each_purpose(monkeypatch: pytest.MonkeyPatch, purpose: KeyPurpose) -> None:
    assert [load_config().key_version(each) for each in KeyPurpose] == [1, 1, 1]

    monkeypatch.setenv(f"SHIELD_{purpose.name}_KEY_VERSION", "3")
    config = load_config()
    assert [each for each in KeyPurpose if config.key_version(each) == 3] == [purpose]

    with pytest.raises(ValidationError, match="greater than or equal to 1"):
        ShieldConfig.model_validate({f"shield_{purpose.name.lower()}_key_version": 0})


@pytest.mark.parametrize("version", [1, 2])
@pytest.mark.parametrize("purpose", ["secret-store", "trace-artifact", "session-material"])
def test_purpose_keys_are_hkdf_sha256_outputs_with_fixed_labels(purpose: str, version: int) -> None:
    """Recompute RFC 5869 with the standard library: a changed label loses stored data."""

    def reference(use: str) -> bytes:
        extracted = hmac.digest(bytes(32), b"\xfb" * 32, hashlib.sha256)
        info = f"contextunity.shield/{purpose}/{use}/v{version}".encode()
        return hmac.digest(extracted, info + b"\x01", hashlib.sha256)

    cipher = derive_purpose_fernet(_MASTER_KEY, KeyPurpose(purpose), key_version=version)
    assert Fernet(base64.urlsafe_b64encode(reference("fernet"))).decrypt(cipher.encrypt(b"value")) == b"value"
    assert derive_purpose_digest_key(_MASTER_KEY, KeyPurpose(purpose), key_version=version) == reference("digest").hex()


def test_secret_backend_factory_applies_the_secret_store_key_version(db_path: str, master_key: str) -> None:
    backend = create_secret_backend("sqlite", db_path=db_path, master_key=master_key, secret_store_key_version=2)
    asyncio.run(backend.put("api/key", "value"))

    stored = asyncio.run(SqliteSecretStore(db_path, master_key=master_key, key_version=2).get("api/key"))
    assert stored is not None and stored.value == "value"
    with pytest.raises(ShieldDecryptionError):
        asyncio.run(SqliteSecretStore(db_path, master_key=master_key).get("api/key"))


def test_shield_db_requires_master_key_outside_dev_mode(db_path: str) -> None:
    with pytest.raises(ConfigurationError, match="SHIELD_MASTER_KEY is required"):
        ShieldDB(db_path, master_key="")


def test_shield_db_allows_missing_master_key_in_dev_mode(db_path: str) -> None:
    db = ShieldDB(db_path, master_key="", dev_mode=True)
    assert db is not None


def test_shield_db_accepts_valid_fernet_key(db_path: str, master_key: str) -> None:
    db = ShieldDB(db_path, master_key=master_key)
    assert db is not None


def test_config_validator_rejects_malformed_master_key() -> None:
    with pytest.raises(ValueError, match="Fernet key"):
        ShieldConfig(shield_master_key="garbage")


def test_config_validator_accepts_valid_or_empty_master_key(master_key: str) -> None:
    assert ShieldConfig(shield_master_key="").shield_master_key == ""
    assert ShieldConfig(shield_master_key=master_key).shield_master_key == master_key


def test_shield_config_rejects_unknown_security_field() -> None:
    with pytest.raises(ValidationError, match="tls_require_client_authx"):
        ShieldConfig.model_validate({"tls_require_client_authx": False})
