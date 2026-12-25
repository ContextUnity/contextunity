"""Public secure-node prompt-integrity behavior."""

from __future__ import annotations

import pytest
from contextunity.core.config.models import SharedConfig, SharedSecurityConfig
from contextunity.core.exceptions import TamperDetectedError
from contextunity.core.sdk.prompt_integrity import sign_prompt
from contextunity.core.signing import HmacBackend
from contextunity.core.tokens import ContextToken

from contextunity.router.cortex.secure_node import make_secure_node

from .secure_node_test_support import _set_token, _state, _sync_node, root_token

__all__ = ["_set_token", "root_token"]


def _core_config(*, platform_secret: str, shield_url: str = "") -> SharedConfig:
    return SharedConfig(
        local_mode=False,
        shield_url=shield_url,
        security=SharedSecurityConfig(platform_secret=platform_secret),
    )


@pytest.mark.asyncio
@pytest.mark.ordinary
async def test_secure_node_rejects_prompt_without_platform_secret(
    _set_token: ContextToken, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A prompted OSS node fails closed without CU_PLATFORM_SECRET."""
    _ = _set_token
    monkeypatch.setattr(
        "contextunity.core.config.get_core_config",
        lambda: _core_config(platform_secret=""),
    )

    secure = make_secure_node("planner", _sync_node, requires_llm=False)

    with pytest.raises(TamperDetectedError, match="CU_PLATFORM_SECRET"):
        await secure(_state(prompt="Use verified prompt only.", signature="registered"), {})


@pytest.mark.asyncio
@pytest.mark.ordinary
async def test_secure_node_accepts_active_graph_prompt_signed_by_platform_secret(
    _set_token: ContextToken, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The active graph prompt verifies with the CU platform signing secret."""
    _ = _set_token
    prompt = "Use verified prompt only."
    signature = sign_prompt(prompt, HmacBackend("test-project", "s3cr3t"))
    monkeypatch.setattr(
        "contextunity.core.config.get_core_config",
        lambda: _core_config(platform_secret="s3cr3t"),
    )

    secure = make_secure_node("planner", _sync_node, requires_llm=False)

    await secure(
        _state(
            prompt=prompt,
            signature=signature,
            alternate_prompt="Wrong graph prompt must not be verified.",
        ),
        {},
    )


@pytest.mark.asyncio
@pytest.mark.ordinary
async def test_secure_node_rejects_prompt_with_stripped_signature(
    _set_token: ContextToken,
) -> None:
    """Removing a prompted node signature cannot skip integrity verification."""
    _ = _set_token
    secure = make_secure_node("planner", _sync_node, requires_llm=False)

    with pytest.raises(TamperDetectedError, match="no integrity signature"):
        await secure(_state(prompt="Injected unsigned prompt."), {})


@pytest.mark.asyncio
@pytest.mark.ordinary
async def test_secure_node_shield_project_skips_local_hmac(
    _set_token: ContextToken,
) -> None:
    """A Shield-configured project does not require a local HMAC signature."""
    _ = _set_token
    secure = make_secure_node("planner", _sync_node, requires_llm=False)

    await secure(_state(prompt="Use Shield prompt.", shield_enabled=True), {})


@pytest.mark.asyncio
@pytest.mark.ordinary
async def test_secure_node_shield_url_does_not_disable_oss_hmac(
    _set_token: ContextToken, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A URL alone cannot turn an OSS project into a Shield prompt project."""
    _ = _set_token
    prompt = "Signed by another secret."
    signature = sign_prompt(prompt, HmacBackend("test-project", "correct-secret"))
    monkeypatch.setattr(
        "contextunity.core.config.get_core_config",
        lambda: _core_config(platform_secret="wrong-secret", shield_url="shield:50054"),
    )
    secure = make_secure_node("planner", _sync_node, requires_llm=False)

    with pytest.raises(TamperDetectedError, match="signature does not match"):
        await secure(_state(prompt=prompt, signature=signature), {})


@pytest.mark.asyncio
@pytest.mark.ordinary
async def test_secure_node_without_prompt_skips_integrity_check(
    _set_token: ContextToken,
) -> None:
    """A node without a runtime prompt has no prompt-integrity obligation."""
    _ = _set_token
    secure = make_secure_node("planner", _sync_node, requires_llm=False)

    await secure(_state(), {})
