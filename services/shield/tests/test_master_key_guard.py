"""Fail-closed guards for SHIELD_MASTER_KEY.

Pins three contracts:
1. ShieldService refuses to start without a master key, or with the in-memory
   env secret backend, outside dev mode.
2. ShieldDB refuses plaintext private-key storage outside dev mode.
3. ShieldConfig validates the key format at load time.
"""

from __future__ import annotations

import pytest
from contextunity.core.exceptions import ConfigurationError
from contextunity.shield.config import ShieldConfig
from contextunity.shield.db import ShieldDB
from contextunity.shield.exceptions import ShieldValidationError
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
    from contextunity.shield.config import SecretBackendType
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


def test_shield_db_rejects_malformed_fernet_key(db_path: str) -> None:
    with pytest.raises(ShieldValidationError, match="not a valid Fernet key"):
        ShieldDB(db_path, master_key="not-a-fernet-key")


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
