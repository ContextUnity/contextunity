"""Forge config strictness regressions."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from contextunity.forge.config import ForgeConfig


def test_forge_config_rejects_unknown_security_field() -> None:
    with pytest.raises(ValidationError, match="tls_require_client_authx"):
        ForgeConfig.model_validate({"tls_require_client_authx": False})
