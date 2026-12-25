"""Signed-project auth for Worker transport suites."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from contextunity.core import TokenBuilder
from contextunity.core.authz.context import reset_auth_context
from contextunity.core.config import get_core_config, reset_core_config
from contextunity.core.sdk.identity import reset_project_identity, set_project_identity
from contextunity.core.signing import HmacBackend, reset_signing_backend, set_signing_backend

from tests.integration_inproc.worker.recording_engine import SECRET


@pytest.fixture
def hmac_tokens(monkeypatch: pytest.MonkeyPatch) -> Iterator[TokenBuilder]:
    reset_auth_context()
    reset_core_config()
    monkeypatch.setenv("CU_PLATFORM_SECRET", SECRET)
    monkeypatch.setenv("CU_PROJECT_SECRET", "")
    monkeypatch.setenv("CU_SHIELD_GRPC_URL", "")
    config = get_core_config()
    monkeypatch.setattr(config.security, "platform_secret", SECRET)
    monkeypatch.setattr(config.security, "project_secret", "")
    monkeypatch.setattr(config, "shield_url", "")
    monkeypatch.setattr(config, "local_mode", True)
    monkeypatch.setattr(config.redis, "enabled", False)
    set_project_identity(project_id="proj-a", allowed_tenants=("tenant-a",))
    set_signing_backend(HmacBackend("proj-a", SECRET))
    try:
        yield TokenBuilder()
    finally:
        reset_auth_context()
        reset_signing_backend()
        reset_project_identity()
        reset_core_config()
