"""Forge auth session public API skeleton."""

from __future__ import annotations

import inspect

from contextunity.forge.auth.session import (
    ForgeSession,
    get_forge_session,
    reset_forge_session,
)


def test_forge_session_public_api() -> None:
    assert inspect.isclass(ForgeSession)
    method_names = (
        "startup",
        "shutdown",
        "get_brain_token",
        "get_admin_token",
        "get_ingestion_token",
    )
    for name in method_names:
        assert hasattr(ForgeSession, name)
    assert callable(get_forge_session)
    assert callable(reset_forge_session)


def test_get_forge_session_singleton() -> None:
    reset_forge_session()
    first = get_forge_session()
    second = get_forge_session()
    assert first is second
    reset_forge_session()
