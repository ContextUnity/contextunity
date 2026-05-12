from __future__ import annotations

from types import SimpleNamespace

import pytest

from contextunity.router.service import shield_check


def test_get_shield_url_accepts_default_localhost_port(monkeypatch):
    monkeypatch.setattr(
        "contextunity.router.core.get_core_config",
        lambda: SimpleNamespace(shield_url="localhost:50054"),
    )
    shield_check._shield_url = None
    shield_check._shield_url_resolved = False

    assert shield_check._get_shield_url() == "localhost:50054"


def test_get_shield_url_treats_blank_as_disabled(monkeypatch):
    monkeypatch.setattr(
        "contextunity.router.core.get_core_config",
        lambda: SimpleNamespace(shield_url="  "),
    )
    shield_check._shield_url = None
    shield_check._shield_url_resolved = False

    assert shield_check._get_shield_url() == ""


@pytest.mark.asyncio
async def test_check_user_input_blocks_when_remote_shield_fails(monkeypatch):
    monkeypatch.setattr(shield_check, "_get_shield_url", lambda: "shield.prod:50054")
    monkeypatch.setattr(
        shield_check,
        "_get_shield_channel",
        lambda url: (_ for _ in ()).throw(RuntimeError("boom")),
    )

    result = await shield_check.check_user_input("hello", request_id="req-1", tenant="tenant-a")

    assert result.blocked is True
    assert result.reason == "Shield unavailable"


@pytest.mark.asyncio
async def test_check_user_input_blocks_when_default_local_shield_fails(monkeypatch):
    """Fail-closed: even localhost Shield failure blocks the request."""
    monkeypatch.setattr(shield_check, "_get_shield_url", lambda: "localhost:50054")
    monkeypatch.setattr(
        shield_check,
        "_get_shield_channel",
        lambda url: (_ for _ in ()).throw(RuntimeError("boom")),
    )

    result = await shield_check.check_user_input("hello", request_id="req-1", tenant="tenant-a")

    assert result.blocked is True
    assert result.reason == "Shield unavailable"
