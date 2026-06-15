"""Fail-closed guards for SHIELD_MASTER_KEY.

Pins three contracts:
1. ShieldService refuses to start without a master key outside dev mode.
2. ShieldDB refuses plaintext private-key storage outside dev mode.
3. ShieldConfig validates the key format at load time.
"""

import pytest
from contextunity.core.exceptions import ConfigurationError
from contextunity.shield.config import ShieldConfig
from contextunity.shield.db import ShieldDB
from contextunity.shield.exceptions import ShieldValidationError
from cryptography.fernet import Fernet
from pydantic import ValidationError


def test_service_requires_master_key_outside_dev_mode(tmp_path):
    from contextunity.shield.service.shield_service import ShieldService

    config = ShieldConfig(
        dev_mode=False,
        shield_master_key="",
        shield_db_path=str(tmp_path / "shield.db"),
    )
    with pytest.raises(ConfigurationError, match="SHIELD_MASTER_KEY is required"):
        ShieldService(config)


def test_service_allows_missing_master_key_in_dev_mode(tmp_path):
    from contextunity.shield.service.shield_service import ShieldService

    config = ShieldConfig(
        dev_mode=True,
        shield_master_key="",
        shield_db_path=str(tmp_path / "shield.db"),
    )
    service = ShieldService(config)
    assert service is not None


def test_shield_db_rejects_malformed_fernet_key(tmp_path):
    with pytest.raises(ShieldValidationError, match="not a valid Fernet key"):
        ShieldDB(str(tmp_path / "shield.db"), master_key="not-a-fernet-key")


def test_shield_db_requires_master_key_outside_dev_mode(tmp_path):
    with pytest.raises(ConfigurationError, match="SHIELD_MASTER_KEY is required"):
        ShieldDB(str(tmp_path / "shield.db"), master_key="")


def test_shield_db_allows_missing_master_key_in_dev_mode(tmp_path):
    db = ShieldDB(str(tmp_path / "shield.db"), master_key="", dev_mode=True)
    assert db is not None


def test_shield_db_accepts_valid_fernet_key(tmp_path):
    key = Fernet.generate_key().decode()
    db = ShieldDB(str(tmp_path / "shield.db"), master_key=key)
    assert db is not None


def test_config_validator_rejects_malformed_master_key():
    with pytest.raises(ValueError, match="Fernet key"):
        ShieldConfig(shield_master_key="garbage")


def test_config_validator_accepts_valid_or_empty_master_key():
    assert ShieldConfig(shield_master_key="").shield_master_key == ""
    key = Fernet.generate_key().decode()
    assert ShieldConfig(shield_master_key=key).shield_master_key == key


def test_shield_config_rejects_unknown_security_field():
    with pytest.raises(ValidationError, match="tls_require_client_authx"):
        ShieldConfig.model_validate({"tls_require_client_authx": False})
